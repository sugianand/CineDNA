"""Server-side Open Graph tags, so a shared movie or search link unfurls as itself.

Link crawlers do not run JavaScript, so for ``/?movie=`` and ``/?q=`` the built
index.html has its preview tags rewritten before it is sent. Everything that
reaches an attribute is length-capped and HTML-escaped. Any problem falls back
to the page as built.
"""

import html
import logging
import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlencode

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from app.data.movies import MOVIES
from app.models import MovieDNA
from app.services import tmdb

logger = logging.getLogger(__name__)

DEFAULT_PUBLIC_URL = "https://cinedna-hpji.onrender.com"
# How long a page request waits for TMDB. A slower lookup carries on in the
# background and fills the cache for the next crawler.
TMDB_WAIT_SECONDS = 1.2
MAX_TITLE_LENGTH = 90
MAX_DESCRIPTION_LENGTH = 200
MAX_QUOTED_QUERY_LENGTH = 70

_LOOKUP_SLOTS = 4
_lookups = ThreadPoolExecutor(max_workers=_LOOKUP_SLOTS, thread_name_prefix="preview")
_free_slots = threading.BoundedSemaphore(_LOOKUP_SLOTS)

# Control characters, lone surrogates and bidirectional overrides.
_UNPRINTABLE = re.compile(r"[\x00-\x1f\x7f-\x9f\ud800-\udfff\u202a-\u202e\u2066-\u2069]")


def _clean(value: str, limit: int) -> str:
    text = " ".join(_UNPRINTABLE.sub(" ", value).split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _public_url() -> str:
    # Configured, never taken from the Host header, which the caller controls.
    return (os.getenv("PUBLIC_URL", "").strip() or DEFAULT_PUBLIC_URL).rstrip("/")


def _bounded(function, *args):
    """``function(*args)``, or None if TMDB is slow, busy or failing."""
    if not tmdb.tmdb_is_configured() or not _free_slots.acquire(blocking=False):
        return None
    future = _lookups.submit(function, *args)
    future.add_done_callback(lambda _: _free_slots.release())
    try:
        return future.result(timeout=TMDB_WAIT_SECONDS)
    except Exception:  # previews are optional; never break the page
        return None


@lru_cache(maxsize=256)
def _tmdb_movie(movie_id: str) -> MovieDNA:
    movie = tmdb.get_tmdb_movie(movie_id)
    if movie is None:  # raising keeps a transient failure out of the cache
        raise LookupError(movie_id)
    return movie


def _year(value: str | None) -> int | None:
    if value and re.fullmatch(r"[0-9]{4}", value) and 1870 <= int(value) <= 2100:
        return int(value)
    return None


def _movie_preview(params) -> dict | None:
    """The preview for ``?movie=``, read the way frontend/src/movieLinks.js does."""
    title = params.get("movie", "").strip()
    source = params.get("source", "cinedna")
    if not title or len(title) > 200 or source not in ("cinedna", "tmdb"):
        return None

    if source == "tmdb":
        movie_id = tmdb.normalize_tmdb_id(params.get("source_id"))
        if movie_id is None:
            return None
        movie = _bounded(_tmdb_movie, movie_id)
        link = {"movie": title, "source": "tmdb", "source_id": movie_id}
        poster = movie.poster_url if movie else None
    else:
        raw_year = params.get("year")
        year = _year(raw_year)
        if raw_year is not None and year is None:
            return None
        catalog = [m for m in MOVIES if m.year == year] if year else MOVIES
        matches = tmdb.search_local_movies(title, catalog, limit=1)
        if not matches:
            return None
        movie = matches[0]
        link = {"movie": movie.title, "year": movie.year}
        poster = movie.poster_url
        if not poster:
            found = _bounded(tmdb._cached_lookup, movie.title, movie.year or 0)
            poster = found[1] if found else None

    name = movie.title if movie else title
    if movie and movie.year > 0:
        name = f"{_clean(name, MAX_TITLE_LENGTH - 20)} ({movie.year})"
    return {
        "title": f"{_clean(name, MAX_TITLE_LENGTH - 10)} — CineDNA",
        "description": movie.summary if movie else "See this movie's DNA and find films that feel like it.",
        "link": link,
        "image": poster,
        "image_alt": f"Poster for {_clean(name, MAX_TITLE_LENGTH)}" if poster else None,
    }


def _search_preview(params) -> dict | None:
    """The preview for ``?q=``, read the way frontend/src/searchLinks.js does."""
    mode = "title" if params.get("mode") == "title" else "vibe"
    query = " ".join(params.get("q", "").split())
    if not (1 if mode == "title" else 3) <= len(query) <= 500:
        return None
    shown = _clean(query, MAX_QUOTED_QUERY_LENGTH)
    if not shown:
        return None
    return {
        "title": f"“{shown}” — CineDNA search",
        "description": (
            f"Movie title matches for “{shown}” on CineDNA."
            if mode == "title"
            else f"Movies that feel like “{shown}”, ranked by their Movie DNA on CineDNA."
        ),
        "link": {"q": query, "mode": mode},
        "image": None,
        "image_alt": None,
    }


def preview_for(params) -> dict | None:
    """What a link's preview should say, or None to keep the built-in tags."""
    # A movie link outranks a search, as it does in the app.
    if params.get("movie", "").strip():
        return _movie_preview(params)
    if "q" in params:
        return _search_preview(params)
    return None


def _set_meta(page: str, key: str, value: str | None) -> str:
    """Replace one meta tag's content, or drop the tag when ``value`` is None."""
    tag = re.compile(rf'(<meta (?:property|name)="{re.escape(key)}" content=")[^"]*("\s*/?>)')
    if value is None:
        return tag.sub("", page)
    escaped = html.escape(value, quote=True)
    # A function, so backslashes in the value are not read as group references.
    return tag.sub(lambda match: match.group(1) + escaped + match.group(2), page)


def render(page: str, preview: dict) -> str:
    title = _clean(preview["title"], MAX_TITLE_LENGTH)
    description = _clean(preview["description"], MAX_DESCRIPTION_LENGTH)
    url = f"{_public_url()}/?{urlencode(preview['link'], errors='replace')}"
    values = {
        "description": description,
        "og:title": title,
        "og:description": description,
        "og:url": url,
        "twitter:title": title,
        "twitter:description": description,
    }
    if preview["image"]:
        values.update({
            "og:image": preview["image"],
            "twitter:image": preview["image"],
            "og:image:alt": preview["image_alt"],
            "twitter:image:alt": preview["image_alt"],
            # A poster is tall: the large card would crop it to a strip.
            "twitter:card": "summary",
            "og:image:width": None,
            "og:image:height": None,
        })
    for key, value in values.items():
        page = _set_meta(page, key, value)
    return page


def mount_frontend(app: FastAPI, dist: Path) -> None:
    """Serve the built frontend, with per-link previews on its front page."""
    static = StaticFiles(directory=str(dist), html=True)

    def rewritten(params) -> str | None:
        try:
            preview = preview_for(params)
            if preview is None:
                return None
            return render((dist / "index.html").read_text(encoding="utf-8"), preview)
        except Exception:
            logger.exception("Could not build a link preview")
            return None

    @app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
    async def front_page(request: Request):
        # URLSearchParams.get on the client uses the first occurrence; Starlette's
        # mapping uses the last. Match the client when generating crawler tags.
        params = dict(reversed(request.query_params.multi_items()))
        page = await run_in_threadpool(rewritten, params)
        if page is None:
            return await static.get_response(".", request.scope)
        return HTMLResponse(page, headers={"Cache-Control": "no-cache"})

    app.mount("/", static, name="frontend")
