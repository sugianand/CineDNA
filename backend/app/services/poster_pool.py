"""A cached pool of top-rated titles for the landing page's poster wall.

The pool mixes South Indian films, Hollywood films and TV shows. Building it
takes dozens of TMDB requests, so that happens on a background thread and
requests are answered from memory; the client shuffles the items.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
import threading
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.services.tmdb import (
    TMDB_IMAGE_BASE,
    _clean_title,
    _dict_items,
    _positive_int,
    _poster_url,
    _release_year,
    _tmdb_get,
    tmdb_is_configured,
)

logger = logging.getLogger(__name__)

POSTER_BASE = "https://image.tmdb.org/t/p/w185"
CACHE_PATH = Path(tempfile.gettempdir()) / "cinedna-poster-pool.json"
MAX_AGE = 24 * 60 * 60
# A build that lost some pages is worth replacing much sooner.
PARTIAL_MAX_AGE = 60 * 60
# Minimum gap between build attempts, so an outage is not hammered.
RETRY_EMPTY = 60
RETRY_STALE = 10 * 60
# A new build replaces the old one only if no group shrinks below this share.
MIN_KEPT_SHARE = 0.8
PAGE_SIZE = 20
MAX_WORKERS = 6


@dataclass(frozen=True)
class Source:
    """One slice of the pool, filled from TMDB discover.

    ``floors`` are vote_count minimums, tried from strictest to loosest until
    ``quota`` is met, so widely rated titles are always taken first.
    """

    name: str
    kind: str
    group: str
    quota: int
    floors: tuple[int, ...]
    params: tuple[tuple[str, str], ...]


def _south_indian(language: str, quota: int, floors: tuple[int, ...]) -> Source:
    return Source(language, "movie", "south-indian", quota, floors, (
        ("with_original_language", language),
        ("without_genres", "99"),
        # Looser floors must not let poorly rated films fill the share.
        ("vote_average.gte", "6.3"),
    ))


TV_QUOTA = 150
# Talk, news, documentary, reality, soap and kids shows are not what "best TV" means.
_TV_EXCLUDED = ("without_genres", "10767,10763,99,10764,10766,10762")
# Animation has its own small share, so anime cannot crowd out live-action drama.
_TV_EXCLUDED_LIVE = ("without_genres", "10767,10763,99,10764,10766,10762,16")

SOURCES = (
    _south_indian("ta", 130, (150, 75, 40, 20)),
    _south_indian("te", 130, (150, 75, 40, 20)),
    _south_indian("ml", 130, (150, 75, 40, 20)),
    _south_indian("kn", 60, (60, 30, 15)),
    Source("en", "movie", "hollywood", 400, (2500, 1500), (
        ("with_original_language", "en"),
        ("without_genres", "99"),
    )),
    # Listed before the general TV sources so these get their places first.
    Source("tv-indian", "tv", "tv", 20, (50,), (
        ("with_original_language", "hi|ta|te|ml"),
        _TV_EXCLUDED,
    )),
    Source("tv-animated", "tv", "tv", 25, (2000, 1200), (
        ("with_genres", "16"),
        _TV_EXCLUDED,
    )),
    Source("tv", "tv", "tv", TV_QUOTA, (2000, 1200, 800), (_TV_EXCLUDED_LIVE,)),
)


def _is_mostly_latin(title: str) -> bool:
    letters = [char for char in title if char.isalpha()]
    if not letters:
        # Titles such as "96" or "1917" are fine.
        return any(char.isascii() and char.isdigit() for char in title)
    latin = sum("LATIN" in unicodedata.name(char, "") for char in letters)
    return latin * 2 > len(letters)


def _pool_item(raw: dict, source: Source) -> dict | None:
    adult = raw.get("adult")
    if adult is not None and adult is not False:
        return None
    tmdb_id = _positive_int(raw.get("id"))
    movie = source.kind == "movie"
    title = _clean_title(raw.get("title" if movie else "name"))
    poster = _poster_url(raw.get("poster_path"))
    if tmdb_id is None or title is None or poster is None or not _is_mostly_latin(title):
        return None
    year = _release_year(raw.get("release_date" if movie else "first_air_date"))
    return {
        "id": f"tmdb-{source.kind}-{tmdb_id}",
        "title": title,
        "year": year or None,
        "kind": source.kind,
        "group": source.group,
        "poster_url": POSTER_BASE + poster.removeprefix(TMDB_IMAGE_BASE),
    }


# Below this many votes a film is only taken once it has been out a year, so a
# brand-new release with a handful of glowing votes cannot pass for a classic.
SETTLED_VOTES = 40


def _settled_params(source: Source, floor: int) -> dict:
    if source.group != "south-indian" or floor >= SETTLED_VOTES:
        return {}
    cutoff = datetime.now(timezone.utc).date() - timedelta(days=365)
    return {"primary_release_date.lte": cutoff.isoformat()}


def _fetch_page(request: tuple[Source, int, int]) -> dict | None:
    source, floor, page = request
    try:
        return _tmdb_get(f"/discover/{source.kind}", {
            **dict(source.params),
            **_settled_params(source, floor),
            "sort_by": "vote_average.desc",
            "vote_count.gte": floor,
            "include_adult": "false",
            "language": "en-US",
            "page": page,
        })
    except Exception:  # One bad page must not sink the whole build.
        logger.warning("Poster pool page failed", exc_info=True)
        return None


def build_pool() -> tuple[list[dict], bool]:
    """Fetch the pool. Returns the items and whether any page was lost."""
    found: dict[str, list[dict]] = {source.name: [] for source in SOURCES}
    seen: set[str] = set()
    partial = False
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        for tier in range(max(len(source.floors) for source in SOURCES)):
            requests = []
            for source in SOURCES:
                missing = source.quota - len(found[source.name])
                if missing <= 0 or tier >= len(source.floors):
                    continue
                # A looser floor repeats the stricter results, so ask for the
                # whole quota again, plus spare pages for skipped entries.
                pages = -(-source.quota // PAGE_SIZE) + (2 if source.quota > PAGE_SIZE else 0)
                requests += [(source, source.floors[tier], page) for page in range(1, pages + 1)]
            # map() keeps request order, so the best-rated pages are used first.
            for (source, _, _), data in zip(requests, executor.map(_fetch_page, requests)):
                if data is None:
                    partial = True
                    continue
                for raw in _dict_items(data.get("results")):
                    if len(found[source.name]) >= source.quota:
                        break
                    item = _pool_item(raw, source)
                    if item and item["id"] not in seen:
                        seen.add(item["id"])
                        found[source.name].append(item)

    shows = (found["tv-indian"] + found["tv-animated"] + found["tv"])[:TV_QUOTA]
    movies = [
        item
        for source in SOURCES if source.kind == "movie"
        for item in found[source.name]
    ]
    return movies + shows, partial


def _group_counts(items: list[dict]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for item in items:
        counts[item["group"]] = counts.get(item["group"], 0) + 1
    return counts


def _is_pool_item(item: object) -> bool:
    return (
        isinstance(item, dict)
        and set(item) == {"id", "title", "year", "kind", "group", "poster_url"}
        and all(isinstance(item[key], str) for key in ("id", "title", "kind", "group", "poster_url"))
        and item["poster_url"].startswith(POSTER_BASE + "/")
    )


class PosterPool:
    """Keeps the last good pool in memory and on disk, refreshing when old."""

    def __init__(self, cache_path: Path = CACHE_PATH):
        self.cache_path = Path(cache_path)
        self._build_lock = threading.Lock()
        self._load_lock = threading.Lock()
        self._loaded = False
        # (items, built_at epoch seconds, partial); swapped as one value.
        self._snapshot: tuple[list[dict], float, bool] | None = None
        self._last_attempt: float | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        """Load the saved pool and refresh it if needed. Does not block on TMDB."""
        if not tmdb_is_configured():
            return
        self._load()
        self._refresh_if_stale()

    def response(self) -> dict:
        if tmdb_is_configured():
            self.start()
            snapshot = self._snapshot
        else:
            snapshot = None
        if snapshot is None:
            return {"items": [], "count": 0, "built_at": None, "ready": False}
        items, built_at, _ = snapshot
        return {
            "items": items,
            "count": len(items),
            "built_at": datetime.fromtimestamp(built_at, timezone.utc).isoformat(),
            "ready": True,
        }

    def wait(self, timeout: float | None = None) -> None:
        """Wait for the current background build, if any."""
        thread = self._thread
        if thread is not None:
            thread.join(timeout)

    def _refresh_if_stale(self) -> None:
        now = time.time()
        snapshot = self._snapshot
        if snapshot is not None:
            max_age = PARTIAL_MAX_AGE if snapshot[2] else MAX_AGE
            if now - snapshot[1] < max_age:
                return
        if not self._build_lock.acquire(blocking=False):
            return
        retry_after = RETRY_EMPTY if snapshot is None else RETRY_STALE
        if self._last_attempt is not None and now - self._last_attempt < retry_after:
            self._build_lock.release()
            return
        self._last_attempt = now
        try:
            self._thread = threading.Thread(target=self._build, name="poster-pool", daemon=True)
            self._thread.start()
        except RuntimeError:
            self._build_lock.release()
            logger.warning("Could not start the poster pool build", exc_info=True)

    def _build(self) -> None:
        try:
            items, partial = build_pool()
            if not items:
                return
            if self._snapshot is not None:
                # A successful upstream response can still be sparse. Keep
                # serving the last good mix if a refresh loses a whole group
                # or a substantial share of one, regardless of HTTP status.
                new, old = _group_counts(items), _group_counts(self._snapshot[0])
                if any(new.get(group, 0) < count * MIN_KEPT_SHARE for group, count in old.items()):
                    return
            self._snapshot = (items, time.time(), partial)
            self._save()
        except Exception:
            logger.warning("Poster pool build failed", exc_info=True)
        finally:
            self._build_lock.release()

    def _load(self) -> None:
        with self._load_lock:
            if self._loaded:
                return
            try:
                saved = json.loads(self.cache_path.read_text(encoding="utf-8"))
                items = saved["items"]
                built_at = float(saved["built_at"])
                datetime.fromtimestamp(built_at, timezone.utc)
                if isinstance(items, list) and items and all(map(_is_pool_item, items)):
                    self._snapshot = (items, built_at, saved.get("partial") is True)
            except (OSError, ValueError, TypeError, KeyError, OverflowError):
                pass  # No usable saved pool; a build will replace it.
            self._loaded = True

    def _save(self) -> None:
        items, built_at, partial = self._snapshot
        temporary = self.cache_path.with_name(f"{self.cache_path.name}.{os.getpid()}.tmp")
        try:
            temporary.write_text(
                json.dumps({"built_at": built_at, "partial": partial, "items": items}),
                encoding="utf-8",
            )
            os.replace(temporary, self.cache_path)
        except OSError:
            logger.warning("Could not save the poster pool", exc_info=True)


poster_pool = PosterPool()
