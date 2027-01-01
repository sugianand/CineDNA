from __future__ import annotations

import re
import unicodedata
from datetime import date
from math import log10, sqrt
from typing import Dict, Iterable, List, Tuple

from app.dimensions import DIMENSION_WEIGHTS
from app.models import MovieDNA, SearchIntent


GENRE_ONLY_PREFERENCES = {
    "family friendly": "family",
}

# Audience-safety requests are constraints, not merely ranking hints. A weak
# thematic match must never place an adult-oriented movie in a kids search.
STRICT_INCLUDE_PREFERENCES = frozenset(GENRE_ONLY_PREFERENCES)


INDIAN_LANGUAGES = {"hi", "te", "ta", "ml", "kn", "bn", "mr", "pa", "gu"}
# The curated catalog records no language, only a country. It is the offline
# fallback, so a country match is the closest it can do; searches that reach
# TMDB leave it out when a language is named.
_LANGUAGE_HOMES = {
    "es": "Spain", "fr": "France", "ja": "Japan", "ko": "South Korea",
    **dict.fromkeys(INDIAN_LANGUAGES, "India"),
}


def matches_language(movie: MovieDNA, intent: SearchIntent) -> bool:
    if intent.excluded_languages and (
        not movie.original_language or movie.original_language in intent.excluded_languages
    ):
        return False
    if not intent.languages:
        return True
    if movie.original_language:
        return movie.original_language in intent.languages
    if movie.source == "cinedna":
        return any(_LANGUAGE_HOMES.get(code) == movie.country for code in intent.languages)
    return False


def confidence_penalty(movie: MovieDNA, intent: SearchIntent) -> float:
    """Points taken off the ranking of a film few people have rated yet.

    Traits are guessed from TMDB metadata, so an untested new release can
    look as good on paper as a classic. Films without a vote count are left
    alone.
    """
    if movie.vote_count is None:
        return 0.0
    well_known = 200 if movie.original_language in INDIAN_LANGUAGES else 2000
    penalty = 0.0
    if movie.vote_count < well_known:
        penalty = 10 * min(1.0, log10(well_known / max(movie.vote_count, 1)))
    today = date.today()
    newest = today.year - (1 if today.month <= 3 else 0)
    if movie.year >= newest and not intent.prefer_recent and intent.min_year is None:
        penalty += 5
    return round(penalty, 1)


