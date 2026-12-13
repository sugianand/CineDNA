import unittest

from fastapi.testclient import TestClient

from app.main import app
from app.models import MovieDNA, SearchIntent
from app.services.scoring import rank_movies


class RankingQualityTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def _results(self, query):
        body = self.client.post("/api/search", json={"query": query}).json()
        return [r["movie"] for r in body["results"]]

    def test_genre_requests_do_not_pad_with_off_genre_movies(self):
        for movie in self._results("90s action"):
            self.assertIn("Action", movie["genres"])

    def test_horror_request_only_returns_horror(self):
        for movie in self._results("something scary"):
            self.assertIn("Horror", movie["genres"])

    def test_directional_traits_do_not_penalize_overshooting(self):
        titles = [m["title"] for m in self._results("dark sci-fi")]
        self.assertNotIn("Avengers: Endgame", titles[:3])

    def test_combined_genre_requests_do_not_pad_with_partial_matches(self):
        results = self._results("action comedy")

        self.assertTrue(results)
        self.assertTrue(
            all(
                {"Action", "Comedy"}.issubset(movie["genres"])
                for movie in results
            )
        )

    def test_combined_genres_fall_back_when_no_movie_covers_every_genre(self):
        candidates = [
            MovieDNA(
                title="Action Only",
                year=2020,
                country="USA",
                genres=["Action"],
                themes=[],
                dimensions={},
                summary="An action movie.",
            ),
            MovieDNA(
                title="Comedy Only",
                year=2021,
                country="USA",
                genres=["Comedy"],
                themes=[],
                dimensions={},
                summary="A comedy movie.",
            ),
        ]
        intent = SearchIntent(
            target_dimensions={},
            include_themes=["action", "comedy"],
        )

        ranked = rank_movies(candidates, intent)

        self.assertEqual(
            {movie.title for movie, _score in ranked},
            {"Action Only", "Comedy Only"},
        )


if __name__ == "__main__":
    unittest.main()
