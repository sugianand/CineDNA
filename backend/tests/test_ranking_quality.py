import unittest

from fastapi.testclient import TestClient

from app.main import app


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


if __name__ == "__main__":
    unittest.main()
