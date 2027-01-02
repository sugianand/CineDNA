from __future__ import annotations

import os
import re
import ssl
import unicodedata
from datetime import date
from time import monotonic
from difflib import SequenceMatcher
from math import isfinite
from typing import Dict, Iterator, List, Sequence
from urllib.parse import urlparse

import certifi
import httpx
from functools import lru_cache

from app.models import MovieDNA, SearchIntent
from app.services.scoring import INDIAN_LANGUAGES, matches_language, matches_year_range


TMDB_API_URL = "https://api.themoviedb.org/3"
TMDB_IMAGE_BASE = "https://image.tmdb.org/t/p/w500"
# Built once: httpx otherwise reloads the CA bundle for every request, which
# costs real time on a small server making dozens of TMDB calls per search.
_SSL_CONTEXT = ssl.create_default_context(
    cafile=os.getenv("SSL_CERT_FILE") or certifi.where(),
    capath=os.getenv("SSL_CERT_DIR"),
)

GENRES = {
    28: "Action",
    12: "Adventure",
    16: "Animation",
    35: "Comedy",
    80: "Crime",
    99: "Documentary",
    18: "Drama",
    10751: "Family",
    14: "Fantasy",
    36: "History",
    27: "Horror",
    10402: "Music",
    9648: "Mystery",
    10749: "Romance",
    878: "Science Fiction",
    10770: "TV Movie",
    53: "Thriller",
    10752: "War",
    37: "Western",
}

GENRE_IDS = {name.casefold(): genre_id for genre_id, name in GENRES.items()}
GENRE_IDS["family friendly"] = GENRE_IDS["family"]
ORIGIN_COUNTRY_CODES = {
    "Argentina": "AR",
    "Australia": "AU",
    "Brazil": "BR",
    "Canada": "CA",
    "China": "CN",
    "Denmark": "DK",
    "France": "FR",
    "Germany": "DE",
    "Hong Kong": "HK",
    "India": "IN",
    "Ireland": "IE",
    "Italy": "IT",
    "Japan": "JP",
    "Mexico": "MX",
    "New Zealand": "NZ",
    "Nigeria": "NG",
    "Norway": "NO",
    "Poland": "PL",
    "South Africa": "ZA",
    "South Korea": "KR",
    "Spain": "ES",
    "Sweden": "SE",
    "Turkey": "TR",
    "United Kingdom": "GB",
    "USA": "US",
}

COUNTRY_NAMES = {
    "AR": "Argentina",
    "AU": "Australia",
    "BR": "Brazil",
    "CA": "Canada",
    "CN": "China",
    "DE": "Germany",
    "DK": "Denmark",
    "ES": "Spain",
    "FR": "France",
    "GB": "United Kingdom",
    "HK": "Hong Kong",
    "IN": "India",
    "IE": "Ireland",
    "IT": "Italy",
    "JP": "Japan",
    "KR": "South Korea",
    "MX": "Mexico",
    "NZ": "New Zealand",
    "NG": "Nigeria",
    "NO": "Norway",
    "PL": "Poland",
    "SE": "Sweden",
    "TR": "Turkey",
    "US": "USA",
    "ZA": "South Africa",
}

SURVIVAL_TERMS = (
    "survival", "survive", "survives", "survived", "surviving",
    "survivor", "survivors",
)

TITLE_BLOCKERS = {
    "like ", "dark", "funny", "comedy", "mystery", "romance", "romantic",
    "action", "emotional", "sad", "thriller", "horror", "sci-fi", "science fiction",
    "scary", "spooky", "frightening", "fast", "slow", "twist",
    "indian movie", "american movie", "something",
    "movie with", "film with", "less ", "more ",
}
TITLE_QUERY_PREFIXES = ("like ", "movie with ", "film with ")
TITLE_QUERY_MODIFIERS = ("less", "more")
TITLE_CONNECTORS = {
    "a", "an", "and", "as", "at", "but", "by", "for", "from",
    "in", "nor", "of", "on", "or", "the", "to", "with", "yet",
}


def tmdb_is_configured() -> bool:
    return bool(os.getenv("TMDB_READ_TOKEN", "").strip())


def _looks_title_cased(query: str) -> bool:
    words = re.findall(r"[^\W_]+", query, flags=re.UNICODE)
    cased_words = [word for word in words if any(char.isalpha() for char in word)]
    if not cased_words:
        return False

    return all(
        word.casefold() in TITLE_CONNECTORS or word[:1].isupper()
        for word in cased_words
    )


def looks_like_title_query(
    query: str,
    has_vibe_preferences: bool = False,
) -> bool:
    cleaned = " ".join(query.casefold().split())
    if not cleaned:
        return False
    if any(cleaned.startswith(prefix) for prefix in TITLE_QUERY_PREFIXES):
        return False
    if _looks_title_cased(query):
        return True
    if any(_contains_term(cleaned, term) for term in TITLE_QUERY_MODIFIERS):
        return False
    if len(cleaned.split()) > 7:
        return False
    if has_vibe_preferences:
        return False
    return not any(
        _contains_term(cleaned, term.strip())
        for term in TITLE_BLOCKERS
    )


def _clamp(value: int) -> int:
    return max(0, min(100, value))


def _parse_release_date(value: object) -> date | None:
    if (
        not isinstance(value, str)
        or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value)
    ):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _release_year(value: object) -> int:
    release = _parse_release_date(value)
    return release.year if release else 0


def _rating(value: object) -> float:
    if isinstance(value, bool):
        return 0.0
    try:
        rating = float(value)
    except (TypeError, ValueError, OverflowError):
        return 0.0
    return rating if isfinite(rating) and 0 <= rating <= 10 else 0.0


def _genre_ids(value: object) -> List[int]:
    if not isinstance(value, list):
        return []

    genre_ids = []
    for genre in value:
        genre_id = genre.get("id") if isinstance(genre, dict) else genre
        if isinstance(genre_id, int) and not isinstance(genre_id, bool):
            genre_ids.append(genre_id)
    return genre_ids


def _contains_term(text: str, term: str) -> bool:
    return bool(re.search(rf"(?<!\w){re.escape(term)}(?!\w)", text, re.IGNORECASE))


