"""Vibe searches and "For you" lists of 50 or more films."""
import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import app
from app.models import MovieDNA, SearchIntent
from app.services import ai_search, tmdb


def _item(number, **overrides):
    return {
        "id": number, "title": f"Heist Film {number}", "release_date": "2005-05-04",
        "poster_path": f"/{number}.jpg", "genre_ids": [80, 53], "vote_count": 900,
        "vote_average": 7.0, "overview": "A crew plans a robbery.", "adult": False,
        **overrides,
    }


def _movie(title, year):
    number = 10_000 + sum(map(ord, title))
    return tmdb._from_tmdb(_item(number, title=title, release_date=f"{year}-01-01"))


UNDERSTANDING = {
    "summary": "Clever heists.",
    "genres": ["Crime", "Thriller"], "exclude_genres": ["Horror"], "keywords": ["heist"],
    "traits": [{"name": "pacing", "value": 75}], "mentioned_movies": [],
    "suggestions": [
        {"title": f"Pick {i}", "year": 1990 + i, "fit": 95 - i, "why": f"Reason {i}."}
        for i in range(12)
    ] + [{"title": "Poor Pick", "year": 2001, "fit": 10, "why": "Not really."}],
    "more_titles": [{"title": f"Extra {i}", "year": 2000} for i in range(5)]
    + [{"title": "Pick 0", "year": 1990}],
}


class FakeTmdb:
    """Stands in for TMDB: every filter combination returns its own films."""

    def __init__(self):
        self.pages = []

    def __call__(self, path, params=None):
        if path == "/search/keyword":
            return {"results": [{"id": 10051, "name": params["query"]}]}
        if path != "/discover/movie":
            return {"results": []}
        self.pages.append(params)
        base = 1000 if "with_keywords" in params else 2000 if "," in params.get("with_genres", "") else 3000
        start = base + (params["page"] - 1) * 20
        results = [_item(number) for number in range(start, start + 20)]
        # Things that must never reach the list, and one repeat of a top pick.
        results += [
            _item(start + 500, genre_ids=[27, 80]),
            _item(start + 600, poster_path=None),
            _item(start + 700, title="東京物語"),
            _item(start + 800, adult=True),
            _item(start + 900, title="Pick 1", release_date="1991-01-01"),
        ]
        return {"results": results}


