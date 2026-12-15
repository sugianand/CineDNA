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


if __name__ == "__main__":
    unittest.main()