def _dimensions_for(genres: List[str], overview: str, rating: float) -> Dict[str, int]:
    dimensions = {
        "emotional_intensity": 50,
        "narrative_complexity": 50,
        "visual_spectacle": 50,
        "pacing": 50,
        "mystery": 35,
        "romance": 25,
        "darkness": 40,
        "humor": 25,
        "plot_twists": 35,
        "action": 30,
        "character_depth": 55,
        "world_building": 45,
        "dialogue_density": 50,
        "rewatchability": _clamp(int(35 + rating * 6)),
    }

    boosts = {
        "Action": {"action": 55, "pacing": 35, "visual_spectacle": 25},
        "Adventure": {"world_building": 35, "visual_spectacle": 30, "action": 20},
        "Animation": {"visual_spectacle": 30, "world_building": 20},
        "Comedy": {"humor": 60, "darkness": -15},
        "Crime": {"darkness": 25, "mystery": 20, "plot_twists": 15},
        "Drama": {"emotional_intensity": 35, "character_depth": 35},
        "Fantasy": {"world_building": 50, "visual_spectacle": 30},
        "History": {"narrative_complexity": 15, "dialogue_density": 10},
        "Horror": {"darkness": 55, "mystery": 25, "emotional_intensity": 20},
        "Mystery": {"mystery": 60, "plot_twists": 35, "narrative_complexity": 20},
        "Romance": {"romance": 60, "emotional_intensity": 25},
        "Science Fiction": {"world_building": 45, "narrative_complexity": 25, "visual_spectacle": 35},
        "Thriller": {"pacing": 30, "darkness": 30, "mystery": 25, "plot_twists": 25},
        "War": {"action": 35, "darkness": 25, "emotional_intensity": 20},
    }

    for genre in genres:
        for trait, delta in boosts.get(genre, {}).items():
            dimensions[trait] += delta

    text_boosts = {
        "family": ("emotional_intensity", 12),
        "murder": ("darkness", 14),
        "secret": ("mystery", 12),
        "conspiracy": ("narrative_complexity", 12),
        "war": ("action", 10),
        "love": ("romance", 12),
        "revenge": ("darkness", 10),
    }
    for word, (trait, delta) in text_boosts.items():
        if _contains_term(overview, word):
            dimensions[trait] += delta
    if any(_contains_term(overview, term) for term in SURVIVAL_TERMS):
        dimensions["pacing"] += 10

    # Intermediate clipping would make the result depend on genre order.
    return {trait: _clamp(value) for trait, value in dimensions.items()}


def _themes_for(overview: str, genres: List[str]) -> List[str]:
    vocabulary = (
        "family", "love", "revenge", "war", "crime", "murder", "identity",
        "friendship", "survival", "power", "justice", "greed", "destiny",
        "history", "memory", "truth",
    )
    themes = [
        theme
        for theme in vocabulary
        if (
            any(_contains_term(overview, term) for term in SURVIVAL_TERMS)
            if theme == "survival"
            else _contains_term(overview, theme)
        )
    ]
    if len(themes) < 3:
        themes.extend(genre.lower() for genre in genres[:3])
    return list(dict.fromkeys(themes))[:6]


def _country_label(
    origin_countries: object,
    language: object,
    country_hints: Sequence[str] = (),
    country_name_fallbacks: Sequence[str] = (),
) -> str:
    countries = []
    if isinstance(origin_countries, list):
        for country_code in origin_countries:
            if isinstance(country_code, str):
                country = COUNTRY_NAMES.get(country_code.upper())
                if country:
                    countries.append(country)
    countries.extend(
        country
        for country in country_name_fallbacks
        if country not in countries
    )

    # A discovery origin filter can return co-productions whose first origin
    # is not the requested country. Prefer an explicitly listed requested
    # origin so final CineDNA country filtering does not discard that valid
    # candidate. Never override contradictory metadata with a hint.
    for country_hint in country_hints:
        if country_hint in countries:
            return country_hint
    if countries:
        return countries[0]
    if len(country_hints) == 1:
        return country_hints[0]
    language = language.strip().casefold() if isinstance(language, str) else ""
    if language in INDIAN_LANGUAGES:
        return "India"
    if language == "ja":
        return "Japan"
    if language == "ko":
        return "South Korea"
    return "International"


def _origin_country_codes(item: dict) -> List[str]:
    """Collect country codes from TMDB list and detail response shapes."""
    codes = []
    origin_countries = item.get("origin_country")
    if isinstance(origin_countries, list):
        codes.extend(
            code for code in origin_countries
            if isinstance(code, str)
        )

    production_countries = item.get("production_countries")
    if isinstance(production_countries, list):
        codes.extend(
            country["iso_3166_1"]
            for country in production_countries
            if isinstance(country, dict)
            and isinstance(country.get("iso_3166_1"), str)
        )

    return list(dict.fromkeys(codes))


def _unmapped_production_country_names(item: dict) -> List[str]:
    """Preserve TMDB country names when CineDNA has no code mapping yet."""
    production_countries = item.get("production_countries")
    if not isinstance(production_countries, list):
        return []

    names = []
    for country in production_countries:
        if not isinstance(country, dict):
            continue
        code = country.get("iso_3166_1")
        if not isinstance(code, str) or not re.fullmatch(r"[A-Za-z]{2}", code):
            continue
        if code.upper() in COUNTRY_NAMES:
            continue
        name = _clean_title(country.get("name"))
        if name and len(name) <= 100:
            names.append(name)
    return list(dict.fromkeys(names))


def _clean_title(value: object) -> str | None:
    """Return a display-safe title or None for blank/non-string values."""
    if not isinstance(value, str):
        return None
    title = value.strip()
    return title or None


def _positive_int(value: object) -> int | None:
    """Return a positive integer without accepting booleans or numeric text."""
    if isinstance(value, int) and not isinstance(value, bool) and value > 0:
        return value
    return None


def _nonnegative_int(value: object) -> int:
    """Return a non-negative integer, defaulting malformed counts to zero."""
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    return 0


def _iso_date(value: object) -> str | None:
    """Keep only real ISO calendar dates suitable for public rendering."""
    release = _parse_release_date(value)
    return release.isoformat() if release else None


def _http_url(value: object) -> str | None:
    """Keep absolute HTTP(S) links without embedded credentials."""
    url = _clean_title(value)
    if not url or any(character.isspace() for character in url):
        return None
    try:
        parsed = urlparse(url)
        hostname = parsed.hostname
    except ValueError:
        return None
    if (
        parsed.scheme not in {"http", "https"}
        or not hostname
        or parsed.username is not None
        or parsed.password is not None
    ):
        return None
    return url


def _tmdb_watch_url(value: object) -> str | None:
    """Keep watch links on TMDB's HTTPS origin."""
    url = _http_url(value)
    if not url:
        return None
    parsed = urlparse(url)
    try:
        port = parsed.port
    except ValueError:
        return None
    if (
        parsed.scheme != "https"
        or parsed.hostname not in {"themoviedb.org", "www.themoviedb.org"}
        or port not in {None, 443}
    ):
        return None
    return url


def _imdb_id(value: object) -> str | None:
    """Return a path-safe IMDb title identifier."""
    return value if isinstance(value, str) and re.fullmatch(r"tt\d{7,10}", value) else None


def _poster_url(value: object) -> str | None:
    """Build an image URL only from TMDB's relative poster-path shape."""
    if not isinstance(value, str):
        return None
    path = value.strip()
    if (
        not re.fullmatch(r"/[A-Za-z0-9._/-]+", path)
        or path.startswith("//")
        or ".." in path
    ):
        return None
    return f"{TMDB_IMAGE_BASE}{path}"


def _positive_tmdb_id(value: object) -> str | None:
    """Return TMDB's canonical positive integer ID as a path-safe string."""
    if isinstance(value, int) and not isinstance(value, bool) and value > 0:
        return str(value)
    return None


def normalize_tmdb_id(value: object) -> str | None:
    """Return a canonical positive TMDB ID from an untrusted path value."""
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,12}", value):
        return None
    movie_id = int(value)
    return str(movie_id) if movie_id > 0 else None


