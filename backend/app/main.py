import logging
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.data.movies import MOVIES
from app.models import MovieDNA, SearchIntent, SearchRequest, SearchResponse, SearchResult, TasteRequest
from app.services.taste import build_taste_intent
from app.services.ai_search import ai_search
from app.services.expand import EXPAND_ABOVE, fill_results
from app.services.link_previews import mount_frontend
from app.services.llm import llm_enabled
from app.services.ai import (
    build_match_reason,
    is_reference_recommendation,
    is_topic_request,
    parse_search_intent,
)
from app.services.poster_pool import poster_pool
from app.services.provider_links import provider_url
from app.services.scoring import rank_movies
from app.services.tmdb import (
    trending_movies,
    get_movie_details,
    with_tmdb_artwork,
    get_watch_providers,
    resolve_tmdb_id,
    resolve_local_movie_profile,
    discover_tmdb_movies,
    discover_tmdb_pool,
    get_tmdb_movie,
    has_exact_local_title,
    looks_like_title_query,
    matches_full_title,
    normalize_tmdb_id,
    search_local_movies,
    search_tmdb_movies,
    similar_movies,
    title_match_score,
    tmdb_is_configured,
    topup_tiers,
)

log = logging.getLogger(__name__)

# Uvicorn leaves application loggers silent below WARNING; show why a search
# fell back and how long each phase took.
_app_log = logging.getLogger("app")
if not _app_log.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))
    _app_log.addHandler(_handler)
    _app_log.setLevel(logging.INFO)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Warm the landing page's poster wall; the build runs on its own thread.
    poster_pool.start()
    yield


app = FastAPI(title="CineDNA API", version="0.2.0", lifespan=lifespan)

allowed_origins = [
    origin.strip()
    for origin in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",")
    if origin.strip()
]
# The API is public and read-only: no cookies, sessions or auth headers. So it
# can safely answer any origin, which lets embedded previews (such as a page in
# a sandboxed iframe, whose origin is "null") and separately hosted frontends
# call it. Credentials stay off, so browsers never send cookies with these
# requests. CORS_ORIGINS is still honoured for explicit lists.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if "*" in allowed_origins else allowed_origins,
    allow_origin_regex=".*",
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


def _is_duplicate_catalog_movie(
    movie: MovieDNA,
    candidates: list[MovieDNA],
) -> bool:
    """Match one release across translated, punctuated, and accented titles.

    TMDB list responses can omit ``release_date``. Treat that unknown year as
    compatible with an exact title alias so the incomplete copy does not sit
    beside the curated movie. Keep same-title releases with two known,
    different years distinct (for example, remakes).
    """
    aliases = [movie.title, movie.original_title or ""]
    return any(
        (
            candidate.year == movie.year
            or candidate.year <= 0
            or movie.year <= 0
        )
        and any(
            matches_full_title(alias, candidate)
            for alias in aliases
            if alias
        )
        for candidate in candidates
    )


def _is_same_movie_identity(movie: MovieDNA, reference: MovieDNA) -> bool:
    """Match the exact referenced release without hiding same-title remakes."""
    if (
        movie.source == reference.source
        and movie.source_id
        and movie.source_id == reference.source_id
    ):
        return True
    if movie.year != reference.year:
        return False
    return any(
        matches_full_title(alias, movie)
        for alias in (reference.title, reference.original_title or "")
        if alias
    )


def _is_rated_movie(movie: MovieDNA, rated: MovieDNA) -> bool:
    """Match a movie the viewer already rated, without hiding its remakes.

    The curated catalog and TMDB can date one release a year apart, and either
    copy can lack a year, so those count as the same movie across sources.
    """
    if _is_same_movie_identity(movie, rated):
        return True
    years_known = movie.year > 0 and rated.year > 0
    if years_known and (
        movie.source == rated.source or abs(movie.year - rated.year) > 1
    ):
        return False
    return any(
        matches_full_title(alias, movie)
        for alias in (rated.title, rated.original_title or "")
        if alias
    )


