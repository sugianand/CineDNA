"""Fill a short list of top picks out to a long one.

The top picks keep their order. After them come any further titles the model
named, then discovery results ranked by the Movie DNA scorer. Nothing is added
just to reach the number: a film has to relate to what was asked.
"""
from __future__ import annotations

from typing import Iterable, List, Sequence

from app.models import MovieDNA, SearchIntent, SearchResult
from app.services.ai import build_match_reason
from app.services.scoring import (
    confidence_penalty,
    matches_hard_constraints,
    matching_preferences,
    score_movie,
)
from app.services.tmdb import GENRE_IDS, _normalize_title

# Requests above this size get the deeper candidate pool.
EXPAND_ABOVE = 20
MAX_RESULTS = 60
# A long list is topped up until it holds at least this many, while TMDB has
# films that pass the filters and quality floors.
MIN_RESULTS = 50
# Scores (0-100) below which a discovery result is not worth showing. A film
# that nothing but its mood traits connects to the request has to do better.
MIN_SCORE = 30
MIN_SCORE_TRAITS_ONLY = 40


def identity_keys(movie: MovieDNA) -> set[tuple]:
    keys: set[tuple] = {
        ("title", _normalize_title(title), movie.year)
        for title in (movie.title, movie.original_title)
        if title
    }
    if movie.source == "tmdb" and movie.source_id:
        keys.add(("tmdb", movie.source_id))
    return keys


def _is_relevant(movie: MovieDNA, intent: SearchIntent, score: float, keyword_hit: bool) -> bool:
    if keyword_hit:
        return True
    if not intent.include_themes or intent.reference_titles:
        return score >= MIN_SCORE_TRAITS_ONLY
    genres = [t for t in intent.include_themes if t.casefold() in GENRE_IDS]
    # A request naming three or more genres needs more than one of them.
    if len(genres) >= 3 and len(matching_preferences(movie, genres)) < 2:
        return False
    return bool(matching_preferences(movie, intent.include_themes)) and score >= MIN_SCORE


def fill_results(
    head: Sequence[SearchResult],
    pool: Iterable[tuple[MovieDNA, bool]],
    intent: SearchIntent,
    limit: int,
    *,
    named: Sequence[MovieDNA] = (),
    rejected: Iterable[MovieDNA] = (),
    allowed_reference_titles: Sequence[str] = (),
    topup: Iterable[Sequence[MovieDNA]] = (),
) -> List[SearchResult]:
    """Return ``head`` followed by more relevant films, up to ``limit``.

    Scores never rise down the list, so "best first" holds for the whole thing.
    ``rejected`` films were judged a poor fit and are not let back in.
    ``topup`` yields ever broader tiers of films, read only while the list is
    still short of ``MIN_RESULTS``.
    """
    results = list(head[:limit])
    seen: set[tuple] = set()
    for movie in [*(row.movie for row in results), *rejected]:
        seen |= identity_keys(movie)
    ceiling = min((row.score for row in results), default=100.0)
    preferred = {country.casefold() for country in intent.preferred_countries}

    def eligible(movie: MovieDNA, *, from_discovery: bool = True) -> bool:
        if not matches_hard_constraints(movie, intent, allowed_reference_titles):
            return False
        country = movie.country.casefold()
        if not preferred or country in preferred:
            return True
        # Multi-country discovery filters upstream but may not identify the
        # matching country in each row. A named AI lookup has no such filter.
        return (
            from_discovery and len(preferred) > 1
            and movie.source == "tmdb" and country == "international"
        )

    def add(movie: MovieDNA, score: float) -> None:
        keys = identity_keys(movie)
        if len(results) < limit and not keys & seen:
            seen.update(keys)
            previous = results[-1].score if results else 100.0
            results.append(SearchResult(
                movie=movie,
                score=round(min(score, previous), 1),
                why=build_match_reason(movie, intent),
            ))

    for movie in named:
        if eligible(movie, from_discovery=False):
            add(movie, max(ceiling - 1, 0))

    ranked = []
    for movie, keyword_hit in pool:
        if not eligible(movie):
            continue
        score = score_movie(movie, intent)
        if _is_relevant(movie, intent, score, keyword_hit):
            adjusted = max(0.0, score - confidence_penalty(movie, intent))
            ranked.append((keyword_hit, adjusted, movie))
    ranked.sort(
        key=lambda row: (row[0], row[1], row[2].year if intent.prefer_recent else 0),
        reverse=True,
    )
    for _, score, movie in ranked:
        add(movie, ceiling * score / 100)

    target = min(limit, MIN_RESULTS)
    tiers = iter(topup)
    while len(results) < target and (tier := next(tiers, None)) is not None:
        scored = []
        for movie in tier:
            if not eligible(movie):
                continue
            score = score_movie(movie, intent)
            # Broader discovery relaxes the upstream query, not the evidence
            # each candidate needs to match the viewer's request.
            if _is_relevant(movie, intent, score, keyword_hit=False):
                scored.append((max(0.0, score - confidence_penalty(movie, intent)), movie))
        scored.sort(key=lambda row: row[0], reverse=True)
        for score, movie in scored:
            if len(results) >= target:
                break
            add(movie, ceiling * score / 100)
    return results