def _from_tmdb(
    item: dict,
    country_hints: Sequence[str] = (),
) -> MovieDNA:
    genres = [
        GENRES[genre_id]
        for genre_id in dict.fromkeys(_genre_ids(item.get("genre_ids")))
        if genre_id in GENRES
    ]
    overview = _clean_title(item.get("overview")) or ""
    release = _parse_release_date(item.get("release_date"))
    rating = _rating(item.get("vote_average"))

    poster_url = _poster_url(item.get("poster_path"))

    original_title = _clean_title(item.get("original_title"))

    return MovieDNA(
        title=_clean_title(item.get("title")) or original_title or "Untitled",
        original_title=original_title,
        year=release.year if release else 0,
        release_date=release,
        country=_country_label(
            _origin_country_codes(item),
            item.get("original_language") or "",
            country_hints,
            _unmapped_production_country_names(item),
        ),
        genres=genres or ["Movie"],
        themes=_themes_for(overview, genres),
        dimensions=_dimensions_for(genres, overview, rating),
        summary=overview or "Movie metadata supplied by TMDB.",
        source="tmdb",
        source_id=_positive_tmdb_id(item.get("id")),
        poster_url=poster_url,
        original_language=_clean_title(item.get("original_language")),
        vote_count=(
            _nonnegative_int(item["vote_count"]) if "vote_count" in item else None
        ),
    )


def _is_usable_catalog_item(item: dict) -> bool:
    """Return whether a TMDB result can support a stable profile link."""
    movie_id = item.get("id")
    title = _clean_title(item.get("title")) or _clean_title(item.get("original_title"))
    adult = item.get("adult")
    return (
        _positive_tmdb_id(movie_id) is not None
        # TMDB defines this as a boolean. Treat every malformed value as
        # restricted instead of allowing uncertain content through the
        # title, discovery, or shareable-profile paths.
        and (adult is None or adult is False)
        and title is not None
    )


def search_tmdb_movies(query: str, limit: int = 6) -> List[MovieDNA]:
    token = os.getenv("TMDB_READ_TOKEN", "").strip()
    if not token:
        return []

    try:
        response = httpx.get(
            f"{TMDB_API_URL}/search/movie",
            verify=_SSL_CONTEXT,
            params={
                "query": query,
                "include_adult": "false",
                "language": "en-US",
                "page": 1,
            },
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/json",
            },
            timeout=6.0,
        )
        response.raise_for_status()
        payload = response.json()
    except (httpx.HTTPError, ValueError):
        return []

    if not isinstance(payload, dict):
        return []

    results = payload.get("results", [])
    if not isinstance(results, list):
        return []

    movies = []
    for item in results:
        if not isinstance(item, dict) or not _is_usable_catalog_item(item):
            continue
        try:
            movie = _from_tmdb(item)
        except (TypeError, ValueError):
            continue
        # TMDB can return loose keyword matches. Do not let an unrelated item
        # consume the result limit or suppress a later credible title match.
        # This also checks original titles through search_local_movies.
        if not search_local_movies(query, [movie], limit=1):
            continue
        movies.append(movie)

    # Rank the full (single-page) candidate pool before applying the result
    # limit. An exact full title takes precedence over a sequel whose base
    # title also matches (e.g. "Dune" vs "Dune: Part Two").
    movies.sort(
        key=lambda movie: (
            matches_full_title(query, movie),
            title_match_score(query, movie),
        ),
        reverse=True,
    )
    return movies[:limit]



def get_tmdb_movie(movie_id: str) -> MovieDNA | None:
    """Load an exact TMDB movie for a shareable details link."""
    token = os.getenv("TMDB_READ_TOKEN", "").strip()
    # TMDB IDs are ASCII decimal path components. ``str.isdecimal`` also
    # accepts Unicode digits, which can be converted by ``int`` but produce a
    # different, non-canonical URL when interpolated below.
    canonical_id = normalize_tmdb_id(movie_id)
    if not token or canonical_id is None:
        return None
    requested_id = int(canonical_id)
    try:
        response = httpx.get(
            f"{TMDB_API_URL}/movie/{canonical_id}",
            verify=_SSL_CONTEXT,
            params={"language": "en-US"},
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
            timeout=6.0,
        )
        response.raise_for_status()
        item = response.json()
        if (
            not isinstance(item, dict)
            or not _is_usable_catalog_item(item)
            or item["id"] != requested_id
        ):
            return None
        genre_ids = _genre_ids(item.get("genres"))
        return _from_tmdb({**item, "genre_ids": genre_ids})
    except (httpx.HTTPError, ValueError, TypeError):
        return None


def _normalize_title(value: str) -> str:
    output = []
    last_base_is_latin = False
    for char in unicodedata.normalize("NFKD", value.casefold()):
        category = unicodedata.category(char)
        if category.startswith("M"):
            if not last_base_is_latin:
                output.append(char)
        elif category.startswith(("L", "N")):
            output.append(char)
            last_base_is_latin = "LATIN" in unicodedata.name(char, "")
        else:
            output.append(" ")
            last_base_is_latin = False

    return " ".join("".join(output).split())


def _normalized_title_variants(value: str) -> List[str]:
    variants = [_normalize_title(value)]
    if ":" in value:
        variants.append(_normalize_title(value.split(":", 1)[0]))
    return list(dict.fromkeys(variant for variant in variants if variant))


def matches_full_title(query: str, movie: MovieDNA) -> bool:
    normalized_query = _normalize_title(query)
    return bool(normalized_query) and any(
        _normalize_title(candidate) == normalized_query
        for candidate in (movie.title, movie.original_title or "")
        if candidate
    )


def has_exact_local_title(query: str, movies: Sequence[MovieDNA]) -> bool:
    normalized_query = _normalize_title(query)
    if not normalized_query:
        return False

    return any(
        normalized_query in _normalized_title_variants(candidate)
        for movie in movies
        for candidate in (movie.title, movie.original_title or "")
        if candidate
    )


def search_local_movies(
    query: str,
    movies: Sequence[MovieDNA],
    limit: int = 6,
) -> List[MovieDNA]:
    """Return credible title matches from the bundled catalog.

    Phrase matches support shortened titles such as "Dune", while the
    similarity threshold tolerates small spelling mistakes without turning a
    failed title lookup into unrelated vibe recommendations.
    """
    normalized_query = _normalize_title(query)
    if not normalized_query:
        return []

    matches = []
    for movie in movies:
        candidates = [movie.title, movie.original_title or ""]
        normalized_candidates = [
            variant
            for candidate in candidates
            if candidate
            for variant in _normalized_title_variants(candidate)
        ]
        if not normalized_candidates:
            continue
        best_similarity = max(
            SequenceMatcher(None, normalized_query, candidate).ratio()
            for candidate in normalized_candidates
        )
        contains_title = any(
            f" {normalized_query} " in f" {candidate} "
            or f" {candidate} " in f" {normalized_query} "
            for candidate in normalized_candidates
        )
        if contains_title or best_similarity >= 0.72:
            exact_full_title = matches_full_title(query, movie)
            matches.append((movie, title_match_score(query, movie), exact_full_title))

    matches.sort(key=lambda item: (item[2], item[1]), reverse=True)
    return [movie for movie, _score, _exact in matches[:limit]]


