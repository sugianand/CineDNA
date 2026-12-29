import unittest

from fastapi.testclient import TestClient

from app.main import app
from app.models import MovieDNA, SearchIntent
from app.services.ai import build_match_reason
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

    def test_missing_traits_do_not_win_or_appear_in_match_reasons(self):
        partial = MovieDNA(
            title="Partial Profile", year=2020, country="USA", genres=["Drama"],
            themes=[], dimensions={"darkness": 85}, summary="A test movie.",
        )
        complete = partial.model_copy(update={
            "title": "Complete Profile", "dimensions": {"darkness": 82, "mystery": 70},
        })
        missing = partial.model_copy(update={"title": "Missing Profile", "dimensions": {}})
        intent = SearchIntent(
            target_dimensions={"darkness": 85, "mystery": 75},
            reference_titles=["Reference Movie"],
        )

        ranked = rank_movies([partial, complete, missing], intent)

        self.assertEqual([movie.title for movie, _ in ranked], [
            "Complete Profile", "Partial Profile", "Missing Profile",
        ])
        self.assertEqual(ranked[-1][1], 0.0)
        self.assertIn("darkness", build_match_reason(partial, intent))
        self.assertNotIn("mystery", build_match_reason(partial, intent))
        self.assertNotIn("strong fit", build_match_reason(missing, intent))

    def test_match_reason_only_highlights_traits_the_movie_actually_matches(self):
        movie = MovieDNA(
            title="Bright Romance", year=2020, country="USA", genres=["Romance"],
            themes=[], dimensions={"darkness": 10, "romance": 95}, summary="A test movie.",
        )
        dark = SearchIntent(target_dimensions={"darkness": 85})
        dark_romance = SearchIntent(target_dimensions={"darkness": 85, "romance": 75})
        reference = dark_romance.model_copy(update={"reference_titles": ["Reference"]})

        self.assertEqual(rank_movies([movie], dark)[0][1], 0.0)
        self.assertEqual(
            build_match_reason(movie, dark),
            "No close match for the requested Movie DNA traits",
        )
        self.assertEqual(build_match_reason(movie, dark_romance), "strong fit for romance")
        self.assertNotIn("strong fit", build_match_reason(movie, reference))


if __name__ == "__main__":
    unittest.main()
