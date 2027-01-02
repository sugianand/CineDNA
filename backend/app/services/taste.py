"""Personal recommendations from thumbs-up / thumbs-down ratings."""
from __future__ import annotations

from collections import Counter
from typing import Dict, List

from app.dimensions import MOVIE_DNA_DIMENSIONS
from app.models import MovieDNA, SearchIntent


def _centroid(movies: List[MovieDNA]) -> Dict[str, int]:
    totals: Dict[str, float] = {}
    counts: Dict[str, int] = {}
    for movie in movies:
        for name, value in movie.dimensions.items():
            if name in MOVIE_DNA_DIMENSIONS:
                totals[name] = totals.get(name, 0.0) + value
                counts[name] = counts.get(name, 0) + 1
    return {name: round(totals[name] / counts[name]) for name in totals}


def _genre_counts(movies: List[MovieDNA]) -> Counter[str]:
    counts: Counter[str] = Counter()
    for movie in movies:
        # A rated film casts one vote per normalized genre. Keep first-seen
        # order so ties are deterministic.
        genres = dict.fromkeys(genre.strip().casefold() for genre in movie.genres)
        counts.update(genre for genre in genres if genre)
    return counts


def build_taste_intent(liked: List[MovieDNA], disliked: List[MovieDNA]) -> SearchIntent:
    """Turn ratings into a search: the average DNA of liked movies, nudged
    away from disliked ones, favouring the viewer's most-liked genres."""
    target = _centroid(liked)
    avoid = _centroid(disliked)
    for name, value in avoid.items():
        if name in target:
            # Push each trait away from the disliked average by a third of the gap.
            target[name] = max(0, min(100, round(target[name] + (target[name] - value) / 3)))

    liked_genres = _genre_counts(liked)
    disliked_genres = _genre_counts(disliked)
    # Look past genres that aren't a clear preference before taking the top two.
    top_genres = [
        genre
        for genre, count in liked_genres.most_common()
        if count > disliked_genres.get(genre, 0)
    ][:2]
    avoid_genres = [
        genre
        for genre, count in disliked_genres.most_common()
        if count >= 2 and liked_genres.get(genre, 0) == 0
    ][:2]

    rated_titles = [movie.title for movie in [*liked, *disliked]]
    return SearchIntent(
        target_dimensions=target,
        include_themes=top_genres,
        exclude_themes=avoid_genres,
        explanation=(
            f"Built from {len(liked)} movie{'s' if len(liked) != 1 else ''} you liked"
            + (f" and {len(disliked)} you passed on" if disliked else "")
            + "."
        ),
        reference_titles=rated_titles,
    )