def resolve_local_movie_profile(
    title: str, movies: Sequence[MovieDNA], year: int | None = None,
) -> MovieDNA | None:
    """Resolve a year-qualified identity, or a legacy title-only link."""
    if year is not None:
        return next(
            (movie for movie in movies if movie.year == year and matches_full_title(title, movie)),
            None,
        )
    matches = search_local_movies(title, movies, limit=1)
    return matches[0] if matches else None


def title_match_score(query: str, movie: MovieDNA) -> float:
    normalized_query = _normalize_title(query)
    candidates = [movie.title, movie.original_title or ""]
    best = max(
        SequenceMatcher(
            None,
            normalized_query,
            variant,
        ).ratio()
        for candidate in candidates
        if candidate
        for variant in _normalized_title_variants(candidate)
    )
    return round(55 + best * 45, 1)


def _discovery_release_bounds(intent: SearchIntent) -> dict[str, str]:
    bounds = {}
    if intent.min_year is not None:
        bounds["primary_release_date.gte"] = f"{intent.min_year:04d}-01-01"
    upper_bounds = [date.today().isoformat()] if intent.prefer_recent else []
    if intent.max_year is not None:
        upper_bounds.append(f"{intent.max_year:04d}-12-31")
    if upper_bounds:
        bounds["primary_release_date.lte"] = min(upper_bounds)
    return bounds


def _discovery_vote_floor(intent: SearchIntent, *, indian: bool) -> int:
    if indian:
        return _MIN_VOTES_INDIAN
    return _MIN_VOTES_RECENT if intent.prefer_recent else _MIN_VOTES


def discover_tmdb_movies(intent: SearchIntent, limit: int = 20) -> List[MovieDNA]:
    """Expand vibe searches using one bounded page of TMDB movie discovery.

    Filters narrow the external candidate set; CineDNA still ranks and
    enforces all final constraints across the combined candidate catalog.
    Failures never prevent recommendations from the curated offline catalog.
    """
    token = os.getenv("TMDB_READ_TOKEN", "").strip()
    if not token:
        return []

    params = {
        "language": "en-US",
        "include_adult": "false",
        "include_video": "false",
        "sort_by": (
            "primary_release_date.desc"
            if intent.prefer_recent
            else "popularity.desc"
        ),
        "page": 1,
    }
    genres = [
        GENRE_IDS[theme.casefold()]
        for theme in intent.include_themes
        if theme.casefold() in GENRE_IDS
    ]
    excluded_genres = [
        GENRE_IDS[theme.casefold()]
        for theme in intent.exclude_themes
        if theme.casefold() in GENRE_IDS
    ]
    if genres:
        params["with_genres"] = "|".join(map(str, dict.fromkeys(genres)))
    if excluded_genres:
        # TMDB treats commas as AND and pipes as OR. Exclude movies matching
        # any unwanted genre so the bounded discovery page is not filled with
        # candidates CineDNA will discard during final ranking.
        params["without_genres"] = "|".join(map(str, dict.fromkeys(excluded_genres)))
    country_filters = list(dict.fromkeys(
        (country, ORIGIN_COUNTRY_CODES[country])
        for country in intent.preferred_countries
        if country in ORIGIN_COUNTRY_CODES
    ))
    if country_filters:
        # A pipe asks TMDB for movies from any requested origin country while
        # keeping multi-country discovery to the same single bounded page.
        params["with_origin_country"] = "|".join(
            country_code for _country, country_code in country_filters
        )
    keyword_themes = [
        theme for theme in intent.include_themes
        if theme.casefold() not in GENRE_IDS
    ]
    keyword_ids: Dict[str, str] = {}
    for theme in keyword_themes[:3]:
        keyword_id = _keyword_id(theme)
        if keyword_id:
            keyword_ids[theme] = keyword_id
    distinct_keyword_ids = list(dict.fromkeys(keyword_ids.values()))
    if distinct_keyword_ids:
        params["with_keywords"] = "|".join(distinct_keyword_ids)
    indian = bool(set(intent.languages) & INDIAN_LANGUAGES) or (
        intent.preferred_countries == ["India"]
    )
    if intent.languages:
        params["with_original_language"] = "|".join(intent.languages)
    # New releases have had less time to collect votes, not none at all.
    params["vote_count.gte"] = _discovery_vote_floor(intent, indian=indian)
    if not intent.prefer_recent:
        # Popularity alone surfaces brand-new, barely rated releases. Require
        # a real audience so vibe results are films people actually rate well.
        params["sort_by"] = "vote_count.desc" if keyword_ids else "popularity.desc"
        params["vote_average.gte"] = 6.4
    params.update(_discovery_release_bounds(intent))

    try:
        response = httpx.get(
            f"{TMDB_API_URL}/discover/movie",
            verify=_SSL_CONTEXT,
            params=params,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/json",
            },
            timeout=4.0,
        )
        response.raise_for_status()
        payload = response.json()
    except (httpx.HTTPError, ValueError):
        return []

    if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
        return []

    movies = []
    country_hints = [country for country, _country_code in country_filters]
    for item in payload["results"]:
        if len(movies) >= limit:
            break
        if not isinstance(item, dict) or not _is_usable_catalog_item(item):
            continue
        try:
            # TMDB applies with_origin_country to discovery but list results do
            # not consistently include origin_country. A single requested
            # country is therefore a safe fallback for the generated profile.
            movie = _from_tmdb(item, country_hints=country_hints)
        except (TypeError, ValueError):
            continue
        if keyword_ids:
            # One filter ID proves the keyword matched. OR discovery does not
            # reveal which ID matched, so only credit themes evidenced by text.
            confirmed_themes = [
                theme for theme in keyword_ids
                if len(distinct_keyword_ids) == 1
                or _contains_term(movie.summary.casefold(), theme.casefold())
            ]
            movie = movie.model_copy(update={
                "themes": list(dict.fromkeys([*movie.themes, *confirmed_themes]))
            })
        if matches_year_range(movie, intent) and matches_language(movie, intent):
            movies.append(movie)
    return movies


def _keyword_id_uncached(term: str) -> str | None:
    """Fetch the TMDB keyword id for a theme like "heist" or "time travel"."""
    data = _tmdb_get("/search/keyword", {"query": term})
    wanted = term.casefold().strip()
    results = (data or {}).get("results")
    if not isinstance(results, list):
        return None
    for item in results:
        if not isinstance(item, dict):
            continue
        keyword_id = _positive_tmdb_id(item.get("id"))
        name = _clean_title(item.get("name"))
        if keyword_id and name and name.casefold() == wanted:
            return keyword_id
    return None


class _KeywordLookupMiss(Exception):
    """Keep transient keyword misses out of the successful cache."""


@lru_cache(maxsize=256)
def _cached_keyword_id(term: str) -> str:
    keyword_id = _keyword_id_uncached(term)
    if keyword_id is None:
        # functools does not cache raised exceptions, so a timeout or other
        # temporary TMDB failure remains retryable on the next search.
        raise _KeywordLookupMiss
    return keyword_id


def _keyword_id(term: str) -> str | None:
    """Return cached keyword matches while leaving misses retryable."""
    try:
        return _cached_keyword_id(term)
    except _KeywordLookupMiss:
        return None


