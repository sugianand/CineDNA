import os
import unittest
from unittest.mock import MagicMock, patch

from app.models import SearchIntent
from app.services import tmdb
from app.services.scoring import score_movie


class KeywordDiscoveryTests(unittest.TestCase):
    def test_keyword_lookup_retries_misses_but_caches_success(self):
        tmdb._keyword_id.cache_clear()
        with patch(
            "app.services.tmdb._tmdb_get",
            side_effect=[
                None,
                {"results": [{"id": 10051, "name": "heist"}]},
            ],
        ) as get:
            self.assertIsNone(tmdb._keyword_id("heist"))
            self.assertEqual(tmdb._keyword_id("heist"), "10051")
            self.assertEqual(tmdb._keyword_id("heist"), "10051")

        self.assertEqual(get.call_count, 2)

    def test_keyword_lookup_skips_malformed_results_and_ids(self):
        for results in ({"unexpected": "mapping"}, "unexpected", None):
            with self.subTest(results=results), \
                 patch("app.services.tmdb._tmdb_get", return_value={"results": results}):
                tmdb._keyword_id.cache_clear()
                self.assertIsNone(tmdb._keyword_id("time travel"))

        payload = {"results": [
            None,
            {"name": "time travel"},
            {"id": "123", "name": "time travel"},
            {"id": True, "name": "time travel"},
            {"id": 123, "name": " time travel "},
        ]}
        tmdb._keyword_id.cache_clear()
        with patch("app.services.tmdb._tmdb_get", return_value=payload):
            self.assertEqual(tmdb._keyword_id("time travel"), "123")

    def test_non_genre_themes_become_tmdb_keywords_and_tag_results(self):
        tmdb._keyword_id.cache_clear()
        response = MagicMock()
        response.json.return_value = {"results": [{
            "id": 161, "title": "Ocean's Eleven", "release_date": "2001-12-07",
            "genre_ids": [80, 53], "overview": "A crew robs three casinos.", "vote_average": 7.4,
        }]}
        intent = SearchIntent(target_dimensions={"humor": 75}, include_themes=["heist"])
        with patch.dict(os.environ, {"TMDB_READ_TOKEN": "t"}), \
             patch("app.services.tmdb._tmdb_get", return_value={"results": [{"id": 10051, "name": "heist"}]}), \
             patch("app.services.tmdb.httpx.get", return_value=response) as get:
            movies = tmdb.discover_tmdb_movies(intent)
        params = get.call_args.kwargs["params"]
        self.assertEqual(params["with_keywords"], "10051")
        self.assertGreaterEqual(params["vote_count.gte"], 100)
        self.assertIn("heist", movies[0].themes)

    def test_or_keyword_discovery_does_not_credit_unconfirmed_themes(self):
        response = MagicMock()
        response.json.return_value = {"results": [{
            "id": 161, "title": "Ocean's Eleven", "release_date": "2001-12-07",
            "genre_ids": [80], "overview": "A crew stages a casino heist.",
        }]}
        intent = SearchIntent(target_dimensions={}, include_themes=["heist", "time travel"])
        with patch.dict(os.environ, {"TMDB_READ_TOKEN": "t"}), \
             patch.object(tmdb, "_keyword_id", side_effect=["10051", "4379"]), \
             patch.object(tmdb.httpx, "get", return_value=response) as get:
            movie, = tmdb.discover_tmdb_movies(intent)

        self.assertEqual(get.call_args.kwargs["params"]["with_keywords"], "10051|4379")
        self.assertIn("heist", movie.themes)
        self.assertNotIn("time travel", movie.themes)
        self.assertEqual(score_movie(movie, intent), 50.0)


if __name__ == "__main__":
    unittest.main()
