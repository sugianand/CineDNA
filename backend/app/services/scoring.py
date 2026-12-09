from __future__ import annotations

import re
import unicodedata
from math import sqrt
from typing import Dict, Iterable, List, Tuple

from app.dimensions import DIMENSION_WEIGHTS
from app.models import MovieDNA, SearchIntent


GENRE_ONLY_PREFERENCES = {
    "family friendly": "family",
}

# Audience-safety requests are constraints, not merely ranking hints. A weak
# thematic match must never place an adult-oriented movie in a kids search.
STRICT_INCLUDE_PREFERENCES = frozenset(GENRE_ONLY_PREFERENCES)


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


def _dimension_similarity(movie: MovieDNA, target: Dict[str, int]) -> float:
    if not target:
        return 0.5

    weighted_error = 0.0
    total_weight = 0.0

    for name, desired in target.items():
        if name not in movie.dimensions:
            continue

        weight = DIMENSION_WEIGHTS.get(name, 1.0)
        actual = movie.dimensions[name]
        weighted_error += weight * ((actual - desired) / 100.0) ** 2
        total_weight += weight

    if total_weight == 0:
        return 0.5

    rmse = sqrt(weighted_error / total_weight)
    return max(0.0, 1.0 - rmse)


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
    dimension_score = _dimension_similarity(movie, intent.target_dimensions)
    theme_score = _theme_similarity(movie, intent)

    score = dimension_score * 0.72 + theme_score * 0.28
    score += _country_bonus(movie, intent)

    return round(max(0.0, min(1.0, score)) * 100, 1)


def matches_year_range(movie: MovieDNA, intent: SearchIntent) -> bool:
    if intent.min_year is None and intent.max_year is None:
        return True
    if movie.year <= 0:
        return False
    if intent.min_year is not None and movie.year < intent.min_year:
        return False
    if intent.max_year is not None and movie.year > intent.max_year:
        return False
    return True


def rank_movies(
    movies: Iterable[MovieDNA],
    intent: SearchIntent,
    limit: int = 6,
) -> List[Tuple[MovieDNA, float]]:
    catalog_movies = list(movies)
    strict_includes = {
        normalized
        for preference in intent.include_themes
        if (normalized := _normalize_term(preference))
        in STRICT_INCLUDE_PREFERENCES
    }
    blocked_titles = {
        normalized
        for title in [*intent.reference_titles, *intent.excluded_titles]
        if (normalized := _normalize_title(title))
    }
    eligible_movies = [
        movie
        for movie in catalog_movies
        if not any(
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

    ranked = [
        (movie, score_movie(movie, intent))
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