class LongResultTests(unittest.TestCase):
    def setUp(self):
        for cached in (ai_search._CACHE, tmdb._PAGE_CACHE):
            cached.clear()
            self.addCleanup(cached.clear)
        tmdb._keyword_id.cache_clear()
        self.addCleanup(tmdb._keyword_id.cache_clear)
        self.tmdb = FakeTmdb()
        self.client = TestClient(app)
        for patcher in (
            patch.dict(os.environ, {"TMDB_READ_TOKEN": "t", "GEMINI_API_KEY": "k"}),
            patch("app.services.tmdb._tmdb_get", side_effect=self.tmdb),
            patch("app.services.tmdb.lookup_movie", side_effect=_movie),
            patch("app.services.tmdb.discover_tmdb_movies", return_value=[]),
            patch("app.main.discover_tmdb_movies", return_value=[]),
            patch("app.services.tmdb.with_tmdb_artwork", side_effect=list),
            patch("app.main.with_tmdb_artwork", side_effect=list),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def _search(self, limit, query="clever heist movie", understanding=UNDERSTANDING):
        with patch("app.services.ai_search.generate_json", return_value=understanding) as model:
            response = self.client.post(
                "/api/search", json={"query": query, "mode": "vibe", "limit": limit},
            )
        return response, model

    def test_returns_sixty_with_ai_picks_first_and_nothing_unsuitable(self):
        response, model = self._search(60)
        body = response.json()
        results = body["results"]
        titles = [row["movie"]["title"] for row in results]

        self.assertEqual(body["ai_provider"], "gemini+tmdb")
        self.assertEqual(model.call_count, 1)
        self.assertEqual(len(results), 60)
        self.assertEqual(titles[:12], [f"Pick {i}" for i in range(12)])
        self.assertEqual(titles[12:17], [f"Extra {i}" for i in range(5)])
        self.assertEqual(len(set(titles)), 60)
        self.assertNotIn("Poor Pick", titles)
        self.assertNotIn("東京物語", titles)
        self.assertFalse(any("Horror" in row["movie"]["genres"] for row in results))
        self.assertTrue(all(row["movie"]["poster_url"] for row in results))
        scores = [row["score"] for row in results]
        self.assertEqual(scores, sorted(scores, reverse=True))
        # Films TMDB tags with the asked-for keyword outrank genre-only ones.
        self.assertIn("heist", results[17]["movie"]["themes"])
        for params in self.tmdb.pages:
            self.assertEqual(params["vote_count.gte"], 300)
            self.assertEqual(params["vote_average.gte"], 6.4)
            self.assertEqual(params["without_genres"], "27")

    def test_films_the_rerank_turned_down_do_not_return_in_the_fill(self):
        understanding = {**UNDERSTANDING, "suggestions": [], "more_titles": []}
        poor = _movie("Heist Film 1000", 2005).model_copy(update={"source_id": "1000"})
        replies = [understanding, [{"id": 0, "fit": 80, "why": "Good."}, {"id": 1, "fit": 5, "why": "No."}]]
        good = _movie("Good Heist", 2000)
        with patch("app.services.tmdb.discover_tmdb_movies", return_value=[good, poor]), \
             patch("app.services.ai_search.rank_movies", return_value=[]), \
             patch("app.services.ai_search.generate_json", side_effect=replies):
            results = self.client.post("/api/search", json={
                "query": "clever heist movie", "mode": "vibe", "limit": 60,
            }).json()["results"]
        titles = [row["movie"]["title"] for row in results]
        self.assertEqual(titles[0], "Good Heist")
        self.assertNotIn("Heist Film 1000", titles)
        self.assertEqual(len(titles), 60)

    def test_shorter_long_limits_reuse_the_cached_list(self):
        full = self._search(60)[0].json()["results"]
        response, model = self._search(50)
        model.assert_not_called()
        self.assertEqual(response.json()["results"], full[:50])

    def test_a_short_limit_does_not_fetch_the_deeper_pool(self):
        response, _ = self._search(10)
        self.assertEqual(len(response.json()["results"]), 10)
        self.assertEqual(self.tmdb.pages, [])

    def test_limit_above_sixty_is_rejected(self):
        self.assertEqual(self._search(61)[0].status_code, 422)

    def test_a_narrow_request_is_not_padded(self):
        with patch("app.services.tmdb._tmdb_get", return_value={"results": []}):
            response, _ = self._search(60)
        titles = [row["movie"]["title"] for row in response.json()["results"]]
        # The picks plus the few curated films that really are crime stories.
        self.assertGreaterEqual(len(titles), 17)
        self.assertLess(len(titles), 50)

    def test_rule_based_search_also_reaches_sixty(self):
        with patch.dict(os.environ, {"GEMINI_API_KEY": ""}):
            response = self.client.post(
                "/api/search", json={"query": "crime thriller", "mode": "vibe", "limit": 60},
            )
        results = response.json()["results"]
        self.assertEqual(len(results), 60)
        self.assertEqual(len({row["movie"]["title"] for row in results}), 60)
        scores = [row["score"] for row in results]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_for_you_reaches_sixty_without_rated_films(self):
        liked = _movie("Heist Film 3000", 2005).model_copy(update={"source_id": "3000"})
        disliked = _movie("Heist Film 3001", 2005).model_copy(update={"source_id": "3001"})
        response = self.client.post("/api/for-you", json={
            "liked": [liked.model_dump()], "disliked": [disliked.model_dump()], "limit": 60,
        })
        results = response.json()["results"]
        ids = [row["movie"]["source_id"] for row in results]
        self.assertEqual(len(results), 60)
        self.assertEqual(len({row["movie"]["title"] for row in results}), 60)
        self.assertNotIn("3000", ids)
        self.assertNotIn("3001", ids)

    def test_title_search_accepts_sixty_but_stays_short(self):
        matches = [_movie(f"Heat {i}", 1995) for i in range(30)]
        with patch("app.main.search_tmdb_movies", side_effect=lambda _q, n: matches[:n]) as search:
            response = self.client.post(
                "/api/search", json={"query": "Heat", "mode": "title", "limit": 60},
            )
        self.assertEqual(response.status_code, 200)
        search.assert_called_once_with("Heat", 20)
        self.assertEqual(len(response.json()["results"]), 20)

    def test_named_indian_languages_narrow_the_pool(self):
        intent = SearchIntent(target_dimensions={}, preferred_countries=["India"])
        languages = tmdb.requested_languages("feel good Tamil family movie")
        self.assertEqual(languages, ("ta",))
        self.assertEqual(tmdb.requested_languages("south indian, not hindi"), ("ta", "te", "ml", "kn"))
        tmdb.discover_tmdb_pool(intent, languages)
        for params in self.tmdb.pages:
            self.assertEqual(params["with_original_language"], "ta")
            self.assertEqual(params["with_origin_country"], "IN")
            self.assertEqual(params["vote_count.gte"], 40)

    def test_failed_pages_are_reported_and_not_cached(self):
        with patch("app.services.tmdb._tmdb_get", return_value=None):
            movies, complete = tmdb.discover_tmdb_pool(SearchIntent(target_dimensions={}))
        self.assertEqual((movies, complete), ([], False))
        movies, complete = tmdb.discover_tmdb_pool(SearchIntent(target_dimensions={}))
        self.assertTrue(complete)
        self.assertTrue(movies)


if __name__ == "__main__":
    unittest.main()
