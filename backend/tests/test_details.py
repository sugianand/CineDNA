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

    def test_details_reject_non_object_payload(self):
        tmdb.get_movie_details.cache_clear()

        with patch("app.services.tmdb._tmdb_get", return_value=["not", "an", "object"]):
            self.assertIsNone(tmdb.get_movie_details("42"))

    def test_details_keep_valid_metadata_when_the_rating_overflows(self):
        self.addCleanup(tmdb.get_movie_details.cache_clear)
        with patch("app.main.tmdb_is_configured", return_value=True), patch(
            "app.services.tmdb._tmdb_get",
            return_value={"id": 4242, "title": "Movie", "runtime": 93, "vote_average": 10**400},
        ):
            response = self.client.get("/api/details", params={"source_id": "4242"})

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["found"])
        self.assertEqual(response.json()["runtime"], 93)
        self.assertIsNone(response.json()["rating"])

    def test_details_retry_transient_misses_but_cache_success(self):
        tmdb.get_movie_details.cache_clear()
        with patch(
            "app.services.tmdb._tmdb_get",
            side_effect=[None, {"id": 42, "title": "Recovered Movie"}],
        ) as get:
            self.assertIsNone(tmdb.get_movie_details("42"))
            details = tmdb.get_movie_details("42")
            cached = tmdb.get_movie_details("42")

        self.assertIsNotNone(details)
        self.assertEqual(details["title"], "Recovered Movie")
        self.assertIs(cached, details)
        self.assertEqual(get.call_count, 2)

    def test_details_retry_nonempty_payload_without_a_movie_title(self):
        tmdb.get_movie_details.cache_clear()
        self.addCleanup(tmdb.get_movie_details.cache_clear)
        with patch("app.main.tmdb_is_configured", return_value=True), patch(
            "app.services.tmdb._tmdb_get",
            side_effect=[
                {"id": 42, "title": " ", "original_title": None},
                {"id": 42, "title": "Recovered Movie", "runtime": 93},
            ],
        ) as get:
            results = [
                self.client.get("/api/details", params={"source_id": "42"})
                for _ in range(3)
            ]

        self.assertTrue(all(result.status_code == 200 for result in results))
        self.assertEqual(results[0].json(), {"available": True, "found": False})
        self.assertTrue(results[1].json()["found"])
        self.assertEqual(results[1].json()["runtime"], 93)
        self.assertEqual(results[2].json(), results[1].json())
        self.assertEqual(get.call_count, 2)

    def test_details_reject_wrong_identity_and_restricted_content(self):
        invalid_payloads = (
            {"id": 99, "title": "Different Movie", "adult": False},
            {"id": 42, "title": "Restricted Movie", "adult": True},
            {"id": 42, "title": "Ambiguous Movie", "adult": "false"},
        )
        for payload in invalid_payloads:
            with self.subTest(payload=payload), patch(
                "app.services.tmdb._tmdb_get", return_value=payload
            ):
                tmdb.get_movie_details.cache_clear()
                self.assertIsNone(tmdb.get_movie_details("42"))

    def test_invalid_source_id_falls_back_to_title(self):
        with patch("app.main.tmdb_is_configured", return_value=True), patch(
            "app.main.resolve_tmdb_id", return_value="42"
        ) as resolve, patch(
            "app.main.get_movie_details", return_value={"tmdb_id": "42"}
        ) as details:
            response = self.client.get(
                "/api/details", params={"title": "Movie", "source_id": "0"}
            )

        self.assertEqual(response.json()["tmdb_id"], "42")
        resolve.assert_called_once_with("Movie", None)
        details.assert_called_once_with("42")

    def test_details_parses_cast_crew_and_trailer(self):
        payload = {
            "id": 354912, "title": "Coco", "runtime": 105, "vote_average": 8.2, "vote_count": 20000,
            "tagline": "The celebration of a lifetime", "overview": "A family story.",
            "release_date": "2017-10-27", "budget": 175000000, "revenue": 807800000,
            "homepage": "https://www.pixar.com/feature-films/coco", "imdb_id": "tt2380307",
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
        self.assertEqual(details["release_date"], "2017-10-27")
        self.assertEqual(details["budget"], 175000000)
        self.assertEqual(details["revenue"], 807800000)
        self.assertEqual(details["homepage"], "https://www.pixar.com/feature-films/coco")
        self.assertEqual(details["imdb_id"], "tt2380307")

    def test_details_ignore_malformed_fields(self):
        payload = {
            "id": {"unexpected": "object"},
            "title": {"unexpected": "object"},
            "original_title": " Original Movie ",
            "tagline": ["not", "text"],
            "overview": {"unexpected": "object"},
            "release_date": "2024-02-30",
            "runtime": {"unexpected": "object"},
            "vote_average": "not-a-number",
            "vote_count": ["not", "a", "count"],
            "budget": "1000000",
            "revenue": -1,
            "homepage": "javascript:alert(1)",
            "imdb_id": "../invalid",
            "credits": ["not-an-object"],
            "videos": ["not-an-object"],
            "release_dates": ["not-an-object"],
            "genres": {"name": "not-a-list"},
            "spoken_languages": "not-a-list",
        }
        tmdb.get_movie_details.cache_clear()

        with patch("app.services.tmdb._tmdb_get", return_value=payload):
            details = tmdb.get_movie_details("42")

        self.assertEqual(details["cast"], [])
        self.assertEqual(details["directors"], [])
        self.assertIsNone(details["trailer_youtube_key"])
        self.assertIsNone(details["certification"])
        self.assertIsNone(details["rating"])
        self.assertEqual(details["tmdb_id"], "42")
        self.assertEqual(details["title"], "Original Movie")
        self.assertIsNone(details["tagline"])
        self.assertIsNone(details["overview"])
        self.assertIsNone(details["release_date"])
        self.assertIsNone(details["runtime"])
        self.assertEqual(details["vote_count"], 0)
        self.assertIsNone(details["budget"])
        self.assertIsNone(details["revenue"])
        self.assertIsNone(details["homepage"])
        self.assertIsNone(details["imdb_id"])
        self.assertEqual(details["genres"], [])
        self.assertEqual(details["languages"], [])

    def test_invalid_cast_rows_do_not_consume_the_public_cast_limit(self):
        payload = {
            "id": 42,
            "title": "Movie",
            "credits": {
                "cast": [
                    *({"name": None} for _ in range(12)),
                    *(
                        {
                            "name": f"Performer {index}",
                            "character": f"Character {index}",
                        }
                        for index in range(13)
                    ),
                ]
            },
        }
        tmdb.get_movie_details.cache_clear()

        with patch("app.services.tmdb._tmdb_get", return_value=payload):
            details = tmdb.get_movie_details("42")

        self.assertEqual(len(details["cast"]), 12)
        self.assertEqual(details["cast"][0]["name"], "Performer 0")
        self.assertEqual(details["cast"][-1]["name"], "Performer 11")

    def test_details_keep_valid_records_from_mixed_nested_payloads(self):
        payload = {
            "id": 42,
            "title": "Mixed Details",
            "credits": {
                "cast": [None, {"name": ["Invalid"]}, {
                    "name": " Actor ", "character": " Lead ", "profile_path": "/actor.jpg",
                }],
                "crew": [
                    "invalid",
                    {"name": ["Invalid"], "job": "Director"},
                    {"name": " Director ", "job": "Director"},
                ],
            },
            "videos": {"results": [None, {
                "site": "YouTube", "type": "Trailer", "key": "Trailer_42", "official": True,
            }]},
            "release_dates": {"results": [None, {
                "iso_3166_1": "US",
                "release_dates": ["invalid", {"certification": " PG-13 "}],
            }]},
            "genres": [None, {"name": ["Invalid"]}, {"name": " Drama "}],
            "spoken_languages": [None, {"english_name": " English "}],
        }
        tmdb.get_movie_details.cache_clear()

        with patch("app.services.tmdb._tmdb_get", return_value=payload):
            details = tmdb.get_movie_details("42")

        self.assertEqual(details["cast"], [{
            "name": "Actor",
            "character": "Lead",
            "profile_url": "https://image.tmdb.org/t/p/w185/actor.jpg",
        }])
        self.assertEqual(details["directors"], ["Director"])
        self.assertEqual(details["trailer_youtube_key"], "Trailer_42")
        self.assertEqual(details["certification"], "PG-13")
        self.assertEqual(details["genres"], ["Drama"])
        self.assertEqual(details["languages"], ["English"])

    def test_curated_movies_get_posters(self):
        movie = MovieDNA(title="Coco", year=2017, country="USA", genres=["Animation"], themes=[],
                         dimensions={}, summary="x")
        tmdb._cached_lookup.cache_clear()
        with patch("app.services.tmdb.tmdb_is_configured", return_value=True), \
             patch("app.services.tmdb._tmdb_get", return_value={"results": [{"id": 1, "title": "Coco", "poster_path": "/c.jpg"}]}):
            [enriched] = tmdb.with_tmdb_artwork([movie])
        self.assertTrue(enriched.poster_url.endswith("/c.jpg"))

    def test_curated_artwork_retries_misses_but_caches_success(self):
        movie = MovieDNA(title="Coco", year=2017, country="USA", genres=["Animation"], themes=[],
                         dimensions={}, summary="x")
        tmdb._cached_lookup.cache_clear()
        with patch("app.services.tmdb.tmdb_is_configured", return_value=True), patch(
            "app.services.tmdb._tmdb_get",
            side_effect=[None, {"results": [{
                "id": 354912,
                "title": "Coco",
                "release_date": "2017-10-27",
                "poster_path": "/c.jpg",
            }]}],
        ) as get:
            [missing] = tmdb.with_tmdb_artwork([movie])
            [recovered] = tmdb.with_tmdb_artwork([movie])
            [cached] = tmdb.with_tmdb_artwork([movie])

        self.assertIsNone(missing.poster_url)
        self.assertEqual(recovered.poster_url, "https://image.tmdb.org/t/p/w500/c.jpg")
        self.assertEqual(cached.poster_url, recovered.poster_url)
        self.assertEqual(get.call_count, 2)

    def test_curated_movies_reject_unrelated_or_restricted_posters(self):
        movie = MovieDNA(title="Coco", year=2017, country="USA", genres=["Animation"], themes=[],
                         dimensions={}, summary="x")
        tmdb._cached_lookup.cache_clear()
        payload = {"results": [
            {"id": 1, "title": "Cocoa", "poster_path": "/unrelated.jpg"},
            {"id": 2, "title": "Coco", "adult": True, "poster_path": "/restricted.jpg"},
        ]}

        with patch("app.services.tmdb.tmdb_is_configured", return_value=True), \
             patch("app.services.tmdb._tmdb_get", return_value=payload):
            [enriched] = tmdb.with_tmdb_artwork([movie])

        self.assertIsNone(enriched.poster_url)

    def test_curated_artwork_prefers_the_requested_remake_year(self):
        movie = MovieDNA(title="Dune", year=1984, country="USA", genres=["Science Fiction"], themes=[],
                         dimensions={}, summary="x")
        tmdb._cached_lookup.cache_clear()
        payload = {"results": [
            {"id": 438631, "title": "Dune", "release_date": "2021-09-15", "poster_path": "/new.jpg"},
            {"id": 841, "title": "Dune", "release_date": "1984-12-14", "poster_path": "/original.jpg"},
        ]}

        with patch("app.services.tmdb.tmdb_is_configured", return_value=True), \
             patch("app.services.tmdb._tmdb_get", return_value=payload):
            [enriched] = tmdb.with_tmdb_artwork([movie])

        self.assertEqual(
            enriched.poster_url,
            "https://image.tmdb.org/t/p/w500/original.jpg",
        )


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

    def test_trending_ignores_malformed_result_collection(self):
        with patch("app.main.tmdb_is_configured", return_value=True), \
             patch("app.services.tmdb._tmdb_get", return_value={"results": 42}):
            response = TestClient(app).get("/api/trending")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [])