def _normalize_term(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", value.casefold()).strip()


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


def matching_preferences(movie: MovieDNA, preferences: Iterable[str]) -> set[str]:
    """Return canonical preferences satisfied by a movie's genres or themes."""
    movie_themes = [_normalize_term(term) for term in movie.themes]
    movie_genres = [_normalize_term(term) for term in movie.genres]
    movie_terms = [*movie_themes, *movie_genres]
    matches = set()
    for preference in preferences:
        normalized = _normalize_term(preference)
        genre_only = GENRE_ONLY_PREFERENCES.get(normalized)
        if genre_only and genre_only in movie_genres:
            matches.add(normalized)
        elif normalized and not genre_only and any(
            f" {normalized} " in f" {movie_term} " for movie_term in movie_terms
        ):
            matches.add(normalized)
    return matches


def dimension_distance(actual: int, desired: int, *, directional: bool) -> int:
    """Measure the trait miss, allowing high or low targets to be exceeded."""
    gap = actual - desired
    if directional and ((desired >= 60 and gap > 0) or (desired <= 40 and gap < 0)):
        return 0
    return abs(gap)


def _dimension_similarity(movie: MovieDNA, target: Dict[str, int], directional: bool = True) -> float:
    """How well a movie satisfies the requested Movie DNA traits.

    Free-text requests are directional: "dark" means *at least* fairly dark,
    so a darker film must not be penalised for overshooting, and "light"
    means *at most* a little dark. Reference searches ("like Inception")
    pass ``directional=False`` and compare the full profile symmetrically.
    """
    if not target:
        return 0.0

    weighted_error = 0.0
    total_weight = 0.0
    matched_weight = 0.0

    for name, desired in target.items():
        weight = DIMENSION_WEIGHTS.get(name, 1.0)
        total_weight += weight
        if name not in movie.dimensions:
            continue

        gap = dimension_distance(movie.dimensions[name], desired, directional=directional)
        weighted_error += weight * (gap / 100.0) ** 2
        matched_weight += weight

    if matched_weight == 0:
        return 0.0

    rmse = sqrt(weighted_error / matched_weight)
    # Scale so a 40-point average miss already counts as a poor fit.
    # Credit only the requested weight supported by the profile's metadata.
    return max(0.0, 1.0 - rmse * 2.5) * (matched_weight / total_weight)


def _theme_similarity(movie: MovieDNA, intent: SearchIntent) -> float:
    include = {_normalize_term(term) for term in intent.include_themes}
    exclude = {_normalize_term(term) for term in intent.exclude_themes}

    if not include and not exclude:
        return 0.5

    excluded = len(matching_preferences(movie, exclude))
    exclusion_score = 1.0 - (excluded / max(1, len(exclude))) if exclude else 1.0

    if not include:
        return max(0.0, min(1.0, exclusion_score))

    included = len(matching_preferences(movie, include))
    include_score = included / len(include)

    return max(0.0, min(1.0, include_score * 0.8 + exclusion_score * 0.2))


def _matches_preferred_country(movie: MovieDNA, intent: SearchIntent) -> bool:
    preferred = {country.casefold() for country in intent.preferred_countries}
    if movie.country.casefold() in preferred:
        return True

    # TMDB applies CineDNA's multi-country origin filter before returning
    # discovery results, but its list response can omit origin_country. Keep
    # those already-filtered candidates eligible without assigning them an
    # inaccurate single-country label.
    return (
        len(preferred) > 1
        and movie.source == "tmdb"
        and movie.country.casefold() == "international"
    )


def _matches_excluded_country(movie: MovieDNA, intent: SearchIntent) -> bool:
    excluded = {country.casefold() for country in intent.excluded_countries}
    if movie.country.casefold() in excluded:
        return True

    # Without a positive TMDB origin filter, missing country metadata cannot
    # prove that a discovery result satisfies a strict country exclusion.
    # Fail closed instead of allowing an unknown origin to bypass the request.
    return (
        bool(excluded)
        and not intent.preferred_countries
        and movie.source == "tmdb"
        and movie.country.casefold() == "international"
    )


def _country_bonus(movie: MovieDNA, intent: SearchIntent) -> float:
    if not intent.preferred_countries:
        return 0.0

    return 0.08 if _matches_preferred_country(movie, intent) else -0.05


def score_movie(movie: MovieDNA, intent: SearchIntent) -> float:
    include = {_normalize_term(t) for t in intent.include_themes if _normalize_term(t)}
    has_dims = bool(intent.target_dimensions)
    is_reference = bool(intent.reference_titles)

    if is_reference:
        dimension_score = _dimension_similarity(movie, intent.target_dimensions, False)
    else:
        # Mostly directional, with a little symmetric closeness so that equally
        # qualifying films are still ordered by how near they sit to the ask.
        dimension_score = (
            _dimension_similarity(movie, intent.target_dimensions, True) * 0.85
            + _dimension_similarity(movie, intent.target_dimensions, False) * 0.15
        )
    theme_score = (
        len(matching_preferences(movie, include)) / len(include) if include else 0.0
    )

    if include and has_dims:
        score = dimension_score * 0.5 + theme_score * 0.5
    elif include:
        score = theme_score
    elif has_dims:
        score = dimension_score
    else:
        # Nothing specific asked for: keep curated order / recency tie-breaks.
        score = 0.6

    exclude = {_normalize_term(t) for t in intent.exclude_themes if _normalize_term(t)}
    if exclude and matching_preferences(movie, exclude):
        score -= 0.5

    score += _country_bonus(movie, intent)

    return round(max(0.0, min(1.0, score)) * 100, 1)


def matches_year_range(movie: MovieDNA, intent: SearchIntent) -> bool:
    # Recent-release discovery already uses today's date as its upper bound.
    # Apply it to individual title lookups too, including AI suggestions.
    if intent.prefer_recent and movie.release_date and movie.release_date > date.today():
        return False
    if intent.min_year is None and intent.max_year is None:
        return True
    if movie.year <= 0:
        return False
    if intent.min_year is not None and movie.year < intent.min_year:
        return False
    if intent.max_year is not None and movie.year > intent.max_year:
        return False
    return True


def matches_hard_constraints(
    movie: MovieDNA,
    intent: SearchIntent,
    allowed_reference_titles: Iterable[str] = (),
) -> bool:
    """Return whether a movie satisfies every non-negotiable search filter."""
    strict_includes = {
        normalized
        for preference in intent.include_themes
        if (normalized := _normalize_term(preference))
        in STRICT_INCLUDE_PREFERENCES
    }
    allowed_references = {
        normalized
        for title in allowed_reference_titles
        if (normalized := _normalize_title(title))
    }
    blocked_reference_titles = [
        title
        for title in intent.reference_titles
        if _normalize_title(title) not in allowed_references
    ]
    blocked_titles = {
        normalized
        for title in [*blocked_reference_titles, *intent.excluded_titles]
        if (normalized := _normalize_title(title))
    }

    return (
        not any(
            _normalize_title(candidate) in blocked_titles
            for candidate in (movie.title, movie.original_title or "")
            if candidate
        )
        and not _matches_excluded_country(movie, intent)
        and not matching_preferences(movie, intent.exclude_themes)
        and (
            not strict_includes
            or strict_includes.issubset(
                matching_preferences(movie, strict_includes)
            )
        )
        and matches_year_range(movie, intent)
        and matches_language(movie, intent)
    )


def rank_movies(
    movies: Iterable[MovieDNA],
    intent: SearchIntent,
    limit: int = 6,
    allowed_reference_titles: Iterable[str] = (),
) -> List[Tuple[MovieDNA, float]]:
    catalog_movies = list(movies)
    allowed_reference_titles = tuple(allowed_reference_titles)
    eligible_movies = [
        movie
        for movie in catalog_movies
        if matches_hard_constraints(movie, intent, allowed_reference_titles)
    ]

    preferred_movies = [
        movie
        for movie in eligible_movies
        if _matches_preferred_country(movie, intent)
    ]
    has_preferred_country_coverage = any(
        _matches_preferred_country(movie, intent)
        for movie in catalog_movies
    )
    if has_preferred_country_coverage:
        eligible_movies = preferred_movies

    includes = {
        n for t in intent.include_themes if (n := _normalize_term(t))
    }
    if includes and not intent.reference_titles:
        catalog_genres = {
            normalized
            for movie in eligible_movies
            for genre in movie.genres
            if (normalized := _normalize_term(genre))
        }
        requested_genres = includes & catalog_genres
        combined_genre_matches = [
            movie
            for movie in eligible_movies
            if requested_genres
            and requested_genres.issubset(
                matching_preferences(movie, requested_genres)
            )
        ]
        on_topic = [
            movie for movie in eligible_movies
            if matching_preferences(movie, includes)
        ]
        # Prefer films that cover every explicitly requested catalog genre.
        # If none do, retain partial matches rather than returning nothing.
        if combined_genre_matches:
            eligible_movies = combined_genre_matches
        elif on_topic:
            eligible_movies = on_topic

    ranked = [
        (movie, round(max(0.0, score_movie(movie, intent) - confidence_penalty(movie, intent)), 1))
        for movie in eligible_movies
    ]
    # Prefer specifically discovered TMDB candidates when scores tie so a
    # growing local catalog cannot crowd them out solely through insertion
    # order. Higher-scoring curated matches still rank ahead as usual.
    ranked.sort(
        key=lambda item: (
            item[1],
            item[0].year if intent.prefer_recent else 0,
            item[0].source == "tmdb",
        ),
        reverse=True,
    )
    return ranked[:limit]