# Preserve cache controls used by tests and operational maintenance.
_keyword_id.cache_clear = _cached_keyword_id.cache_clear
_keyword_id.cache_info = _cached_keyword_id.cache_info


TMDB_LOGO_BASE = "https://image.tmdb.org/t/p/w92"
_PROVIDER_KINDS = (("flatrate", "stream"), ("free", "free"), ("ads", "free"), ("rent", "rent"), ("buy", "buy"))


def _tmdb_get(path: str, params: dict | None = None) -> dict | None:
    token = os.getenv("TMDB_READ_TOKEN", "").strip()
    if not token:
        return None
    try:
        response = httpx.get(
            f"{TMDB_API_URL}{path}",
            verify=_SSL_CONTEXT,
            params=params or {},
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
            timeout=6.0,
        )
        response.raise_for_status()
        data = response.json()
        return data if isinstance(data, dict) else None
    except (httpx.HTTPError, ValueError, TypeError):
        return None


def resolve_tmdb_id(title: str, year: int | None = None) -> str | None:
    """Find the TMDB id for a curated catalog movie by title and year."""
    wanted = _normalize_title(title)
    if not wanted:
        return None
    params = {"query": title, "include_adult": "false", "language": "en-US"}
    if year:
        params["year"] = year
    data = _tmdb_get("/search/movie", params)
    raw_results = (data or {}).get("results")
    if not isinstance(raw_results, list):
        return None
    results = [
        item for item in raw_results
        if isinstance(item, dict) and _is_usable_catalog_item(item)
    ]
    matches = [
        item for item in results
        if wanted in {
            _normalize_title(str(item.get("title") or "")),
            _normalize_title(str(item.get("original_title") or "")),
        }
    ]
    if matches:
        if year:
            matching_year = next(
                (item for item in matches if _release_year(item.get("release_date")) == year),
                None,
            )
            unknown_year = next(
                (item for item in matches if _release_year(item.get("release_date")) == 0),
                None,
            )
            best = matching_year or unknown_year
            return _positive_tmdb_id(best.get("id")) if best else None
        return _positive_tmdb_id(matches[0].get("id"))

    # The provider can return unrelated films. A fallback must resemble the
    # requested title, and confirm its year when the caller supplied one.
    candidates = []
    for item in results:
        if year and _release_year(item.get("release_date")) != year:
            continue
        try:
            candidates.append(_from_tmdb(item))
        except (TypeError, ValueError):
            continue
    matching = search_local_movies(title, candidates, limit=1)
    return matching[0].source_id if matching else None


def get_watch_providers(movie_id: str, region: str = "US") -> dict | None:
    """Return JustWatch listings via TMDB, or None when the lookup fails."""
    empty = {"region": region, "link": None, "providers": []}
    canonical_id = normalize_tmdb_id(movie_id)
    if canonical_id is None or not re.fullmatch(r"[A-Z]{2}", region):
        return empty
    data = _tmdb_get(f"/movie/{canonical_id}/watch/providers")
    results = (data or {}).get("results")
    if not isinstance(results, dict):
        return None
    info = results.get(region, {})
    if not isinstance(info, dict):
        return None
    seen: set[str] = set()
    providers = []
    for key, kind in _PROVIDER_KINDS:
        items = info.get(key)
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict):
                continue
            raw_name = _clean_title(item.get("provider_name"))
            if not raw_name:
                continue
            name = " ".join(raw_name.split())
            if not name or len(name) > 100:
                continue
            identity = name.casefold()
            if identity in seen:
                continue
            seen.add(identity)
            providers.append({
                "name": name,
                "kind": kind,
                "logo_url": _image(TMDB_LOGO_BASE, item.get("logo_path")),
            })
    link = _tmdb_watch_url(info.get("link"))
    return {"region": region, "link": link, "providers": providers}


# ---------------------------------------------------------------------------
# Posters for curated movies and full movie details
# ---------------------------------------------------------------------------
from concurrent.futures import ThreadPoolExecutor  # noqa: E402

TMDB_BACKDROP_BASE = "https://image.tmdb.org/t/p/w1280"
TMDB_PROFILE_BASE = "https://image.tmdb.org/t/p/w185"


def _lookup_artwork_uncached(title: str, year: int) -> tuple[str | None, str | None]:
    """Fetch a TMDB identity and poster for one curated title."""
    params = {"query": title, "include_adult": "false", "language": "en-US"}
    if year:
        params["year"] = year
    data = _tmdb_get("/search/movie", params)
    raw_results = (data or {}).get("results")
    results = [
        item for item in raw_results
        if isinstance(item, dict) and _is_usable_catalog_item(item)
    ] if isinstance(raw_results, list) else []
    if not results:
        return None, None
    wanted = _normalize_title(title)
    matches = [
        r for r in results
        if wanted in {
            _normalize_title(str(r.get("title") or "")),
            _normalize_title(str(r.get("original_title") or "")),
        }
    ]
    best = next(
        (r for r in matches if not year or _release_year(r.get("release_date")) == year),
        None,
    )
    if best is None and year:
        best = next(
            (r for r in matches if _release_year(r.get("release_date")) == 0),
            None,
        )
    if best is None:
        return None, None
    return _positive_tmdb_id(best.get("id")), _poster_url(best.get("poster_path"))


class _ArtworkLookupMiss(Exception):
    """Keep transient artwork misses out of the successful cache."""


@lru_cache(maxsize=512)
def _cached_artwork_lookup(title: str, year: int) -> tuple[str | None, str | None]:
    result = _lookup_artwork_uncached(title, year)
    if result == (None, None):
        raise _ArtworkLookupMiss
    return result


def _cached_lookup(title: str, year: int) -> tuple[str | None, str | None]:
    """Return cached artwork matches while leaving misses retryable."""
    try:
        return _cached_artwork_lookup(title, year)
    except _ArtworkLookupMiss:
        return None, None


_cached_lookup.cache_clear = _cached_artwork_lookup.cache_clear
_cached_lookup.cache_info = _cached_artwork_lookup.cache_info


def with_tmdb_artwork(movies: Sequence[MovieDNA]) -> List[MovieDNA]:
    """Fill in TMDB ids and posters for curated movies that lack them."""
    if not tmdb_is_configured():
        return list(movies)

    def enrich(movie: MovieDNA) -> MovieDNA:
        if movie.source != "cinedna" or movie.poster_url:
            return movie
        try:
            _, poster = _cached_lookup(movie.title, movie.year or 0)
        except Exception:  # artwork is optional; never break a search
            return movie
        return movie.model_copy(update={"poster_url": poster}) if poster else movie

    with ThreadPoolExecutor(max_workers=8) as pool:
        return list(pool.map(enrich, movies))


def _image(base: str, path: object) -> str | None:
    if isinstance(path, str) and re.fullmatch(r"/[A-Za-z0-9._-]+", path):
        return f"{base}{path}"
    return None