def _discover(intent: SearchIntent, limit: int) -> tuple[list, list]:
    """The quick discovery page and, for long lists, the deeper pool at once."""
    if not tmdb_is_configured():
        return [], []
    with ThreadPoolExecutor(max_workers=2) as pool:
        quick = pool.submit(discover_tmdb_movies, intent)
        deep = pool.submit(discover_tmdb_pool, intent) if limit > EXPAND_ABOVE else None
        return quick.result(), deep.result()[0] if deep else []


def _curated_pool() -> list[tuple[MovieDNA, bool]]:
    """The bundled catalog, shaped like the deeper discovery pool."""
    return [(movie, False) for movie in with_tmdb_artwork(MOVIES)]


@app.get("/api/health")
@app.get("/health")
def health():
    return {
        "status": "ok",
        "movies": len(MOVIES),
        "tmdb_enabled": tmdb_is_configured(),
        "revision": (
            os.getenv("VERCEL_GIT_COMMIT_SHA")
            or os.getenv("RENDER_GIT_COMMIT")
            or "local"
        ),
    }


@app.get("/api/movies")
@app.get("/movies")
def list_movies():
    return MOVIES



@app.get("/api/movie", response_model=MovieDNA)
def get_movie_profile(
    title: str = Query(min_length=1, max_length=200),
    source: Literal["cinedna", "tmdb"] = "cinedna",
    source_id: str | None = None,
    year: int | None = Query(default=None, ge=1870, le=2100),
):
    """Resolve movie details for a URL that can be refreshed or shared."""
    if source == "tmdb":
        if source_id:
            movie = get_tmdb_movie(source_id)
            if movie is not None:
                return movie
        # A TMDB ID identifies one specific movie. Falling back to a fuzzy
        # title match can silently replace it with a remake, sequel, or an
        # entirely different movie when the ID is missing, stale, or
        # unavailable.
        raise HTTPException(status_code=404, detail="Movie profile not found")

    movie = resolve_local_movie_profile(title, MOVIES, year)
    if movie is not None:
        return movie
    # A CineDNA link identifies the bundled catalog just as a TMDB link
    # identifies one external record. Do not silently replace a removed,
    # renamed, or misspelled local profile with a different external movie.
    raise HTTPException(status_code=404, detail="Movie profile not found")


_SUPABASE_URL = re.compile(r"https://[a-z0-9-]{3,64}\.supabase\.co")


@app.get("/api/config")
def public_config():
    """Public, non-secret settings the browser needs at runtime.

    Sign-in is optional: when SUPABASE_URL and SUPABASE_ANON_KEY are not both
    set (or look wrong), ``auth`` is null and the app hides account features.
    The anon key is designed to be public; row-level security protects data.
    """
    url = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
    key = os.getenv("SUPABASE_ANON_KEY", "").strip()
    usable = bool(_SUPABASE_URL.fullmatch(url)) and 20 <= len(key) <= 2000 and key.isascii() and " " not in key
    return {"auth": {"supabase_url": url, "supabase_anon_key": key} if usable else None}


@app.get("/api/trending", response_model=list[MovieDNA])
def trending(limit: int = Query(default=12, ge=1, le=20)):
    """Movies trending on TMDB this week (empty without a TMDB token)."""
    if not tmdb_is_configured():
        return []
    return trending_movies(limit)


@app.get("/api/poster-pool")
def get_poster_pool():
    """Top-rated titles for the poster wall; the client shuffles them."""
    payload = poster_pool.response()
    headers = {"Cache-Control": "public, max-age=3600"} if payload["ready"] else None
    return JSONResponse(payload, headers=headers)


