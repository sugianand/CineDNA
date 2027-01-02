import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.data.movies import MOVIES
from app.main import app

BY_TITLE = {movie.title: movie for movie in MOVIES}


class ForYouTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        patcher = patch("app.main.tmdb_is_configured", return_value=False)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _post(self, liked, disliked=()):
        return self.client.post("/api/for-you", json={
            "liked": [BY_TITLE[t].model_dump() for t in liked],
            "disliked": [BY_TITLE[t].model_dump() for t in disliked],
        })

    def test_requires_at_least_one_like(self):
        self.assertEqual(self._post([]).status_code, 422)

    def test_excludes_rated_movies_and_follows_taste(self):
        body = self._post(["Prisoners", "Shutter Island", "Parasite"], ["Barbie"]).json()
        titles = [r["movie"]["title"] for r in body["results"]]
        for rated in ("Prisoners", "Shutter Island", "Parasite", "Barbie"):
            self.assertNotIn(rated, titles)
        self.assertIn("Thriller", body["results"][0]["movie"]["genres"])

    def _intent_with_genres(self, liked, disliked):
        def profiles(rows, prefix):
            return [
                BY_TITLE["Parasite"].model_copy(update={
                    "title": f"{prefix} {i}", "genres": genres,
                }).model_dump()
                for i, genres in enumerate(rows)
            ]

        response = self.client.post("/api/for-you", json={
            "liked": profiles(liked, "Liked"),
            "disliked": profiles(disliked, "Disliked"),
        })
        self.assertEqual(response.status_code, 200)
        return response.json()["intent"]

    def test_genres_shared_by_likes_and_dislikes_do_not_crowd_out_clear_signals(self):
        shared = ["Drama", "Comedy", "Action"]
        intent = self._intent_with_genres(
            [[*shared, "Thriller"], shared],
            [[*shared, "Horror"], [*shared, "Horror"]],
        )
        self.assertEqual(intent["include_themes"], ["thriller"])
        self.assertEqual(intent["exclude_themes"], ["horror"])

    def test_one_film_counts_once_per_genre_regardless_of_case_or_spacing(self):
        intent = self._intent_with_genres(
            [[" Drama ", "DRAMA", "Thriller"]],
            [["drama", "Horror", "horror", "Horror"]],
        )
        self.assertEqual(intent["include_themes"], ["thriller"])
        self.assertEqual(intent["exclude_themes"], [])

    def _titles_and_years(self, liked, discovered, disliked=()):
        with patch("app.main.tmdb_is_configured", return_value=True), \
             patch("app.main.discover_tmdb_movies", return_value=discovered), \
             patch("app.main.with_tmdb_artwork", side_effect=lambda movies: list(movies)):
            response = self.client.post("/api/for-you", json={
                "liked": [movie.model_dump() for movie in liked],
                "disliked": [movie.model_dump() for movie in disliked],
                "limit": 20,
            })
        self.assertEqual(response.status_code, 200)
        return [(r["movie"]["title"], r["movie"]["year"]) for r in response.json()["results"]]

    def _tmdb_copy(self, movie, year, source_id):
        return movie.model_copy(update={"source": "tmdb", "source_id": source_id, "year": year})

    def test_remake_of_a_rated_movie_is_still_recommended(self):
        rated = BY_TITLE["Parasite"]
        remake = self._tmdb_copy(rated, 1982, "1")
        self.assertIn(("Parasite", 1982), self._titles_and_years([rated], [remake]))
        self.assertIn(
            ("Parasite", 1982),
            self._titles_and_years([BY_TITLE["Prisoners"]], [remake], disliked=[rated]),
        )

    def test_other_copies_of_a_rated_movie_stay_hidden(self):
        rated = BY_TITLE["Parasite"]
        copies = [
            self._tmdb_copy(rated, rated.year, "2"),
            self._tmdb_copy(rated, rated.year + 1, "3"),
            self._tmdb_copy(rated, 0, "4"),
        ]
        titles = [title for title, _ in self._titles_and_years([rated], copies)]
        self.assertNotIn("Parasite", titles)
        # The same holds when the rated copy is the TMDB one.
        titles = [title for title, _ in self._titles_and_years([copies[1]], [copies[1]])]
        self.assertNotIn("Parasite", titles)


if __name__ == "__main__":
    unittest.main()