def _dict_items(value: object) -> list[dict]:
    """Keep usable objects from an untrusted TMDB collection."""
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _get_movie_details_uncached(movie_id: str) -> dict | None:
    """Everything a movie page needs: cast, crew, runtime, trailer, rating."""
    canonical_id = normalize_tmdb_id(movie_id)
    if canonical_id is None:
        return None
    item = _tmdb_get(
        f"/movie/{canonical_id}",
        {"language": "en-US", "append_to_response": "credits,videos,release_dates"},
    )
    if not isinstance(item, dict) or not item:
        return None
    title = _clean_title(item.get("title")) or _clean_title(item.get("original_title"))
    if title is None:
        # An error envelope or incomplete payload is not a movie record.
        # Leave the lookup retryable rather than caching empty details.
        return None
    payload_id = _positive_tmdb_id(item.get("id"))
    adult = item.get("adult")
    if (
        (payload_id is not None and payload_id != canonical_id)
        or (adult is not None and adult is not False)
    ):
        # Do not attach another release's metadata to a shareable movie URL,
        # or expose content TMDB marks (or malformed data ambiguously marks)
        # as restricted. Missing/malformed IDs remain tolerable because the
        # requested path still supplies a canonical identity.
        return None

    credits = item.get("credits")
    credits = credits if isinstance(credits, dict) else {}
    cast = [
        {
            "name": name,
            "character": _clean_title(c.get("character")) or "",
            "profile_url": _image(TMDB_PROFILE_BASE, c.get("profile_path")),
        }
        for c in _dict_items(credits.get("cast"))
        if (name := _clean_title(c.get("name")))
    ][:12]
    crew = _dict_items(credits.get("crew"))
    directors = [
        name for c in crew
        if c.get("job") == "Director"
        and (name := _clean_title(c.get("name")))
    ]
    writers = list(dict.fromkeys(
        name for c in crew
        if c.get("department") == "Writing"
        and (name := _clean_title(c.get("name")))
    ))[:3]
    composer = next((
        name for c in crew
        if c.get("job") == "Original Music Composer"
        and (name := _clean_title(c.get("name")))
    ), None)
    cinematographer = next((
        name for c in crew
        if c.get("job") == "Director of Photography"
        and (name := _clean_title(c.get("name")))
    ), None)

    video_data = item.get("videos")
    video_data = video_data if isinstance(video_data, dict) else {}
    videos = _dict_items(video_data.get("results"))
    trailer = next(
        (
            v for v in sorted(videos, key=lambda v: (not v.get("official"), v.get("type") != "Trailer"))
            if v.get("site") == "YouTube" and v.get("type") in ("Trailer", "Teaser")
            and re.fullmatch(r"[A-Za-z0-9_-]{6,20}", str(v.get("key") or ""))
        ),
        None,
    )

    release_data = item.get("release_dates")
    release_data = release_data if isinstance(release_data, dict) else {}
    certification = None
    for entry in _dict_items(release_data.get("results")):
        if entry.get("iso_3166_1") == "US":
            certification = next(
                (
                    value for release in _dict_items(entry.get("release_dates"))
                    if (value := _clean_title(release.get("certification")))
                ),
                None,
            )
            break

    return {
        "tmdb_id": payload_id or canonical_id,
        "title": title,
        "tagline": _clean_title(item.get("tagline")),
        "overview": _clean_title(item.get("overview")),
        "release_date": _iso_date(item.get("release_date")),
        "runtime": _positive_int(item.get("runtime")),
        "rating": round(_rating(item.get("vote_average")), 1) or None,
        "vote_count": _nonnegative_int(item.get("vote_count")),
        "certification": certification,
        "genres": [
            name for genre in _dict_items(item.get("genres"))
            if (name := _clean_title(genre.get("name")))
        ],
        "languages": [
            name for language in _dict_items(item.get("spoken_languages"))
            if (name := _clean_title(language.get("english_name")))
        ][:3],
        "budget": _positive_int(item.get("budget")),
        "revenue": _positive_int(item.get("revenue")),
        "poster_url": _image(TMDB_IMAGE_BASE, item.get("poster_path")),
        "backdrop_url": _image(TMDB_BACKDROP_BASE, item.get("backdrop_path")),
        "directors": directors,
        "writers": writers,
        "composer": composer,
        "cinematographer": cinematographer,
        "cast": cast,
        "trailer_youtube_key": trailer.get("key") if trailer else None,
        "homepage": _http_url(item.get("homepage")),
        "imdb_id": _imdb_id(item.get("imdb_id")),
    }


class _MovieDetailsMiss(Exception):
    """Keep optional TMDB detail misses out of the successful cache."""


@lru_cache(maxsize=256)
def _cached_movie_details(movie_id: str) -> dict:
    details = _get_movie_details_uncached(movie_id)
    if details is None:
        # functools does not cache raised exceptions, so transient empty or
        # failed upstream responses remain retryable.
        raise _MovieDetailsMiss
    return details


def get_movie_details(movie_id: str) -> dict | None:
    """Return movie-page details while caching only successful responses."""
    try:
        return _cached_movie_details(movie_id)
    except _MovieDetailsMiss:
        return None


# Preserve cache controls used by tests and operational maintenance.
get_movie_details.cache_clear = _cached_movie_details.cache_clear
get_movie_details.cache_info = _cached_movie_details.cache_info


def trending_movies(limit: int = 12) -> List[MovieDNA]:
    """This week's trending movies on TMDB, as CineDNA profiles."""
    data = _tmdb_get("/trending/movie/week", {"language": "en-US"})
    movies: List[MovieDNA] = []
    for item in _dict_items((data or {}).get("results")):
        if len(movies) >= limit:
            break
        if not _is_usable_catalog_item(item):
            continue
        try:
            movies.append(_from_tmdb(item))
        except (TypeError, ValueError):
            continue
    return movies


def _lookup_movie_uncached(title: str, year: int | None = None) -> MovieDNA | None:
    """Find one specific movie on TMDB by title (and year) as a CineDNA profile."""
    wanted = _normalize_title(title)
    if not wanted:
        return None
    params = {"query": title, "include_adult": "false", "language": "en-US"}

    def search(filters: dict) -> list[dict]:
        data = _tmdb_get("/search/movie", filters)
        return [
            item for item in _dict_items((data or {}).get("results"))
            if _is_usable_catalog_item(item)
        ]

    results = search({**params, "year": year} if year else params)
    if not results and year:
        # Check the full fallback page, not just the most popular remake.
        # Keep applying the requested year to the unfiltered candidates.
        results = search(params)
    exact = [
        r for r in results
        if wanted in {_normalize_title(str(r.get("title") or "")), _normalize_title(str(r.get("original_title") or ""))}
    ]
    if exact and year:
        matching_year = [
            item for item in exact
            if _release_year(item.get("release_date")) == year
        ]
        unknown_year = [
            item for item in exact
            if _release_year(item.get("release_date")) == 0
        ]
        exact = matching_year or unknown_year
        if not exact:
            return None
    if exact:
        for item in exact:
            try:
                return _from_tmdb(item)
            except (TypeError, ValueError):
                continue
        return None

    # A search result isn't proof the AI suggested this film. Reuse credible
    # title matching and require a known matching year for loose aliases.
    candidates = []
    for item in results:
        if year and _release_year(item.get("release_date")) != year:
            continue
        try:
            candidates.append(_from_tmdb(item))
        except (TypeError, ValueError):
            continue
    matches = search_local_movies(title, candidates, limit=1)
    return matches[0] if matches else None