@app.get("/api/details")
def movie_details(
    title: str = Query(default="", max_length=200),
    year: int | None = Query(default=None, ge=1870, le=2100),
    source_id: str | None = Query(default=None, max_length=12),
):
    """Cast, crew, runtime, trailer and artwork for one movie."""
    if not tmdb_is_configured():
        return {"available": False}
    movie_id = normalize_tmdb_id(source_id)
    if movie_id is None and title.strip():
        movie_id = resolve_tmdb_id(title.strip(), year)
    details = get_movie_details(movie_id) if movie_id else None
    if not details:
        return {"available": True, "found": False}
    return {"available": True, "found": True, **details}


@app.get("/api/similar", response_model=list[MovieDNA])
def suggested_movies(
    title: str = Query(default="", max_length=200),
    year: int | None = Query(default=None, ge=1870, le=2100),
    source_id: str | None = Query(default=None, max_length=12),
    limit: int = Query(default=20, ge=1, le=30),
):
    """Movies to watch next, shown under the one the viewer picked."""
    if not tmdb_is_configured():
        return []
    movie_id = normalize_tmdb_id(source_id)
    if movie_id is None and title.strip():
        movie_id = resolve_tmdb_id(title.strip(), year)
    return similar_movies(movie_id, limit) if movie_id else []


@app.get("/api/providers")
def watch_providers(
    title: str = Query(default="", max_length=200),
    year: int | None = Query(default=None, ge=1870, le=2100),
    source_id: str | None = Query(default=None, max_length=12),
    region: str = Query(default="US", min_length=2, max_length=2),
):
    """Streaming / rent / buy options for a movie in one country."""
    region = region.upper()
    if not tmdb_is_configured():
        return {"region": region, "link": None, "providers": [], "available": False}
    movie_id = normalize_tmdb_id(source_id)
    if movie_id is None and title.strip():
        movie_id = resolve_tmdb_id(title.strip(), year)
    if movie_id is None:
        return {"region": region, "link": None, "providers": [], "available": True}
    providers = get_watch_providers(movie_id, region)
    if providers is None:
        raise HTTPException(status_code=503, detail="Streaming data is temporarily unavailable")
    return {**_with_direct_links(providers, movie_id, title, year, region), "available": True}


def _with_direct_links(
    providers: dict, movie_id: str, title: str, year: int | None, region: str,
) -> dict:
    """Give every provider a link to the title on that service."""
    title = title.strip()
    if not title and providers["providers"]:
        # A lookup by id alone still needs the name to search each service for.
        details = get_movie_details(movie_id) or {}
        title = details.get("title") or ""
        release = details.get("release_date") or ""
        year = year or (int(release[:4]) if release else None)
    return {
        **providers,
        "providers": [
            {**item, "url": provider_url(item["name"], title, year, region)}
            for item in providers["providers"]
        ],
    }


