import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import app
from app.services import tmdb


def _item(movie_id, title=None, **overrides):
    return {
        "id": movie_id, "title": title or f"Movie {movie_id}", "release_date": "2001-05-04",
        "poster_path": f"/{movie_id}.jpg", "vote_count": 500, "genre_ids": [18],
        "adult": False, **overrides,
    }


class SimilarTests(unittest.TestCase):
    def setUp(self):
        tmdb.similar_movies.cache_clear()
        self.addCleanup(tmdb.similar_movies.cache_clear)
        self.client = TestClient(app)
        token = patch.dict(os.environ, {"TMDB_READ_TOKEN": "t"})
        token.start()
        self.addCleanup(token.stop)

    def _get(self, recommendations, similar, **params):
        def fake(path, _params=None):
            if path == "/movie/1":
                return {"id": 1, "original_language": "en"}
            return {"results": recommendations if path.endswith("recommendations") else similar}

        with patch("app.services.tmdb._tmdb_get", side_effect=fake) as get:
            response = self.client.get("/api/similar", params={"source_id": "1", **params})
        return response, get

    def test_recommendations_lead_and_unsuitable_items_are_dropped(self):
        response, _ = self._get(
            [_item(2), _item(1), _item(3, poster_path=None), _item(4, adult=True),
             _item(5, "東京物語"), _item(6, vote_count=12)],
            [_item(2), _item(7), _item(8, "Movie 7")],
        )
        body = response.json()
        self.assertEqual([movie["source_id"] for movie in body], ["2", "7"])
        self.assertEqual(body[0]["source"], "tmdb")
        self.assertTrue(body[0]["poster_url"].endswith("/2.jpg"))
        self.assertIn("pacing", body[0]["dimensions"])

    def test_weak_titles_are_used_only_when_nothing_else_exists(self):
        response, _ = self._get([_item(2, vote_count=3)], [])
        self.assertEqual([movie["source_id"] for movie in response.json()], ["2"])

    def test_limit_is_applied_and_validated(self):
        items = [_item(number) for number in range(2, 40)]
        response, _ = self._get(items, [])
        self.assertEqual(len(response.json()), 20)
        self.assertEqual(len(self._get(items, [], limit=30)[0].json()), 30)
        for limit in (0, 31):
            self.assertEqual(self._get(items, [], limit=limit)[0].status_code, 422)

    def test_success_is_cached_and_failure_is_not(self):
        with patch("app.services.tmdb._tmdb_get", return_value=None):
            self.assertEqual(self.client.get("/api/similar", params={"source_id": "9"}).json(), [])

        def fake(path, _params=None):
            if path == "/movie/9":
                return {"id": 9, "original_language": "en"}
            return {"results": [_item(2)]}

        with patch("app.services.tmdb._tmdb_get", side_effect=fake) as get:
            for _ in range(2):
                body = self.client.get("/api/similar", params={"source_id": "9"}).json()
                self.assertEqual(len(body), 1)
        # Recommendations, similar and the movie itself, once each.
        self.assertEqual(get.call_count, 3)

    def test_missing_source_language_does_not_cache_cross_language_fallback(self):
        source_details = iter(({"id": 1}, {"id": 1, "original_language": "ta"}))

        def fake(path, _params=None):
            if path == "/movie/1":
                return next(source_details)
            if path.endswith("recommendations"):
                return {"results": [_item(2, original_language="en"), _item(3, original_language="ta")]}
            return {"results": []}

        with patch.object(tmdb, "_tmdb_get", side_effect=fake) as get:
            first = tmdb.similar_movies("1", limit=1)
            recovered = tmdb.similar_movies("1", limit=1)
            calls = get.call_count
            cached = tmdb.similar_movies("1", limit=1)

        self.assertEqual([movie.source_id for movie in first], ["2"])
        self.assertEqual([movie.source_id for movie in recovered], ["3"])
        self.assertEqual(cached, recovered)
        self.assertEqual(calls, 6)
        self.assertEqual(get.call_count, calls)

    def test_malformed_related_page_preserves_partial_results_without_caching(self):
        recommendations = iter(({"results": None}, {"results": [_item(3)]}))

        def fake(path, _params=None):
            if path == "/movie/1":
                return {"id": 1, "original_language": "en"}
            if path.endswith("recommendations"):
                return next(recommendations)
            return {"results": [_item(2)]}

        with patch.object(tmdb, "_tmdb_get", side_effect=fake) as get:
            first = tmdb.similar_movies("1", limit=2)
            recovered = tmdb.similar_movies("1", limit=2)
            calls = get.call_count
            cached = tmdb.similar_movies("1", limit=2)

        self.assertEqual([movie.source_id for movie in first], ["2"])
        self.assertEqual([movie.source_id for movie in recovered], ["3", "2"])
        self.assertEqual(cached, recovered)
        self.assertEqual(calls, 6)
        self.assertEqual(get.call_count, calls)

    def test_same_language_results_retry_when_the_second_discovery_page_fails(self):
        second_attempts = []

        def fake(path, params=None):
            if path == "/movie/1":
                return {"id": 1, "original_language": "ta"}
            if path != "/discover/movie":
                return {"results": []}
            if params["page"] == 1:
                return {"results": [_item(2, original_language="ta")]}
            second_attempts.append(1)
            if len(second_attempts) == 1:
                return None
            return {"results": [_item(3, original_language="ta")]}

        with patch.object(tmdb, "_PAGE_CACHE", {}), patch.object(tmdb, "_tmdb_get", side_effect=fake) as get:
            first = self.client.get("/api/similar", params={"source_id": "1"}).json()
            recovered = self.client.get("/api/similar", params={"source_id": "1"}).json()
            calls = get.call_count
            cached = self.client.get("/api/similar", params={"source_id": "1"}).json()

        self.assertEqual([movie["source_id"] for movie in first], ["2"])
        self.assertEqual([movie["source_id"] for movie in recovered], ["2", "3"])
        self.assertEqual(cached, recovered)
        self.assertEqual(len(second_attempts), 2)
        self.assertEqual(get.call_count, calls)

    def test_resolves_by_title_and_returns_nothing_for_unknown_movies(self):
        with patch("app.main.resolve_tmdb_id", return_value=None) as resolve:
            response = self.client.get("/api/similar", params={"title": "Nope", "year": 1999})
        resolve.assert_called_once_with("Nope", 1999)
        self.assertEqual(response.json(), [])

    def test_without_a_token_returns_nothing(self):
        with patch.dict(os.environ, {"TMDB_READ_TOKEN": ""}):
            self.assertEqual(self.client.get("/api/similar", params={"source_id": "1"}).json(), [])


if __name__ == "__main__":
    unittest.main()