class _LookupMovieMiss(Exception):
    """Keep optional TMDB misses out of the successful lookup cache."""


@lru_cache(maxsize=1024)
def _cached_lookup_movie(title: str, year: int | None = None) -> MovieDNA:
    movie = _lookup_movie_uncached(title, year)
    if movie is None:
        # functools does not cache raised exceptions, so a transient timeout
        # or empty response can be retried on the next request.
        raise _LookupMovieMiss
    return movie


def lookup_movie(title: str, year: int | None = None) -> MovieDNA | None:
    """Find one specific movie while caching only successful TMDB responses."""
    try:
        return _cached_lookup_movie(title, year)
    except _LookupMovieMiss:
        return None


# Preserve the cache controls used by tests and operational maintenance.
lookup_movie.cache_clear = _cached_lookup_movie.cache_clear
lookup_movie.cache_info = _cached_lookup_movie.cache_info


def _is_latin_title(title: str) -> bool:
    """True when every letter is Latin, i.e. readable as an English title."""
    return all(
        "LATIN" in unicodedata.name(char, "")
        for char in title
        if unicodedata.category(char).startswith("L")
    )


# Below this many votes a "similar" film is only shown when nothing better exists.
_SIMILAR_MIN_VOTES = 100


class _SimilarMiss(Exception):
    """Carry a partial or empty answer past the cache so it stays retryable."""

    def __init__(self, movies: tuple[MovieDNA, ...]):
        super().__init__()
        self.movies = movies


# English suggestions under this many votes are dropped when enough stronger
# ones exist.
_SIMILAR_KNOWN_VOTES = 300
_SIMILAR_ENOUGH = 10


@lru_cache(maxsize=512)
def _cached_similar(movie_id: str, limit: int) -> tuple[MovieDNA, ...]:
    requests = [
        (f"/movie/{movie_id}/recommendations", {"language": "en-US", "page": 1}),
        (f"/movie/{movie_id}/similar", {"language": "en-US", "page": 1}),
        (f"/movie/{movie_id}", {"language": "en-US"}),
    ]
    with ThreadPoolExecutor(max_workers=3) as pool:
        *payloads, details = pool.map(lambda request: _tmdb_get(*request), requests)
    language = _clean_title((details or {}).get("original_language"))
    # A successful HTTP response can still be missing the fields needed to
    # rank related movies. Serve usable rows, but retry incomplete lookups.
    failed = not language or any(
        not isinstance((payload or {}).get("results"), list) for payload in payloads
    )

    seen_ids = {movie_id}
    seen_titles: set[tuple[str, int]] = set()

    def usable(items: Sequence[dict]) -> List[MovieDNA]:
        movies = []
        for item in items:
            if not _is_usable_catalog_item(item) or not _poster_url(item.get("poster_path")):
                continue
            try:
                movie = _from_tmdb(item)
            except (TypeError, ValueError):
                continue
            title_key = (_normalize_title(movie.title), movie.year)
            if (
                movie.source_id in seen_ids
                or title_key in seen_titles
                or not _is_latin_title(movie.title)
            ):
                continue
            seen_ids.add(movie.source_id)
            seen_titles.add(title_key)
            movies.append(movie)
        return movies

    # Recommendations first, "similar" fills the rest.
    related = usable([
        item for payload in payloads for item in _dict_items((payload or {}).get("results"))
    ])

    def voted(movies: Sequence[MovieDNA], floor: int) -> List[MovieDNA]:
        return [movie for movie in movies if (movie.vote_count or 0) >= floor]

    if language and language != "en":
        floor = _MIN_VOTES_INDIAN if language in INDIAN_LANGUAGES else _SIMILAR_MIN_VOTES
        same = [movie for movie in related if movie.original_language == language]
        picked = voted(same, floor)
        if len(picked) < limit:
            filters = {
                "language": "en-US",
                "include_adult": "false",
                "include_video": "false",
                "with_original_language": language,
                "sort_by": "vote_average.desc",
                "vote_count.gte": floor,
                "primary_release_date.lte": date.today().isoformat(),
            }
            genres = _genre_ids(details.get("genres"))[:3]
            if genres:
                filters["with_genres"] = "|".join(map(str, genres))
            with ThreadPoolExecutor(max_workers=2) as pool:
                pages = list(pool.map(
                    _discover_page, [{**filters, "page": page} for page in (1, 2)],
                ))
            failed = failed or any(page is None for page in pages)
            # Discovery is a top-up, not a related-film fallback. Only put
            # verified same-language titles above the actual recommendations.
            picked += usable([
                item for items in pages for item in items or []
                if _clean_title(item.get("original_language")) == language
                and _nonnegative_int(item.get("vote_count")) >= floor
            ])
        # Little-known films in the same language, then other languages.
        picked += [movie for movie in same if movie not in picked]
        picked += [movie for movie in related if movie.original_language != language]
    else:
        picked = voted(related, _SIMILAR_KNOWN_VOTES)
        if len(picked) < min(limit, _SIMILAR_ENOUGH):
            picked = voted(related, _SIMILAR_MIN_VOTES) or related

    movies = tuple(picked[:limit])
    if not movies or failed:
        raise _SimilarMiss(movies)
    return movies


def similar_movies(movie_id: str, limit: int = 20) -> List[MovieDNA]:
    """Movies to suggest after this one: TMDB recommendations, then similar."""
    canonical_id = normalize_tmdb_id(movie_id)
    if canonical_id is None or not tmdb_is_configured():
        return []
    try:
        return list(_cached_similar(canonical_id, limit))
    except _SimilarMiss as miss:
        return list(miss.movies)


similar_movies.cache_clear = _cached_similar.cache_clear


# ---------------------------------------------------------------------------
# A deeper candidate pool for long result lists
# ---------------------------------------------------------------------------
_PAGE_CACHE: dict[tuple, tuple[float, list[dict]]] = {}
_PAGE_CACHE_SIZE = 600
_PAGE_CACHE_SECONDS = 6 * 60 * 60

# Few Indian-language films ever collect hundreds of TMDB votes, so the usual
# floor would empty those searches.
_MIN_VOTES = 300
_MIN_VOTES_INDIAN = 40
_MIN_VOTES_RECENT = 150

LANGUAGE_WORDS = {
    "tollywood": ("te",), "kollywood": ("ta",), "mollywood": ("ml",), "sandalwood": ("kn",),
    "korean": ("ko",), "japanese": ("ja",), "anime": ("ja",), "spanish": ("es",), "french": ("fr",),
    "telugu": ("te",), "tamil": ("ta",), "malayalam": ("ml",), "kannada": ("kn",),
    "hindi": ("hi",), "bollywood": ("hi",), "bengali": ("bn",), "marathi": ("mr",),
    "punjabi": ("pa",), "gujarati": ("gu",), "south indian": ("ta", "te", "ml", "kn"),
}