@app.post("/api/search", response_model=SearchResponse)
@app.post("/search", response_model=SearchResponse)
def search_movies(request: SearchRequest):
    intent_movies = (
        [request.reference_movie, *MOVIES]
        if request.reference_movie is not None
        else MOVIES
    )
    intent = parse_search_intent(
        request.query,
        intent_movies,
        reference_movie=request.reference_movie,
    )
    has_vibe_preferences = any((
        intent.target_dimensions,
        intent.include_themes,
        intent.exclude_themes,
        intent.preferred_countries,
        intent.excluded_countries,
        intent.languages,
        intent.excluded_languages,
        intent.reference_titles,
        intent.excluded_titles,
        intent.min_year is not None,
        intent.max_year is not None,
        intent.prefer_recent,
    ))
    title_limit = min(request.limit, EXPAND_ABOVE)
    local_title_matches = search_local_movies(
        request.query,
        MOVIES,
        title_limit,
    )
    reference_recommendation = (
        request.mode == "auto"
        and bool(intent.reference_titles)
        and is_reference_recommendation(request.query, intent_movies)
    )
    should_search_titles = request.mode == "title" or (
        request.mode == "auto"
        and request.reference_movie is None
        and not reference_recommendation
        and not intent.excluded_titles
        and (
            has_exact_local_title(request.query, MOVIES)
            or (
                not is_topic_request(request.query)
                and not intent.excluded_languages
                and (
                    (
                        bool(local_title_matches)
                        and intent.min_year is None
                        and intent.max_year is None
                    )
                    or looks_like_title_query(request.query, has_vibe_preferences)
                )
            )
        )
    )
    if should_search_titles:
        external_movies = (
            search_tmdb_movies(request.query, title_limit)
            if tmdb_is_configured()
            else []
        )
        if external_movies:
            title_movies = list(external_movies)
            curated_exact = [
                movie for movie in local_title_matches
                if matches_full_title(request.query, movie)
            ]
            included_curated_exact = bool(curated_exact) and not any(
                matches_full_title(request.query, movie) for movie in external_movies
            )
            if included_curated_exact:
                title_movies.extend(curated_exact)

            intent = SearchIntent(
                target_dimensions={},
                explanation=(
                    "Matched your title across TMDB's movie catalog and "
                    "CineDNA's curated catalog."
                    if included_curated_exact
                    else "Matched your title against TMDB's movie catalog, "
                    "including alternate and translated titles."
                ),
            )
            results = [
                SearchResult(
                    movie=movie,
                    score=title_match_score(request.query, movie),
                    why=(
                        "Exact title match from CineDNA's curated catalog. "
                        "Open the movie to inspect its DNA profile."
                        if movie.source == "cinedna"
                        else "Title match from the TMDB catalog. Open the "
                        "movie to inspect its generated CineDNA profile."
                    ),
                )
                for movie in with_tmdb_artwork(title_movies)
            ]
            results.sort(
                key=lambda item: (
                    matches_full_title(request.query, item.movie),
                    item.score,
                ),
                reverse=True,
            )
            return SearchResponse(
                query=request.query,
                intent=intent,
                results=results[:title_limit],
                ai_provider="tmdb-catalog+heuristic-dna",
            )

        if local_title_matches:
            intent = SearchIntent(
                target_dimensions={},
                explanation="Matched your title against CineDNA's curated movie catalog.",
            )
            return SearchResponse(
                query=request.query,
                intent=intent,
                results=[
                    SearchResult(
                        movie=movie,
                        score=title_match_score(request.query, movie),
                        why="Title match from CineDNA's curated catalog. Open the movie to inspect its DNA profile.",
                    )
                    for movie in with_tmdb_artwork(local_title_matches)
                ],
                ai_provider="cinedna-title-catalog",
            )

        return SearchResponse(
            query=request.query,
            intent=SearchIntent(
                target_dimensions={},
                explanation="No movie title matched. Check the spelling or switch to Describe a vibe.",
            ),
            results=[],
            ai_provider="cinedna-title-catalog",
        )

    if llm_enabled() and tmdb_is_configured() and request.reference_movie is None:
        ai_result = ai_search(request.query, request.limit, MOVIES)
        if ai_result is not None:
            ai_intent, ai_results = ai_result
            return SearchResponse(
                query=request.query,
                intent=ai_intent,
                results=ai_results,
                ai_provider="gemini+tmdb",
            )
        log.info("Using rule-based search: AI search gave no result")
    else:
        log.info(
            "Using rule-based search: %s",
            "no Gemini key" if not llm_enabled()
            else "no TMDB token" if not tmdb_is_configured()
            else "reference movie supplied",
        )

    # Discover a larger candidate pool instead of limiting vibe results to
    # the small hand-curated catalog. Keep the offline catalog on API failures.
    started = time.monotonic()
    external_movies, discovered = _discover(intent, request.limit)
    # The curated catalog doesn't record language, so it only stands in for a
    # named one when TMDB has nothing to offer.
    candidates = [] if intent.languages and (external_movies or discovered) else list(MOVIES)
    for movie in external_movies:
        if not _is_duplicate_catalog_movie(movie, candidates):
            candidates.append(movie)
    log.info("Rule-based search: discovery took %.1fs", time.monotonic() - started)

    allowed_reference_titles: tuple[str, ...] = ()
    if request.reference_movie is not None:
        # Explicit references carry a release identity, unlike title-only
        # references inferred from free text. Remove that exact release from
        # the pool, then stop the generic title blocker from also hiding
        # distinct remakes with the same display title.
        candidates = [
            movie
            for movie in candidates
            if not _is_same_movie_identity(movie, request.reference_movie)
        ]
        allowed_reference_titles = tuple(
            alias
            for alias in (
                request.reference_movie.title,
                request.reference_movie.original_title or "",
            )
            if alias
        )

    ranked = rank_movies(
        candidates,
        intent,
        min(request.limit, EXPAND_ABOVE),
        allowed_reference_titles=allowed_reference_titles,
    )

    artwork = with_tmdb_artwork([movie for movie, _ in ranked])
    results = [
        SearchResult(
            movie=movie,
            score=score,
            why=build_match_reason(movie, intent),
        )
        for movie, (_, score) in zip(artwork, ranked)
    ]

    if request.limit > EXPAND_ABOVE:
        results = fill_results(
            results,
            # The curated catalog doesn't record language.
            [*discovered, *([] if intent.languages else _curated_pool())],
            intent,
            request.limit,
            rejected=[request.reference_movie] if request.reference_movie else [],
            allowed_reference_titles=allowed_reference_titles,
            topup=topup_tiers(intent),
        )
        external_movies = external_movies or [movie for movie, _ in discovered]
    log.info(
        "Rule-based search: %.1fs in total, %d results",
        time.monotonic() - started, len(results),
    )

    return SearchResponse(
        query=request.query,
        intent=intent,
        results=results,
        ai_provider="tmdb-discover+rule-based-dna" if external_movies else "rule-based-v0.1",
    )


