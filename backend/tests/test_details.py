import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import app
from app.models import MovieDNA
from app.services import tmdb


class DetailsTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_details_unavailable_without_token(self):
        with patch("app.main.tmdb_is_configured", return_value=False):
            self.assertEqual(self.client.get("/api/details", params={"title": "Coco"}).json(), {"available": False})

    def test_details_parses_cast_crew_and_trailer(self):
        payload = {
            "id": 354912, "title": "Coco", "runtime": 105, "vote_average": 8.2, "vote_count": 20000,
            "genres": [{"name": "Animation"}], "poster_path": "/p.jpg", "backdrop_path": "/b.jpg",
            "credits": {
                "cast": [{"name": "Anthony Gonzalez", "character": "Miguel", "profile_path": "/a.jpg"}],
                "crew": [{"name": "Lee Unkrich", "job": "Director", "department": "Directing"},
                         {"name": "Adrian Molina", "job": "Screenplay", "department": "Writing"}],
            },
            "videos": {"results": [{"site": "YouTube", "type": "Trailer", "key": "Ga6RYejo6Hk", "official": True}]},
            "release_dates": {"results": [{"iso_3166_1": "US", "release_dates": [{"certification": "PG"}]}]},
        }
        tmdb.get_movie_details.cache_clear()
        with patch("app.services.tmdb._tmdb_get", return_value=payload):
            details = tmdb.get_movie_details("354912")
        self.assertEqual(details["directors"], ["Lee Unkrich"])
        self.assertEqual(details["cast"][0]["character"], "Miguel")
        self.assertEqual(details["trailer_youtube_key"], "Ga6RYejo6Hk")
        self.assertEqual(details["certification"], "PG")
        self.assertEqual(details["runtime"], 105)

    def test_curated_movies_get_posters(self):
        movie = MovieDNA(title="Coco", year=2017, country="USA", genres=["Animation"], themes=[],
                         dimensions={}, summary="x")
        tmdb._cached_lookup.cache_clear()
        with patch("app.services.tmdb.tmdb_is_configured", return_value=True), \
             patch("app.services.tmdb._tmdb_get", return_value={"results": [{"id": 1, "title": "Coco", "poster_path": "/c.jpg"}]}):
            [enriched] = tmdb.with_tmdb_artwork([movie])
        self.assertTrue(enriched.poster_url.endswith("/c.jpg"))


if __name__ == "__main__":
    unittest.main()


class TrendingTests(unittest.TestCase):
    def test_trending_empty_without_token(self):
        with patch("app.main.tmdb_is_configured", return_value=False):
            self.assertEqual(TestClient(app).get("/api/trending").json(), [])

    def test_trending_maps_tmdb_results(self):
        payload = {"results": [{"id": 1, "title": "Wildwood", "release_date": "2026-10-01",
                                "genre_ids": [16], "overview": "A robot.", "vote_average": 8.3,
                                "poster_path": "/w.jpg"}]}
        with patch("app.main.tmdb_is_configured", return_value=True), \
             patch("app.services.tmdb._tmdb_get", return_value=payload):
            body = TestClient(app).get("/api/trending").json()
        self.assertEqual(body[0]["title"], "Wildwood")
        self.assertTrue(body[0]["poster_url"].endswith("/w.jpg"))