def requested_languages(query: str) -> tuple[str, ...]:
    """Languages named in the request; a country filter can't tell them apart."""
    text = " ".join(re.findall(r"[a-z]+", query.casefold()))
    codes: list[str] = []
    for word, languages in LANGUAGE_WORDS.items():
        # "like The French Dispatch" names a film, not a language.
        if re.search(rf"(?<!\bnot )(?<!\bno )(?<!\bnon )(?<!\blike the )\b{word}\b", text):
            codes.extend(languages)
    return tuple(dict.fromkeys(codes))


def _discover_page(params: dict) -> list[dict] | None:
    """One cached page of raw discovery results, or None when TMDB fails."""
    key = tuple(sorted(params.items()))
    hit = _PAGE_CACHE.get(key)
    if hit and monotonic() - hit[0] < _PAGE_CACHE_SECONDS:
        return hit[1]
    data = _tmdb_get("/discover/movie", params)
    if not data or not isinstance(data.get("results"), list):
        return None
    items = _dict_items(data["results"])
    if len(_PAGE_CACHE) >= _PAGE_CACHE_SIZE:
        _PAGE_CACHE.clear()
    _PAGE_CACHE[key] = (monotonic(), items)
    return items


def _pool_filters(intent: SearchIntent, languages: Sequence[str]) -> tuple[dict, list[int], list[str]]:
    """The filters and quality floors every deeper discovery page must pass."""
    genres = list(dict.fromkeys(
        GENRE_IDS[theme.casefold()]
        for theme in intent.include_themes
        if theme.casefold() in GENRE_IDS
    ))
    excluded = list(dict.fromkeys(
        GENRE_IDS[theme.casefold()]
        for theme in intent.exclude_themes
        if theme.casefold() in GENRE_IDS
    ))
    countries = list(dict.fromkeys(
        country for country in intent.preferred_countries
        if country in ORIGIN_COUNTRY_CODES
    ))
    indian = countries == ["India"] or bool(set(languages) & INDIAN_LANGUAGES)

    base = {
        "language": "en-US",
        "include_adult": "false",
        "include_video": "false",
        "sort_by": "popularity.desc",
        "vote_count.gte": _discovery_vote_floor(intent, indian=indian),
        "vote_average.gte": 6.4,
        **_discovery_release_bounds(intent),
    }
    if intent.prefer_recent:
        base["sort_by"] = "primary_release_date.desc"
    if excluded:
        base["without_genres"] = "|".join(map(str, excluded))
    if countries:
        base["with_origin_country"] = "|".join(ORIGIN_COUNTRY_CODES[c] for c in countries)
    if languages:
        base["with_original_language"] = "|".join(languages)
    return base, genres, countries


def _pool_movie(item: dict, intent: SearchIntent, countries: Sequence[str]) -> MovieDNA | None:
    """A discovery row as a movie, or None when it should never be listed."""
    if not _is_usable_catalog_item(item) or not _poster_url(item.get("poster_path")):
        return None
    try:
        movie = _from_tmdb(item, country_hints=countries)
    except (TypeError, ValueError):
        return None
    if not (
        _is_latin_title(movie.title)
        and matches_year_range(movie, intent)
        and matches_language(movie, intent)
    ):
        return None
    return movie


def discover_tmdb_pool(
    intent: SearchIntent, languages: Sequence[str] = (),
) -> tuple[List[tuple[MovieDNA, bool]], bool]:
    """Many discovery pages at once, for lists of 50 or more films.

    Returns ``(movie, matched_keyword)`` pairs plus whether every page loaded.
    Years, excluded genres, origin country, language and the quality floors
    apply to every page; what differs is how the request's genres and keywords
    are combined, from narrowest to broadest.
    """
    if not tmdb_is_configured():
        return [], True
    if languages:
        intent = intent.model_copy(update={"languages": list(languages)})
    base, genres, countries = _pool_filters(intent, intent.languages)
    terms = [t for t in intent.include_themes if t.casefold() not in GENRE_IDS][:5]
    with ThreadPoolExecutor(max_workers=8) as pool:
        keywords = [
            (term, keyword_id)
            for term, keyword_id in zip(terms, pool.map(_keyword_id, terms))
            if keyword_id
        ]
        # (filters, keyword theme the page proves, pages)
        plans: list[tuple[dict, str | None, int]] = [
            ({"with_keywords": keyword_id}, term, 3) for term, keyword_id in keywords
        ]
        if len(genres) > 1:
            plans.append(({"with_genres": ",".join(map(str, genres[:2]))}, None, 3))
        if genres:
            plans.append(({"with_genres": "|".join(map(str, genres))}, None, 5))
        else:
            plans.append(({}, None, 5))
        requests = [
            ({**base, **filters, "page": page}, theme)
            for filters, theme, pages in plans
            for page in range(1, pages + 1)
        ]
        pages = list(pool.map(_discover_page, [params for params, _ in requests]))

    found: dict[str, tuple[MovieDNA, bool]] = {}
    for (_, theme), items in zip(requests, pages):
        for item in items or []:
            movie = _pool_movie(item, intent, countries)
            if movie is None:
                continue
            movie, proven = found.get(movie.source_id) or (movie, False)
            if theme and theme not in movie.themes:
                movie = movie.model_copy(update={"themes": [*movie.themes, theme]})
            found[movie.source_id] = (movie, proven or theme is not None)
    return list(found.values()), all(items is not None for items in pages)


# Genres close enough to stand in when the requested ones run out.
_NEARBY_GENRES = {
    28: (12, 53, 80), 12: (28, 14, 10751), 16: (10751, 14, 12), 35: (10749, 10751, 18),
    80: (53, 9648, 18), 99: (36,), 18: (10749, 36, 80), 10751: (16, 35, 12),
    14: (12, 878, 16), 36: (18, 10752), 27: (53, 9648), 10402: (18, 35),
    9648: (53, 80, 18), 10749: (35, 18), 878: (12, 28, 14), 53: (80, 9648, 18),
    10752: (36, 18, 28), 37: (28, 12, 18), 10770: (18,),
}


def topup_tiers(intent: SearchIntent) -> Iterator[List[MovieDNA]]:
    """Ever broader discovery tiers for a list that is still short.

    Keywords are dropped: first the requested genres, then nearby ones, then
    any genre. Language, country, years, exclusions and the quality floors
    stay. Each tier is fetched only when the caller asks for it.
    """
    if not tmdb_is_configured():
        return
    base, genres, countries = _pool_filters(intent, intent.languages)
    base["sort_by"] = "vote_count.desc"
    family = GENRE_IDS["family"]
    if "family friendly" in (theme.casefold() for theme in intent.include_themes):
        tiers = [str(family)]
    else:
        nearby = dict.fromkeys(
            near for genre in genres for near in _NEARBY_GENRES.get(genre, ())
            if near not in genres
        )
        tiers = [*(["|".join(map(str, group)) for group in (genres, nearby) if group]), None]
    for with_genres in tiers:
        filters = {"with_genres": with_genres} if with_genres else {}
        with ThreadPoolExecutor(max_workers=5) as pool:
            pages = list(pool.map(
                _discover_page, [{**base, **filters, "page": page} for page in range(1, 6)],
            ))
        yield [
            movie
            for items in pages
            for item in items or []
            if (movie := _pool_movie(item, intent, countries)) is not None
        ]