@app.post("/api/for-you", response_model=SearchResponse)
def for_you(request: TasteRequest):
    """Personal picks from the viewer's thumbs-up / thumbs-down ratings."""
    if not request.liked:
        raise HTTPException(status_code=422, detail="Like at least one movie first.")
    intent = build_taste_intent(request.liked, request.disliked)
    candidates = list(MOVIES)
    external_movies, discovered = _discover(intent, request.limit)
    for movie in external_movies:
        if not _is_duplicate_catalog_movie(movie, candidates):
            candidates.append(movie)
    # Ratings identify one release each, so drop exactly those and stop the
    # title blocker from also hiding remakes the viewer has not rated.
    rated_movies = [*request.liked, *request.disliked]

    def unrated(movie: MovieDNA) -> bool:
        return not any(_is_rated_movie(movie, rated) for rated in rated_movies)

    ranked = rank_movies(
        [movie for movie in candidates if unrated(movie)],
        intent,
        min(request.limit, EXPAND_ABOVE),
        allowed_reference_titles=intent.reference_titles,
    )
    artwork = with_tmdb_artwork([movie for movie, _ in ranked])
    results = [
        SearchResult(movie=movie, score=score, why=build_match_reason(movie, intent))
        for movie, (_, score) in zip(artwork, ranked)
    ]
    if request.limit > EXPAND_ABOVE:
        results = fill_results(
            results,
            [row for row in [*discovered, *_curated_pool()] if unrated(row[0])],
            intent,
            request.limit,
            allowed_reference_titles=intent.reference_titles,
            topup=(
                [movie for movie in tier if unrated(movie)]
                for tier in topup_tiers(intent)
            ),
        )
    return SearchResponse(
        query="For you",
        intent=intent,
        results=results,
        ai_provider="taste-profile",
    )


frontend_dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if frontend_dist.is_dir():
    mount_frontend(app, frontend_dist)
else:
    @app.get("/")
    def root():
        return {"name": "CineDNA API", "status": "online", "docs": "/docs"}

