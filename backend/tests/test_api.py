import os
import unittest
from datetime import date
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.data.movies import MOVIES
from app.main import app
from app.models import MovieDNA


class CineDNAAPITests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)


    @patch("app.main.tmdb_is_configured", return_value=False)
    def test_movie_profile_resolves_local_title(self, _configured):
        response = self.client.get("/api/movie", params={"title": "Interstellar"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["title"], "Interstellar")

    @patch("app.main.tmdb_is_configured", return_value=False)
    def test_movie_profile_uses_year_to_disambiguate_remakes(self, _configured):
        original = MovieDNA(
            title="Shared Title", year=1978, country="USA",
            genres=["Drama"], themes=["identity"],
            dimensions={"character_depth": 70}, summary="The original release.",
        )
        remake = original.model_copy(update={
            "year": 2024,
            "summary": "A later remake with the same title.",
        })

        with patch("app.main.MOVIES", [original, remake]):
            response = self.client.get(
                "/api/movie",
                params={"title": "Shared Title", "source": "cinedna", "year": 2024},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["year"], 2024)
        self.assertEqual(response.json()["summary"], remake.summary)

    @patch("app.main.tmdb_is_configured", return_value=False)
    def test_movie_profile_does_not_substitute_another_release_year(self, _configured):
        response = self.client.get(
            "/api/movie",
            params={"title": "Interstellar", "source": "cinedna", "year": 2025},
        )

        self.assertEqual(response.status_code, 404)

    @patch("app.main.tmdb_is_configured", return_value=False)
    def test_movie_profile_uses_same_fuzzy_matching_as_search(self, _configured):
        cases = {
            "Amelie": "Amélie",
            "avengers endgame": "Avengers: Endgame",
            "dark knigt": "The Dark Knight",
            "Duen": "Dune",
        }

        for title, expected_title in cases.items():
            with self.subTest(title=title):
                response = self.client.get(
                    "/api/movie",
                    params={"title": title, "source": "cinedna"},
                )

                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["title"], expected_title)

    def test_year_qualified_movie_profile_requires_an_exact_title_or_alias(self):
        wrong = self.client.get(
            "/api/movie", params={"title": "Interstella", "year": 2014},
        )
        self.assertEqual(wrong.status_code, 404)

        exact = self.client.get(
            "/api/movie", params={"title": "Amelie", "year": 2001},
        )
        self.assertEqual(exact.status_code, 200)
        self.assertEqual(exact.json()["title"], "Amélie")

    @patch("app.main.get_tmdb_movie")
    def test_movie_profile_resolves_external_id(self, get_movie):
        get_movie.return_value = MovieDNA(
            title="Baahubali: The Beginning",
            year=2015, country="India", genres=["Action"], themes=["family"],
            dimensions={"action": 95}, summary="An epic movie.",
            source="tmdb", source_id="256040",
        )
        response = self.client.get("/api/movie", params={
            "title": "Baahubali: The Beginning", "source": "tmdb",
            "source_id": "256040",
        })
        self.assertEqual(response.status_code, 200)
        get_movie.assert_called_once_with("256040")
        self.assertEqual(response.json()["source_id"], "256040")

    @patch("app.main.get_tmdb_movie", return_value=None)
    def test_missing_external_id_does_not_fall_back_to_local_title(self, get_movie):
        response = self.client.get("/api/movie", params={
            "title": "Dune", "source": "tmdb", "source_id": "999999",
        })

        self.assertEqual(response.status_code, 404)
        get_movie.assert_called_once_with("999999")

    @patch("app.main.get_tmdb_movie")
    def test_external_profile_without_id_does_not_fall_back_to_local_title(
        self,
        get_movie,
    ):
        response = self.client.get("/api/movie", params={
            "title": "Dune", "source": "tmdb",
        })

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["detail"], "Movie profile not found")
        get_movie.assert_not_called()

    @patch("app.main.search_local_movies")
    def test_movie_profile_rejects_unknown_source(self, search_local_movies):
        response = self.client.get("/api/movie", params={
            "title": "Dune", "source": "bogus",
        })

        self.assertEqual(response.status_code, 422)
        search_local_movies.assert_not_called()

    @patch("app.main.tmdb_is_configured", return_value=False)
    def test_missing_movie_profile_returns_404(self, _configured):
        response = self.client.get("/api/movie", params={"title": "No Such Movie"})
        self.assertEqual(response.status_code, 404)

    @patch("app.main.search_tmdb_movies")
    @patch("app.main.tmdb_is_configured", return_value=True)
    def test_missing_local_profile_does_not_switch_to_tmdb_movie(
        self,
        _configured,
        search_tmdb,
    ):
        search_tmdb.return_value = [
            MovieDNA(
                title="Remote Catalog Movie",
                year=2026,
                country="USA",
                genres=["Drama"],
                themes=["identity"],
                dimensions={"character_depth": 75},
                summary="A TMDB movie must not replace a missing local identity.",
                source="tmdb",
                source_id="987654",
            )
        ]

        response = self.client.get(
            "/api/movie",
            params={"title": "Remote Catalog Movie", "source": "cinedna"},
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["detail"], "Movie profile not found")
        search_tmdb.assert_not_called()

    @patch.dict(os.environ, {"RENDER_GIT_COMMIT": "abc123"})
    def test_health_endpoint(self):
        response = self.client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ok")
        self.assertGreater(response.json()["movies"], 0)
        self.assertIn("tmdb_enabled", response.json())
        self.assertEqual(response.json()["revision"], "abc123")

    def test_search_returns_ranked_movies(self):
        response = self.client.post(
            "/api/search",
            json={"query": "A twisty Indian mystery with dark humor", "limit": 3},
        )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertLessEqual(len(body["results"]), 3)
        self.assertGreater(len(body["results"]), 0)
        scores = [item["score"] for item in body["results"]]
        self.assertEqual(scores, sorted(scores, reverse=True))
        self.assertTrue(all(0 <= score <= 100 for score in scores))

    def test_multi_reference_search_excludes_every_source_movie(self):
        response = self.client.post(
            "/api/search",
            json={
                "query": "Like Interstellar and Arrival",
                "limit": 20,
                "mode": "auto",
            },
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(
            body["intent"]["reference_titles"],
            ["Interstellar", "Arrival"],
        )
        result_titles = {result["movie"]["title"] for result in body["results"]}
        self.assertNotIn("Interstellar", result_titles)
        self.assertNotIn("Arrival", result_titles)

    @patch("app.main.tmdb_is_configured", return_value=False)
    def test_auto_mode_excludes_a_negated_movie_title(self, _configured):
        response = self.client.post(
            "/api/search",
            json={"query": "Not Titanic", "limit": 20, "mode": "auto"},
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["intent"]["reference_titles"], [])
        self.assertEqual(body["intent"]["excluded_titles"], ["Titanic"])
        self.assertNotEqual(body["ai_provider"], "cinedna-title-catalog")
        self.assertNotIn(
            "Titanic",
            {result["movie"]["title"] for result in body["results"]},
        )


    @patch("app.main.discover_tmdb_movies")
    @patch("app.main.tmdb_is_configured", return_value=True)
    def test_vibe_discovery_expands_country_and_decade_coverage(
        self, _configured, discover
    ):
        discover.return_value = [
            MovieDNA(
                title="New Regional Drama",
                year=1997,
                country="India",
                genres=["Drama"],
                themes=["family"],
                dimensions={"emotional_intensity": 85},
                summary="A representative 1990s movie from the external catalog.",
                source="tmdb",
                source_id="987321",
            ),
            MovieDNA(
                title="Wrong Country Movie",
                year=1997,
                country="USA",
                genres=["Drama"],
                themes=["family"],
                dimensions={},
                summary="Must be filtered out.",
                source="tmdb",
                source_id="112233",
            ),
        ]

        response = self.client.post(
            "/api/search",
            json={"query": "Indian movies from the 1990s", "limit": 20},
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["ai_provider"], "tmdb-discover+rule-based-dna")
        self.assertIn(
            "New Regional Drama",
            [result["movie"]["title"] for result in body["results"]],
        )
        self.assertTrue(all(
            result["movie"]["country"] == "India"
            and 1990 <= result["movie"]["year"] <= 1999
            for result in body["results"]
        ))
        discover.assert_called_once()

    @patch("app.main.discover_tmdb_movies")
    @patch("app.main.tmdb_is_configured", return_value=True)
    def test_discovery_deduplicates_curated_titles(self, _configured, discover):
        discover.return_value = [MOVIES[0]]
        response = self.client.post(
            "/api/search",
            json={"query": "emotional science fiction", "mode": "vibe", "limit": 20},
        )

        self.assertEqual(response.status_code, 200)
        titles = [item["movie"]["title"] for item in response.json()["results"]]
        self.assertEqual(titles.count(MOVIES[0].title), 1)

    @patch("app.main.discover_tmdb_movies")
    @patch("app.main.tmdb_is_configured", return_value=True)
    def test_discovery_deduplicates_curated_title_without_release_year(
        self,
        _configured,
        discover,
    ):
        curated = MOVIES[0]
        discover.return_value = [
            curated.model_copy(update={
                "year": 0,
                "source": "tmdb",
                "source_id": "missing-release-date",
            })
        ]

        response = self.client.post(
            "/api/search",
            json={"query": "emotional science fiction", "mode": "vibe", "limit": 20},
        )

        self.assertEqual(response.status_code, 200)
        matches = [
            item["movie"]
            for item in response.json()["results"]
            if item["movie"]["title"] == curated.title
        ]
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["year"], curated.year)
        self.assertEqual(matches[0]["source"], "cinedna")

    @patch("app.main.discover_tmdb_movies")
    @patch("app.main.tmdb_is_configured", return_value=True)
    def test_discovery_keeps_same_title_with_distinct_known_year(
        self,
        _configured,
        discover,
    ):
        curated = MOVIES[0]
        discover.return_value = [
            curated.model_copy(update={
                "year": 1980,
                "source": "tmdb",
                "source_id": "known-remake",
            })
        ]

        response = self.client.post(
            "/api/search",
            json={"query": "emotional science fiction", "mode": "vibe", "limit": 20},
        )

        self.assertEqual(response.status_code, 200)
        years = {
            item["movie"]["year"]
            for item in response.json()["results"]
            if item["movie"]["title"] == curated.title
        }
        self.assertEqual(years, {1980, curated.year})

    @patch("app.main.discover_tmdb_movies")
    @patch("app.main.tmdb_is_configured", return_value=True)
    def test_discovery_keeps_distinct_full_titles_with_shared_base(
        self, _configured, discover
    ):
        movie = next(movie for movie in MOVIES if movie.title == "Dune")
        discover.return_value = [
            movie.model_copy(update={
                "title": "Dune: A Making-of Documentary",
                "source": "tmdb",
                "source_id": "123456",
            })
        ]

        response = self.client.post(
            "/api/search",
            json={"query": "movies from 2021", "mode": "vibe", "limit": 20},
        )

        self.assertEqual(response.status_code, 200)
        titles = {result["movie"]["title"] for result in response.json()["results"]}
        self.assertTrue({"Dune", "Dune: A Making-of Documentary"}.issubset(titles))

    @patch("app.main.discover_tmdb_movies")
    @patch("app.main.tmdb_is_configured", return_value=True)
    def test_discovery_deduplicates_normalized_title_variants(
        self,
        _configured,
        discover,
    ):
        discover.return_value = [
            MovieDNA(
                title="Amelie",
                original_title="Le Fabuleux Destin d'Amelie Poulain",
                year=2001,
                country="France",
                genres=["Comedy", "Romance"],
                themes=["love"],
                dimensions={"romance": 85, "humor": 65},
                summary="The same movie returned without title diacritics.",
                original_language="fr",
                source="tmdb",
                source_id="194",
            )
        ]

        response = self.client.post(
            "/api/search",
            json={
                "query": "a French romantic comedy",
                "mode": "vibe",
                "limit": 20,
            },
        )

        self.assertEqual(response.status_code, 200)
        titles = [item["movie"]["title"] for item in response.json()["results"]]
        self.assertEqual(sum(title in {"Amélie", "Amelie"} for title in titles), 1)

    @patch("app.main.discover_tmdb_movies")
    @patch("app.main.tmdb_is_configured", return_value=True)
    def test_multi_country_discovery_keeps_results_without_origin_metadata(
        self,
        _configured,
        discover,
    ):
        discover.return_value = [
            MovieDNA(
                title="Borderless Discovery",
                year=2024,
                country="International",
                genres=["Drama"],
                themes=["family"],
                dimensions={"emotional_intensity": 70},
                summary=(
                    "TMDB matched a requested origin country but omitted "
                    "origin metadata from its list response."
                ),
                source="tmdb",
                source_id="987654",
            )
        ]

        response = self.client.post(
            "/api/search",
            json={
                "query": "American or Canadian movies",
                "mode": "vibe",
                "limit": 20,
            },
        )

        self.assertEqual(response.status_code, 200)
        titles = [item["movie"]["title"] for item in response.json()["results"]]
        self.assertIn("Borderless Discovery", titles)

    def test_empty_search_rejected(self):
        response = self.client.post("/api/search", json={"query": ""})
        self.assertEqual(response.status_code, 422)

    def test_whitespace_only_search_rejected(self):
        response = self.client.post("/api/search", json={"query": " \n\t "})
        self.assertEqual(response.status_code, 422)

    @patch("app.main.tmdb_is_configured", return_value=False)
    def test_search_limit_rejects_coerced_numbers(self, _configured):
        for limit in (True, "6", 6.0):
            with self.subTest(limit=limit):
                response = self.client.post(
                    "/api/search",
                    json={"query": "Interstellar", "limit": limit},
                )

                self.assertEqual(response.status_code, 422)

    def test_short_vibe_search_rejected(self):
        response = self.client.post(
            "/api/search",
            json={"query": "x", "mode": "vibe"},
        )
        self.assertEqual(response.status_code, 422)

    def test_reference_movie_rejects_out_of_range_dna_dimensions(self):
        reference_movie = {
            "title": "Corrupt Movie",
            "year": 2026,
            "country": "USA",
            "genres": ["Drama"],
            "themes": ["family"],
            "dimensions": {"action": 50},
            "summary": "A malformed persisted reference movie.",
        }

        for score in (-1, 101):
            with self.subTest(score=score):
                reference_movie["dimensions"]["action"] = score
                response = self.client.post(
                    "/api/search",
                    json={
                        "query": "Like Corrupt Movie, but different",
                        "mode": "vibe",
                        "reference_movie": reference_movie,
                    },
                )
                self.assertEqual(response.status_code, 422)

    def test_reference_movie_rejects_empty_dna_dimensions(self):
        response = self.client.post(
            "/api/search",
            json={
                "query": "Like Empty Profile, but different",
                "mode": "vibe",
                "reference_movie": {
                    "title": "Empty Profile",
                    "year": 2026,
                    "country": "USA",
                    "genres": ["Drama"],
                    "themes": ["family"],
                    "dimensions": {},
                    "summary": "A profile with no usable Movie DNA.",
                },
            },
        )

        self.assertEqual(response.status_code, 422)

    def test_reference_movie_rejects_incomplete_profile_fields(self):
        reference_movie = {
            "title": "Corrupt Movie",
            "year": 2026,
            "country": "USA",
            "genres": ["Drama"],
            "themes": ["family"],
            "dimensions": {"action": 50},
            "summary": "A malformed persisted reference movie.",
        }
        invalid_fields = (
            {"title": "  "},
            {"country": "\t"},
            {"genres": ["Drama", "\n"]},
            {"themes": ["family", " "]},
        )

        for invalid_field in invalid_fields:
            with self.subTest(invalid_field=invalid_field):
                response = self.client.post(
                    "/api/search",
                    json={
                        "query": "Like Corrupt Movie, but different",
                        "mode": "vibe",
                        "reference_movie": {
                            **reference_movie,
                            **invalid_field,
                        },
                    },
                )

                self.assertEqual(response.status_code, 422)

    @patch("app.main.tmdb_is_configured", return_value=False)
    def test_reference_movie_accepts_sparse_tmdb_metadata(self, _configured):
        response = self.client.post(
            "/api/search",
            json={
                "query": "Like Sparse TMDB Movie, but show me a different movie with similar DNA",
                "mode": "vibe",
                "reference_movie": {
                    "title": "Sparse TMDB Movie",
                    "year": 2024,
                    "country": "International",
                    "genres": [],
                    "themes": [],
                    "dimensions": {"mystery": 70, "pacing": 55},
                    "summary": "",
                    "source": "tmdb",
                    "source_id": "12345",
                },
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["intent"]["reference_titles"],
            ["Sparse TMDB Movie"],
        )

    def test_reference_movie_rejects_unsupported_dna_dimensions(self):
        for dimensions in (
            {"atmosphere": 95},
            {"darkness": 80, "atmosphere": 95},
        ):
            with self.subTest(dimensions=dimensions):
                response = self.client.post(
                    "/api/search",
                    json={
                        "query": "Like Corrupt Movie, but different",
                        "mode": "vibe",
                        "reference_movie": {
                            "title": "Corrupt Movie",
                            "year": 2026,
                            "country": "USA",
                            "genres": ["Drama"],
                            "themes": ["family"],
                            "dimensions": dimensions,
                            "summary": "A profile with unsupported Movie DNA.",
                        },
                    },
                )

                self.assertEqual(response.status_code, 422)

    def test_reference_movie_rejects_coerced_dna_dimensions(self):
        reference_movie = {
            "title": "Corrupt Movie",
            "year": 2026,
            "country": "USA",
            "genres": ["Drama"],
            "themes": ["family"],
            "dimensions": {"action": 50},
            "summary": "A malformed persisted reference movie.",
        }

        for score in (True, "50", 50.0):
            with self.subTest(score=score):
                reference_movie["dimensions"]["action"] = score
                response = self.client.post(
                    "/api/search",
                    json={
                        "query": "Like Corrupt Movie, but different",
                        "mode": "vibe",
                        "reference_movie": reference_movie,
                    },
                )

                self.assertEqual(response.status_code, 422)

    def test_reference_movie_rejects_invalid_years(self):
        reference_movie = {
            "title": "Corrupt Movie",
            "year": 2026,
            "country": "USA",
            "genres": ["Drama"],
            "themes": ["family"],
            "dimensions": {"action": 50},
            "summary": "A malformed persisted reference movie.",
        }

        for year in (True, "2026", 2026.0, -1):
            with self.subTest(year=year):
                reference_movie["year"] = year
                response = self.client.post(
                    "/api/search",
                    json={
                        "query": "Like Corrupt Movie, but different",
                        "mode": "vibe",
                        "reference_movie": reference_movie,
                    },
                )

                self.assertEqual(response.status_code, 422)

    @patch("app.main.search_tmdb_movies")
    @patch("app.main.tmdb_is_configured", return_value=True)
    def test_short_title_search_is_normalized(self, _configured, search_tmdb):
        search_tmdb.return_value = [
            MovieDNA(
                title="Up",
                year=2009,
                country="USA",
                genres=["Animation", "Adventure"],
                themes=["grief", "friendship"],
                dimensions={"emotional_intensity": 88},
                summary="A fictional TMDB-backed test movie.",
                source="tmdb",
                source_id="14160",
            )
        ]

        response = self.client.post(
            "/api/search",
            json={"query": "  Up \n", "mode": "title"},
        )

        self.assertEqual(response.status_code, 200)
        search_tmdb.assert_called_once_with("Up", 6)
        self.assertEqual(response.json()["query"], "Up")
        self.assertEqual(response.json()["results"][0]["movie"]["title"], "Up")

    @patch("app.main.search_tmdb_movies")
    @patch("app.main.tmdb_is_configured", return_value=True)
    def test_title_search_uses_tmdb_catalog(self, _configured, search_tmdb):
        search_tmdb.return_value = [
            MovieDNA(
                title="Baahubali: The Beginning",
                original_title="బాహుబలి:ద బిగినింగ్",
                year=2015,
                country="India",
                genres=["Action", "Drama"],
                themes=["power", "family"],
                dimensions={"action": 90, "visual_spectacle": 95},
                summary="A fictional TMDB-backed test movie.",
                source="tmdb",
                source_id="256040",
                poster_url="https://image.tmdb.org/t/p/w500/example.jpg",
            )
        ]

        response = self.client.post(
            "/api/search",
            json={"query": "Baahubali", "limit": 5},
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["ai_provider"], "tmdb-catalog+heuristic-dna")
        self.assertEqual(body["results"][0]["movie"]["title"], "Baahubali: The Beginning")
        self.assertEqual(body["results"][0]["movie"]["source"], "tmdb")

    @patch("app.main.search_tmdb_movies")
    @patch("app.main.tmdb_is_configured", return_value=True)
    def test_title_search_keeps_exact_curated_match_ahead_of_loose_tmdb_hit(
        self,
        _configured,
        search_tmdb,
    ):
        search_tmdb.return_value = [
            MovieDNA(
                title="Interstellar Beyond Time",
                year=2026,
                country="USA",
                genres=["Documentary"],
                themes=["space"],
                dimensions={"narrative_complexity": 65},
                summary="A loose external title match.",
                source="tmdb",
                source_id="123456",
            )
        ]

        response = self.client.post(
            "/api/search",
            json={"query": "Interstellar", "limit": 1, "mode": "title"},
        )

        self.assertEqual(response.status_code, 200)
        search_tmdb.assert_called_once_with("Interstellar", 1)
        body = response.json()
        self.assertEqual(len(body["results"]), 1)
        self.assertEqual(body["results"][0]["movie"]["title"], "Interstellar")
        self.assertEqual(body["results"][0]["movie"]["source"], "cinedna")

    @patch("app.main.search_tmdb_movies")
    @patch("app.main.tmdb_is_configured", return_value=True)
    def test_exact_curated_title_beats_external_sequel_with_same_base_title(
        self, _configured, search_tmdb
    ):
        movie = next(movie for movie in MOVIES if movie.title == "Dune")
        search_tmdb.return_value = [
            movie.model_copy(update={
                "title": "Dune: Part Two",
                "year": 2024,
                "source": "tmdb",
                "source_id": "693134",
            })
        ]

        response = self.client.post(
            "/api/search", json={"query": "Dune", "limit": 1, "mode": "title"}
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["results"][0]["movie"]["title"], "Dune")

    def test_vibe_query_does_not_require_tmdb(self):
        with patch("app.main.tmdb_is_configured", return_value=True), patch(
            "app.main.search_tmdb_movies"
        ) as search_tmdb:
            response = self.client.post(
                "/api/search",
                json={"query": "dark Indian mystery with huge plot twists", "limit": 3},
            )

        self.assertEqual(response.status_code, 200)
        search_tmdb.assert_not_called()

    def test_auto_mode_routes_scary_description_to_horror(self):
        with patch("app.main.tmdb_is_configured", return_value=True), patch(
            "app.main.search_tmdb_movies"
        ) as search_tmdb:
            response = self.client.post(
                "/api/search",
                json={"query": "scary movie", "limit": 1},
            )

        self.assertEqual(response.status_code, 200)
        search_tmdb.assert_not_called()
        body = response.json()
        self.assertIn("horror", body["intent"]["include_themes"])
        self.assertIn("Horror", body["results"][0]["movie"]["genres"])

    @patch("app.main.tmdb_is_configured", return_value=False)
    def test_auto_mode_honors_non_prefixed_exclusions(self, _configured):
        response = self.client.post(
            "/api/search",
            json={"query": "a non-Indian, non-horror movie", "limit": 20},
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["intent"]["excluded_countries"], ["India"])
        self.assertIn("horror", body["intent"]["exclude_themes"])
        self.assertNotIn("horror", body["intent"]["include_themes"])
        self.assertTrue(body["results"])
        self.assertTrue(
            all(
                result["movie"]["country"] != "India"
                and "Horror" not in result["movie"]["genres"]
                for result in body["results"]
            )
        )

    @patch("app.main.tmdb_is_configured", return_value=False)
    def test_auto_mode_honors_actionable_exclusion_phrases(self, _configured):
        for query in ("don't show me horror", "skip horror", "leave out horror"):
            with self.subTest(query=query):
                response = self.client.post(
                    "/api/search",
                    json={"query": query, "limit": 20},
                )

                self.assertEqual(response.status_code, 200)
                body = response.json()
                self.assertEqual(body["intent"]["exclude_themes"], ["horror"])
                self.assertNotIn("horror", body["intent"]["include_themes"])
                self.assertTrue(body["results"])
                self.assertTrue(
                    all(
                        "Horror" not in result["movie"]["genres"]
                        for result in body["results"]
                    )
                )

    @patch("app.main.tmdb_is_configured", return_value=False)
    def test_auto_mode_honors_outside_country_exclusions(self, _configured):
        response = self.client.post(
            "/api/search",
            json={"query": "movies outside India and Japan", "limit": 20},
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["intent"]["preferred_countries"], [])
        self.assertEqual(body["intent"]["excluded_countries"], ["India", "Japan"])
        self.assertTrue(body["results"])
        self.assertTrue(
            all(
                result["movie"]["country"] not in {"India", "Japan"}
                for result in body["results"]
            )
        )

    @patch("app.main.discover_tmdb_movies")
    @patch("app.main.tmdb_is_configured", return_value=True)
    def test_country_exclusions_reject_unknown_external_origins(
        self,
        _configured,
        discover,
    ):
        discover.return_value = [
            MovieDNA(
                title="Unknown Origin",
                year=2024,
                country="International",
                genres=["Drama"],
                themes=["family"],
                dimensions={"emotional_intensity": 75},
                summary="TMDB omitted origin metadata for this result.",
                source="tmdb",
                source_id="987654",
            )
        ]

        response = self.client.post(
            "/api/search",
            json={
                "query": "emotional movies not from India",
                "mode": "vibe",
                "limit": 6,
            },
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["intent"]["excluded_countries"], ["India"])
        self.assertNotIn(
            "Unknown Origin",
            [item["movie"]["title"] for item in body["results"]],
        )

    def test_vibe_mode_honors_coordinated_exclusions(self):
        response = self.client.post(
            "/api/search",
            json={
                "query": "no action, comedy, or romance movies",
                "limit": 20,
                "mode": "vibe",
            },
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(
            body["intent"]["exclude_themes"],
            ["action", "comedy", "romance"],
        )
        self.assertTrue(body["results"])
        self.assertTrue(
            all(
                not {"Action", "Comedy", "Romance"}.intersection(
                    result["movie"]["genres"]
                )
                for result in body["results"]
            )
        )

    def test_vibe_mode_honors_neither_nor_exclusions(self):
        response = self.client.post(
            "/api/search",
            json={
                "query": "neither action nor comedy",
                "limit": 20,
                "mode": "vibe",
            },
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["intent"]["include_themes"], [])
        self.assertEqual(
            body["intent"]["exclude_themes"],
            ["action", "comedy"],
        )
        self.assertTrue(body["results"])
        self.assertTrue(
            all(
                not {"Action", "Comedy"}.intersection(result["movie"]["genres"])
                for result in body["results"]
            )
        )

    def test_vibe_mode_honors_other_than_exclusion(self):
        response = self.client.post(
            "/api/search",
            json={
                "query": "movies other than romance",
                "limit": 20,
                "mode": "vibe",
            },
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["intent"]["include_themes"], [])
        self.assertEqual(body["intent"]["exclude_themes"], ["romance"])
        self.assertTrue(body["results"])
        self.assertTrue(
            all(
                "Romance" not in result["movie"]["genres"]
                for result in body["results"]
            )
        )

    @patch("app.main.tmdb_is_configured", return_value=False)
    def test_auto_mode_preserves_dark_request_while_excluding_scary_movies(
        self,
        _configured,
    ):
        for query in ("dark but not scary", "not scary but dark"):
            with self.subTest(query=query):
                response = self.client.post(
                    "/api/search",
                    json={"query": query, "limit": 6},
                )

                self.assertEqual(response.status_code, 200)
                body = response.json()
                self.assertEqual(body["intent"]["target_dimensions"]["darkness"], 75)
                self.assertEqual(body["intent"]["exclude_themes"], ["horror"])
                self.assertTrue(body["results"])
                self.assertTrue(
                    all(
                        "Horror" not in result["movie"]["genres"]
                        for result in body["results"]
                    )
                )
                self.assertGreaterEqual(
                    body["results"][0]["movie"]["dimensions"]["darkness"],
                    65,
                )

    @patch("app.main.tmdb_is_configured", return_value=False)
    def test_explicit_genre_exclusion_overrides_positive_alias(
        self,
        _configured,
    ):
        cases = (
            ("scary movies but not horror", "horror", "darkness", 75),
            ("not horror but scary movies", "horror", "darkness", 75),
            ("suspenseful but not thriller", "thriller", "mystery", 75),
            ("animated but not animation", "animation", None, None),
        )

        for query, excluded_theme, dimension, expected_target in cases:
            with self.subTest(query=query):
                response = self.client.post(
                    "/api/search",
                    json={"query": query, "limit": 20, "mode": "vibe"},
                )

                self.assertEqual(response.status_code, 200)
                body = response.json()
                self.assertNotIn(
                    excluded_theme,
                    body["intent"]["include_themes"],
                )
                self.assertIn(
                    excluded_theme,
                    body["intent"]["exclude_themes"],
                )
                if dimension:
                    self.assertEqual(
                        body["intent"]["target_dimensions"][dimension],
                        expected_target,
                    )
                self.assertTrue(body["results"])
                self.assertTrue(
                    all(
                        excluded_theme
                        not in {
                            *(genre.lower() for genre in result["movie"]["genres"]),
                            *(theme.lower() for theme in result["movie"]["themes"]),
                        }
                        for result in body["results"]
                    )
                )

    def test_auto_mode_keeps_not_too_much_as_a_soft_preference(self):
        response = self.client.post(
            "/api/search",
            json={"query": "a tense thriller with not too much action", "limit": 6},
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["intent"]["target_dimensions"]["action"], 40)
        self.assertNotIn("action", body["intent"]["exclude_themes"])
        self.assertTrue(body["results"])

    def test_auto_mode_keeps_without_quantity_as_a_soft_preference(self):
        cases = (
            ("a thriller without much action", 30),
            ("a thriller without a lot of action", 30),
            ("a thriller without too much action", 40),
        )

        for query, expected_target in cases:
            with self.subTest(query=query):
                response = self.client.post(
                    "/api/search",
                    json={"query": query, "limit": 6},
                )

                self.assertEqual(response.status_code, 200)
                body = response.json()
                self.assertEqual(
                    body["intent"]["target_dimensions"]["action"],
                    expected_target,
                )
                self.assertNotIn("action", body["intent"]["include_themes"])
                self.assertNotIn("action", body["intent"]["exclude_themes"])
                self.assertTrue(body["results"])

    def test_auto_mode_keeps_not_very_as_a_soft_preference(self):
        response = self.client.post(
            "/api/search",
            json={"query": "a thriller that is not very scary", "limit": 6},
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["intent"]["target_dimensions"]["darkness"], 40)
        self.assertNotIn("horror", body["intent"]["include_themes"])
        self.assertNotIn("horror", body["intent"]["exclude_themes"])
        self.assertTrue(body["results"])

    def test_auto_mode_keeps_mild_quantity_modifier_as_a_soft_preference(self):
        cases = (
            ("a little bit scary", "darkness", "horror"),
            ("a bit of action", "action", "action"),
            ("a hint of humor", "humor", "comedy"),
            ("a touch of mystery", "mystery", "mystery"),
        )

        for query, dimension, theme in cases:
            with self.subTest(query=query):
                response = self.client.post(
                    "/api/search",
                    json={"query": query, "limit": 6},
                )

                self.assertEqual(response.status_code, 200)
                body = response.json()
                self.assertEqual(body["intent"]["target_dimensions"][dimension], 60)
                self.assertNotIn(theme, body["intent"]["include_themes"])
                self.assertNotIn(theme, body["intent"]["exclude_themes"])
                self.assertTrue(body["results"])

    def test_auto_mode_keeps_scarcity_phrase_as_a_low_preference(self):
        for query in ("hardly any action", "not much action", "not a lot of action"):
            with self.subTest(query=query):
                response = self.client.post(
                    "/api/search",
                    json={"query": query, "limit": 6},
                )

                self.assertEqual(response.status_code, 200)
                body = response.json()
                self.assertEqual(body["intent"]["target_dimensions"]["action"], 30)
                self.assertNotIn("action", body["intent"]["include_themes"])
                self.assertNotIn("action", body["intent"]["exclude_themes"])
                self.assertTrue(body["results"])

    def test_auto_mode_routes_feel_good_description_to_vibe_search(self):
        for query in (
            "feel-good movie",
            "something lighter",
            "a cozy movie",
            "a wholesome movie",
            "a heartwarming story",
        ):
            with self.subTest(query=query), patch(
                "app.main.tmdb_is_configured", return_value=True
            ), patch("app.main.search_tmdb_movies") as search_tmdb:
                response = self.client.post(
                    "/api/search",
                    json={"query": query, "limit": 1},
                )

                self.assertEqual(response.status_code, 200)
                search_tmdb.assert_not_called()
                body = response.json()
                self.assertEqual(
                    body["intent"]["target_dimensions"]["darkness"],
                    20,
                )
                self.assertLessEqual(
                    body["results"][0]["movie"]["dimensions"]["darkness"],
                    35,
                )

    def test_auto_mode_routes_laughter_language_to_comedy_results(self):
        for query in (
            "a movie that will make me laugh",
            "something laugh-out-loud",
        ):
            with self.subTest(query=query), patch(
                "app.main.tmdb_is_configured", return_value=True
            ), patch("app.main.search_tmdb_movies") as search_tmdb:
                response = self.client.post(
                    "/api/search",
                    json={"query": query, "limit": 3},
                )

                self.assertEqual(response.status_code, 200)
                search_tmdb.assert_not_called()
                body = response.json()
                self.assertEqual(body["intent"]["include_themes"], ["comedy"])
                self.assertEqual(
                    body["intent"]["target_dimensions"]["humor"],
                    75,
                )
                self.assertIn("Comedy", body["results"][0]["movie"]["genres"])

    @patch("app.main.tmdb_is_configured", return_value=False)
    def test_auto_mode_routes_relaxing_description_to_vibe_search(self, _configured):
        response = self.client.post(
            "/api/search",
            json={"query": "A relaxing movie"},
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["ai_provider"], "rule-based-v0.1")
        self.assertEqual(body["intent"]["target_dimensions"]["darkness"], 20)
        self.assertEqual(body["intent"]["target_dimensions"]["pacing"], 35)
        self.assertTrue(body["results"])

    @patch("app.main.tmdb_is_configured", return_value=False)
    def test_auto_mode_routes_coming_of_age_description_to_vibe_search(
        self, _configured
    ):
        response = self.client.post(
            "/api/search",
            json={"query": "A bittersweet coming-of-age story"},
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["ai_provider"], "rule-based-v0.1")
        self.assertEqual(body["intent"]["target_dimensions"]["character_depth"], 75)
        self.assertIn("identity", body["intent"]["include_themes"])
        self.assertTrue(body["results"])

    @patch("app.main.tmdb_is_configured", return_value=False)
    def test_auto_mode_routes_growing_up_to_coming_of_age_recommendations(
        self, _configured,
    ):
        canonical = self.client.post(
            "/api/search", json={"query": "movies about coming of age"},
        )
        self.assertEqual(canonical.status_code, 200)
        for query in ("movies about growing up", "films about coming into adulthood"):
            with self.subTest(query=query):
                response = self.client.post("/api/search", json={"query": query})
                self.assertEqual(response.status_code, 200)
                body = response.json()
                self.assertEqual(body["ai_provider"], "rule-based-v0.1")
                self.assertEqual(body["intent"]["target_dimensions"]["character_depth"], 75)
                self.assertIn("identity", body["intent"]["include_themes"])
                self.assertTrue(body["results"])
                self.assertEqual(body["results"], canonical.json()["results"])

    @patch("app.main.tmdb_is_configured", return_value=False)
    def test_auto_mode_routes_character_study_to_vibe_search(self, _configured):
        response = self.client.post(
            "/api/search",
            json={"query": "A quiet character study"},
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["ai_provider"], "rule-based-v0.1")
        self.assertEqual(body["intent"]["target_dimensions"]["character_depth"], 75)
        self.assertTrue(body["results"])

    def test_auto_mode_routes_less_lighthearted_to_darker_results(self):
        with patch("app.main.tmdb_is_configured", return_value=True), patch(
            "app.main.search_tmdb_movies"
        ) as search_tmdb:
            response = self.client.post(
                "/api/search",
                json={"query": "less lighthearted", "limit": 1},
            )

        self.assertEqual(response.status_code, 200)
        search_tmdb.assert_not_called()
        body = response.json()
        self.assertEqual(body["intent"]["target_dimensions"]["darkness"], 80)
        self.assertGreaterEqual(
            body["results"][0]["movie"]["dimensions"]["darkness"],
            70,
        )

    def test_auto_mode_routes_rom_com_description_to_vibe_search(self):
        for query in ("rom-com", "romcom", "some romcoms"):
            with self.subTest(query=query), patch(
                "app.main.tmdb_is_configured", return_value=True
            ), patch("app.main.search_tmdb_movies") as search_tmdb:
                response = self.client.post(
                    "/api/search",
                    json={"query": query, "limit": 3},
                )

                self.assertEqual(response.status_code, 200)
                search_tmdb.assert_not_called()
                body = response.json()
                self.assertEqual(
                    body["intent"]["include_themes"],
                    ["comedy", "romance"],
                )
                self.assertEqual(
                    body["intent"]["target_dimensions"]["romance"],
                    75,
                )
                self.assertEqual(
                    body["intent"]["target_dimensions"]["humor"],
                    75,
                )

    def test_auto_mode_routes_date_night_language_to_romance_results(self):
        with patch("app.main.tmdb_is_configured", return_value=True), patch(
            "app.main.search_tmdb_movies"
        ) as search_tmdb:
            response = self.client.post(
                "/api/search",
                json={"query": "a movie for date night", "limit": 3},
            )

        self.assertEqual(response.status_code, 200)
        search_tmdb.assert_not_called()
        body = response.json()
        self.assertEqual(body["intent"]["include_themes"], ["romance"])
        self.assertEqual(
            body["intent"]["target_dimensions"]["romance"],
            75,
        )
        self.assertIn("Romance", body["results"][0]["movie"]["genres"])

    def test_title_cased_date_night_remains_a_title_search(self):
        with patch("app.main.tmdb_is_configured", return_value=True), patch(
            "app.main.search_tmdb_movies", return_value=[]
        ) as search_tmdb:
            response = self.client.post(
                "/api/search",
                json={"query": "Date Night", "limit": 3},
            )

        self.assertEqual(response.status_code, 200)
        search_tmdb.assert_called_once_with("Date Night", 3)
        self.assertEqual(response.json()["ai_provider"], "cinedna-title-catalog")

    def test_auto_mode_routes_catalog_theme_language_to_vibe_search(self):
        with patch("app.main.tmdb_is_configured", return_value=True), patch(
            "app.main.search_tmdb_movies"
        ) as search_tmdb, patch(
            "app.main.discover_tmdb_movies", return_value=[]
        ):
            response = self.client.post(
                "/api/search",
                json={"query": "a revenge movie", "limit": 3},
            )

        self.assertEqual(response.status_code, 200)
        search_tmdb.assert_not_called()
        body = response.json()
        self.assertEqual(body["intent"]["include_themes"], ["revenge"])
        self.assertTrue(body["results"])
        self.assertIn("revenge", body["results"][0]["movie"]["themes"])

    def test_auto_mode_routes_plural_catalog_theme_to_vibe_search(self):
        with patch("app.main.tmdb_is_configured", return_value=True), patch(
            "app.main.search_tmdb_movies"
        ) as search_tmdb, patch(
            "app.main.discover_tmdb_movies", return_value=[]
        ):
            response = self.client.post(
                "/api/search",
                json={"query": "movies about friendships", "limit": 3},
            )

        self.assertEqual(response.status_code, 200)
        search_tmdb.assert_not_called()
        body = response.json()
        self.assertEqual(body["intent"]["include_themes"], ["friendship"])
        self.assertTrue(body["results"])
        self.assertIn("friendship", body["results"][0]["movie"]["themes"])

    @patch("app.main.discover_tmdb_movies", return_value=[])
    @patch("app.main.search_tmdb_movies")
    @patch("app.main.tmdb_is_configured", return_value=True)
    def test_auto_mode_routes_tmdb_only_genres_to_discovery(
        self,
        _configured,
        search_tmdb,
        discover,
    ):
        response = self.client.post(
            "/api/search",
            json={"query": "a nature documentary", "limit": 6},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["intent"]["include_themes"],
            ["documentary", "nature"],
        )
        search_tmdb.assert_not_called()
        discover.assert_called_once()

    def test_auto_mode_excludes_complete_romantic_comedy_phrase(self):
        with patch("app.main.tmdb_is_configured", return_value=True), patch(
            "app.main.search_tmdb_movies"
        ) as search_tmdb:
            response = self.client.post(
                "/api/search",
                json={"query": "not a romantic comedy", "limit": 6},
            )

        self.assertEqual(response.status_code, 200)
        search_tmdb.assert_not_called()
        body = response.json()
        self.assertEqual(body["intent"]["include_themes"], [])
        self.assertEqual(body["intent"]["exclude_themes"], ["comedy", "romance"])
        self.assertEqual(body["intent"]["target_dimensions"]["romance"], 10)
        self.assertEqual(body["intent"]["target_dimensions"]["humor"], 10)
        self.assertTrue(body["results"])
        for result in body["results"]:
            movie = result["movie"]
            terms = {term.casefold() for term in movie["genres"] + movie["themes"]}
            self.assertTrue({"comedy", "romance"}.isdisjoint(terms))

    def test_auto_mode_excludes_complete_action_comedy_phrase(self):
        with patch("app.main.tmdb_is_configured", return_value=True), patch(
            "app.main.search_tmdb_movies"
        ) as search_tmdb:
            response = self.client.post(
                "/api/search",
                json={"query": "not an action comedy", "limit": 20},
            )

        self.assertEqual(response.status_code, 200)
        search_tmdb.assert_not_called()
        body = response.json()
        self.assertEqual(body["intent"]["include_themes"], [])
        self.assertEqual(body["intent"]["exclude_themes"], ["action", "comedy"])
        self.assertEqual(body["intent"]["target_dimensions"]["action"], 10)
        self.assertEqual(body["intent"]["target_dimensions"]["humor"], 10)
        self.assertTrue(body["results"])
        for result in body["results"]:
            movie = result["movie"]
            terms = {term.casefold() for term in movie["genres"] + movie["themes"]}
            self.assertTrue({"action", "comedy"}.isdisjoint(terms))

    def test_auto_mode_routes_no_violence_to_vibe_search(self):
        with patch("app.main.tmdb_is_configured", return_value=True), patch(
            "app.main.search_tmdb_movies"
        ) as search_tmdb:
            for query in ("no violence", "violence-free movies"):
                with self.subTest(query=query):
                    response = self.client.post(
                        "/api/search",
                        json={"query": query, "limit": 20},
                    )

                    self.assertEqual(response.status_code, 200)
                    search_tmdb.assert_not_called()
                    body = response.json()
                    self.assertEqual(body["intent"]["include_themes"], [])
                    self.assertEqual(body["intent"]["exclude_themes"], ["action"])
                    self.assertEqual(
                        body["intent"]["target_dimensions"]["action"],
                        10,
                    )
                    self.assertTrue(body["results"])
                    self.assertIn("low action", body["results"][0]["why"])
                    for result in body["results"]:
                        movie = result["movie"]
                        terms = {
                            term.casefold()
                            for term in movie["genres"] + movie["themes"]
                        }
                        self.assertNotIn("action", terms)

    def test_auto_mode_routes_compact_nonviolent_to_vibe_search(self):
        with patch("app.main.tmdb_is_configured", return_value=True), patch(
            "app.main.search_tmdb_movies"
        ) as search_tmdb:
            response = self.client.post(
                "/api/search",
                json={"query": "nonviolent movies", "limit": 20},
            )

        self.assertEqual(response.status_code, 200)
        search_tmdb.assert_not_called()
        body = response.json()
        self.assertEqual(body["intent"]["include_themes"], [])
        self.assertEqual(body["intent"]["exclude_themes"], ["action"])
        self.assertEqual(body["intent"]["target_dimensions"]["action"], 10)
        self.assertTrue(body["results"])
        for result in body["results"]:
            movie = result["movie"]
            terms = {term.casefold() for term in movie["genres"] + movie["themes"]}
            self.assertNotIn("action", terms)

    @patch("app.main.tmdb_is_configured", return_value=False)
    def test_action_genre_survives_a_violence_limit(self, _configured):
        cases = (
            ("nonviolent action movies", 10),
            ("non-violent action movies", 10),
            ("action movies without violence", 10),
            ("action movies with no violence", 10),
            ("action but not violent", 10),
            ("action with less violence", 50),
            ("action with minimal violence", 30),
        )

        for query, expected_target in cases:
            with self.subTest(query=query):
                response = self.client.post(
                    "/api/search",
                    json={"query": query, "mode": "vibe", "limit": 20},
                )

                self.assertEqual(response.status_code, 200)
                intent = response.json()["intent"]
                self.assertEqual(intent["include_themes"], ["action"])
                self.assertNotIn("action", intent["exclude_themes"])
                self.assertEqual(
                    intent["target_dimensions"]["action"],
                    expected_target,
                )

    @patch("app.main.tmdb_is_configured", return_value=False)
    def test_direct_action_exclusion_wins_over_violence_alias(self, _configured):
        response = self.client.post(
            "/api/search",
            json={
                "query": "violent movies without action",
                "mode": "vibe",
                "limit": 20,
            },
        )

        self.assertEqual(response.status_code, 200)
        intent = response.json()["intent"]
        self.assertEqual(intent["include_themes"], [])
        self.assertEqual(intent["exclude_themes"], ["action"])
        self.assertEqual(intent["target_dimensions"]["action"], 10)

    @patch("app.main.tmdb_is_configured", return_value=False)
    def test_genres_survive_separate_intensity_limits(self, _configured):
        cases = (
            ("comedy but not funny", "comedy", "humor", 10),
            ("not funny but still a comedy", "comedy", "humor", 10),
            ("comedy without much humor", "comedy", "humor", 30),
            ("comedy with little humor", "comedy", "humor", 30),
            ("comedy with few laughs", "comedy", "humor", 30),
            ("comedy with a few laughs", "comedy", "humor", 60),
            ("romance but not romantic", "romance", "romance", 10),
            (
                "romance with little romantic content",
                "romance",
                "romance",
                30,
            ),
            ("mystery but not mysterious", "mystery", "mystery", 10),
            (
                "mystery with little mysterious content",
                "mystery",
                "mystery",
                30,
            ),
        )

        for query, genre, dimension, expected_target in cases:
            with self.subTest(query=query):
                response = self.client.post(
                    "/api/search",
                    json={"query": query, "mode": "vibe", "limit": 20},
                )

                self.assertEqual(response.status_code, 200)
                body = response.json()
                intent = body["intent"]
                self.assertIn(genre, intent["include_themes"])
                self.assertNotIn(genre, intent["exclude_themes"])
                self.assertEqual(
                    intent["target_dimensions"][dimension],
                    expected_target,
                )
                self.assertTrue(body["results"])
                self.assertTrue(
                    all(
                        genre in {
                            *(item.casefold() for item in result["movie"]["genres"]),
                            *(item.casefold() for item in result["movie"]["themes"]),
                        }
                        for result in body["results"]
                    )
                )

    def test_auto_mode_honors_comma_only_exclusion_lists(self):
        with patch("app.main.tmdb_is_configured", return_value=True), patch(
            "app.main.search_tmdb_movies"
        ) as search_tmdb:
            response = self.client.post(
                "/api/search",
                json={"query": "no horror, comedy, romance movies", "limit": 20},
            )

        self.assertEqual(response.status_code, 200)
        search_tmdb.assert_not_called()
        body = response.json()
        self.assertEqual(body["intent"]["include_themes"], [])
        self.assertEqual(
            body["intent"]["exclude_themes"],
            ["comedy", "horror", "romance"],
        )
        self.assertTrue(body["results"])
        for result in body["results"]:
            movie = result["movie"]
            terms = {term.casefold() for term in movie["genres"] + movie["themes"]}
            self.assertTrue({"comedy", "horror", "romance"}.isdisjoint(terms))

    def test_auto_mode_routes_korean_thriller_to_vibe_search(self):
        with patch("app.main.tmdb_is_configured", return_value=True), patch(
            "app.main.search_tmdb_movies"
        ) as search_tmdb:
            response = self.client.post(
                "/api/search",
                json={"query": "Korean thriller", "limit": 1},
            )

        self.assertEqual(response.status_code, 200)
        search_tmdb.assert_not_called()
        body = response.json()
        self.assertEqual(body["intent"]["preferred_countries"], ["South Korea"])
        self.assertEqual(body["results"][0]["movie"]["title"], "Parasite")

    @patch("app.main.discover_tmdb_movies", return_value=[])
    @patch("app.main.search_tmdb_movies")
    @patch("app.main.tmdb_is_configured", return_value=True)
    def test_auto_mode_routes_tmdb_country_aliases_to_discovery(
        self,
        _configured,
        search_tmdb,
        discover,
    ):
        for query, country in (
            ("Canadian mystery", "Canada"),
            ("Irish comedy", "Ireland"),
            ("Nollywood drama", "Nigeria"),
            ("South African thriller", "South Africa"),
            ("Swedish thriller", "Sweden"),
            ("Turkish drama", "Turkey"),
        ):
            with self.subTest(query=query):
                response = self.client.post(
                    "/api/search",
                    json={"query": query, "limit": 6},
                )

                self.assertEqual(response.status_code, 200)
                self.assertEqual(
                    response.json()["intent"]["preferred_countries"],
                    [country],
                )
                search_tmdb.assert_not_called()
                discover.assert_called_once()
                discover.reset_mock()

    def test_auto_mode_limits_bengali_mystery_to_indian_catalog(self):
        with patch("app.main.tmdb_is_configured", return_value=True), patch(
            "app.main.search_tmdb_movies"
        ) as search_tmdb:
            response = self.client.post(
                "/api/search",
                json={"query": "Bengali mystery", "limit": 6},
            )

        self.assertEqual(response.status_code, 200)
        search_tmdb.assert_not_called()
        body = response.json()
        self.assertEqual(body["intent"]["preferred_countries"], ["India"])
        self.assertTrue(body["results"])
        self.assertTrue(
            all(result["movie"]["country"] == "India" for result in body["results"])
        )

    def test_country_and_year_filters_do_not_leak_other_countries(self):
        response = self.client.post(
            "/api/search",
            json={"query": "Indian movies from the 1990s", "limit": 6},
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["intent"]["preferred_countries"], ["India"])
        self.assertEqual(body["intent"]["min_year"], 1990)
        self.assertEqual(body["intent"]["max_year"], 1999)
        self.assertEqual(body["results"], [])

    @patch("app.main.tmdb_is_configured", return_value=False)
    def test_canonical_country_names_are_applied_by_the_api(self, _configured):
        french = self.client.post(
            "/api/search",
            json={"query": "movies from France", "limit": 6},
        )
        without_india = self.client.post(
            "/api/search",
            json={"query": "movies not from India", "limit": 20},
        )

        self.assertEqual(french.status_code, 200)
        self.assertEqual(french.json()["intent"]["preferred_countries"], ["France"])
        self.assertTrue(french.json()["results"])
        self.assertTrue(all(
            result["movie"]["country"] == "France"
            for result in french.json()["results"]
        ))

        self.assertEqual(without_india.status_code, 200)
        self.assertEqual(
            without_india.json()["intent"]["excluded_countries"],
            ["India"],
        )
        self.assertTrue(without_india.json()["results"])
        self.assertTrue(all(
            result["movie"]["country"] != "India"
            for result in without_india.json()["results"]
        ))

    @patch("app.main.tmdb_is_configured", return_value=False)
    def test_auto_mode_routes_plain_us_country_aliases(self, _configured):
        for query in ("US movies", "US films", "movies from the US"):
            with self.subTest(query=query):
                response = self.client.post(
                    "/api/search",
                    json={"query": query, "limit": 20},
                )

                self.assertEqual(response.status_code, 200)
                body = response.json()
                self.assertEqual(body["intent"]["preferred_countries"], ["USA"])
                self.assertTrue(body["results"])
                self.assertTrue(all(
                    result["movie"]["country"] == "USA"
                    for result in body["results"]
                ))

    @patch("app.main.tmdb_is_configured", return_value=False)
    def test_auto_mode_does_not_treat_us_pronoun_as_a_country(self, _configured):
        for query in (
            "show us movies with plot twists",
            "give us films from the 2000s",
        ):
            with self.subTest(query=query):
                response = self.client.post(
                    "/api/search",
                    json={"query": query, "limit": 20},
                )

                self.assertEqual(response.status_code, 200)
                body = response.json()
                self.assertEqual(body["intent"]["preferred_countries"], [])
                self.assertTrue(body["results"])
                self.assertTrue(any(
                    result["movie"]["country"] != "USA"
                    for result in body["results"]
                ))

    def test_auto_mode_routes_anime_to_japanese_catalog(self):
        with patch("app.main.tmdb_is_configured", return_value=True), patch(
            "app.main.search_tmdb_movies"
        ) as search_tmdb:
            response = self.client.post(
                "/api/search",
                json={"query": "anime", "limit": 1},
            )

        self.assertEqual(response.status_code, 200)
        search_tmdb.assert_not_called()
        body = response.json()
        self.assertEqual(body["intent"]["preferred_countries"], ["Japan"])
        self.assertEqual(body["results"][0]["movie"]["title"], "Spirited Away")

    def test_auto_mode_routes_fantasy_to_vibe_search(self):
        with patch("app.main.tmdb_is_configured", return_value=True), patch(
            "app.main.search_tmdb_movies"
        ) as search_tmdb:
            response = self.client.post(
                "/api/search",
                json={"query": "fantasy movie", "limit": 2},
            )

        self.assertEqual(response.status_code, 200)
        search_tmdb.assert_not_called()
        body = response.json()
        self.assertIn("fantasy", body["intent"]["include_themes"])
        self.assertTrue(
            all("Fantasy" in result["movie"]["genres"] for result in body["results"])
        )

    def test_auto_mode_routes_animated_movie_to_vibe_search(self):
        with patch("app.main.tmdb_is_configured", return_value=True), patch(
            "app.main.search_tmdb_movies"
        ) as search_tmdb:
            response = self.client.post(
                "/api/search",
                json={"query": "animated movie", "limit": 1},
            )

        self.assertEqual(response.status_code, 200)
        search_tmdb.assert_not_called()
        body = response.json()
        self.assertIn("animation", body["intent"]["include_themes"])
        self.assertEqual(body["results"][0]["movie"]["title"], "Spirited Away")

    def test_auto_mode_routes_catalog_genres_to_vibe_search(self):
        with patch("app.main.tmdb_is_configured", return_value=True), patch(
            "app.main.search_tmdb_movies"
        ) as search_tmdb:
            response = self.client.post(
                "/api/search",
                json={"query": "adventure movie", "limit": 3},
            )

        self.assertEqual(response.status_code, 200)
        search_tmdb.assert_not_called()
        body = response.json()
        self.assertIn("adventure", body["intent"]["include_themes"])
        self.assertTrue(
            all("Adventure" in result["movie"]["genres"] for result in body["results"])
        )

    def test_auto_mode_routes_decade_request_to_vibe_search(self):
        with patch("app.main.tmdb_is_configured", return_value=True), patch(
            "app.main.search_tmdb_movies"
        ) as search_tmdb:
            response = self.client.post(
                "/api/search",
                json={"query": "movies from the 2010's", "limit": 20},
            )

        self.assertEqual(response.status_code, 200)
        search_tmdb.assert_not_called()
        body = response.json()
        self.assertEqual(body["intent"]["min_year"], 2010)
        self.assertEqual(body["intent"]["max_year"], 2019)
        self.assertTrue(body["results"])
        self.assertTrue(
            all(2010 <= result["movie"]["year"] <= 2019 for result in body["results"])
        )

    def test_auto_mode_routes_relative_year_requests_to_vibe_search(self):
        current_year = date.today().year
        current_decade_start = current_year // 10 * 10
        previous_decade_start = (current_year // 10 - 1) * 10
        cases = (
            ("movies from this year", current_year, current_year),
            ("movies from last year", current_year - 1, current_year - 1),
            ("movies exactly 5 years old", current_year - 5, current_year - 5),
            ("films that are 5 years old", current_year - 5, current_year - 5),
            ("movies released 5 years ago", current_year - 5, current_year - 5),
            ("5-year-old movies", current_year - 5, current_year - 5),
            ("5 year old films", current_year - 5, current_year - 5),
            ("movies that came out 5 years ago", current_year - 5, current_year - 5),
            ("movies a year old", current_year - 1, current_year - 1),
            ("one-year-old films", current_year - 1, current_year - 1),
            ("movies from a year ago", current_year - 1, current_year - 1),
            ("films released one year ago", current_year - 1, current_year - 1),
            ("films from five years back", current_year - 5, current_year - 5),
            ("movies a couple years old", current_year - 2, current_year - 2),
            ("films released a couple of years ago", current_year - 2, current_year - 2),
            ("movies a few years old", current_year - 3, current_year - 3),
            ("films released a few years ago", current_year - 3, current_year - 3),
            ("movies half a dozen years old", current_year - 6, current_year - 6),
            ("films released a dozen years ago", current_year - 12, current_year - 12),
            ("movies 2 yrs old", current_year - 2, current_year - 2),
            ("films released 2 yrs ago", current_year - 2, current_year - 2),
            ("movies five years old", current_year - 5, current_year - 5),
            ("ten-year-old films", current_year - 10, current_year - 10),
            ("movies made twenty five years ago", current_year - 25, current_year - 25),
            ("movies ninety nine years old", current_year - 99, current_year - 99),
            ("movies from the past year", current_year, current_year),
            ("films released this past year", current_year, current_year),
            ("movies from the past 5 years", current_year - 4, current_year),
            ("movies from the last couple of years", current_year - 1, current_year),
            ("movies from the last few years", current_year - 2, current_year),
            ("movies from the last half dozen years", current_year - 5, current_year),
            ("movies from the last dozen years", current_year - 11, current_year),
            ("movies from the last 5 yrs", current_year - 4, current_year),
            ("movies from the latest 5 years", current_year - 4, current_year),
            ("films over the most recent five years", current_year - 4, current_year),
            ("movies in the last 10 years", current_year - 9, current_year),
            ("movies from the last decade", current_year - 9, current_year),
            ("movies between 2015 and last year", 2015, current_year - 1),
            ("films from 2015 to the previous year", 2015, current_year - 1),
            ("films in the past decade", current_year - 9, current_year),
            ("movies from the past five years", current_year - 4, current_year),
            ("films in the last ten years", current_year - 9, current_year),
            ("movies over the past twenty five years", current_year - 24, current_year),
            ("movies within the last ninety nine years", current_year - 98, current_year),
            ("last five years movies", current_year - 4, current_year),
            ("latest five years movies", current_year - 4, current_year),
            ("past ten years films", current_year - 9, current_year),
            ("movies last five years", current_year - 4, current_year),
            ("movies most recent five years", current_year - 4, current_year),
            ("films past ten years", current_year - 9, current_year),
            ("last decade movies", current_year - 9, current_year),
            ("movies from the most recent decade", current_year - 9, current_year),
            ("movies from the previous five years", current_year - 5, current_year - 1),
            ("films in the prior ten years", current_year - 10, current_year - 1),
            ("previous five years movies", current_year - 5, current_year - 1),
            ("previous couple of years movies", current_year - 2, current_year - 1),
            ("previous few years movies", current_year - 3, current_year - 1),
            ("previous half a dozen years movies", current_year - 6, current_year - 1),
            ("previous dozen years movies", current_year - 12, current_year - 1),
            ("previous 2 yrs movies", current_year - 2, current_year - 1),
            ("movies previous five years", current_year - 5, current_year - 1),
            ("movies from the previous decade", previous_decade_start, previous_decade_start + 9),
            ("films in the prior decade", previous_decade_start, previous_decade_start + 9),
            ("previous decade movies", previous_decade_start, previous_decade_start + 9),
            ("movies previous decade", previous_decade_start, previous_decade_start + 9),
            ("movies from this decade", current_decade_start, current_year),
            ("films in the current decade", current_decade_start, current_year),
            ("this decade movies", current_decade_start, current_year),
            ("movies this decade", current_decade_start, current_year),
        )

        for query, min_year, max_year in cases:
            with self.subTest(query=query), patch(
                "app.main.tmdb_is_configured", return_value=True
            ), patch("app.main.search_tmdb_movies") as search_tmdb:
                response = self.client.post(
                    "/api/search",
                    json={"query": query, "limit": 20},
                )

                self.assertEqual(response.status_code, 200)
                search_tmdb.assert_not_called()
                body = response.json()
                self.assertEqual(body["intent"]["min_year"], min_year)
                self.assertEqual(body["intent"]["max_year"], max_year)
                self.assertTrue(
                    all(
                        min_year <= result["movie"]["year"] <= max_year
                        for result in body["results"]
                    )
                )

    def test_auto_mode_routes_bare_recency_requests_to_recent_results(self):
        current_year = date.today().year
        catalog = [
            *MOVIES,
            next(movie for movie in MOVIES if movie.country == "India").model_copy(
                update={"title": "Recent Indian Fixture", "year": current_year - 1},
            ),
        ]

        for query in (
            "latest movies",
            "recently released movies",
            "newly released films",
            "just released movies",
            "recently released Indian movies",
            "movies released recently",
            "films released lately",
            "films which were released recently",
        ):
            with self.subTest(query=query), patch(
                "app.main.tmdb_is_configured", return_value=True
            ), patch("app.main.search_tmdb_movies") as search_tmdb, patch("app.main.MOVIES", catalog):
                response = self.client.post(
                    "/api/search",
                    json={"query": query, "limit": 20},
                )

                self.assertEqual(response.status_code, 200)
                search_tmdb.assert_not_called()
                body = response.json()
                years = [result["movie"]["year"] for result in body["results"]]
                self.assertTrue(body["intent"]["prefer_recent"])
                self.assertEqual(body["intent"]["min_year"], current_year - 4)
                self.assertEqual(body["intent"]["max_year"], current_year)
                if "Indian" in query:
                    self.assertEqual(
                        body["intent"]["preferred_countries"],
                        ["India"],
                    )
                    self.assertTrue(
                        all(
                            result["movie"]["country"] == "India"
                            for result in body["results"]
                        )
                    )
                self.assertTrue(years)
                self.assertEqual(years, sorted(years, reverse=True))

    def test_auto_mode_honors_negated_recency_requests(self):
        current_year = date.today().year

        for query in (
            "no recent movies",
            "not recently released films",
            "avoid new releases",
            "anything but the latest movies",
            "movies that are not recent",
            "movies that aren't recently released",
            "films which are not newly released",
            "no movies released recently",
            "movies that were not released recently",
            "films which weren't released lately",
        ):
            with self.subTest(query=query), patch(
                "app.main.tmdb_is_configured", return_value=True
            ), patch("app.main.search_tmdb_movies") as search_tmdb:
                response = self.client.post(
                    "/api/search",
                    json={"query": query, "limit": 20},
                )

                self.assertEqual(response.status_code, 200)
                search_tmdb.assert_not_called()
                body = response.json()
                years = [result["movie"]["year"] for result in body["results"]]
                self.assertFalse(body["intent"]["prefer_recent"])
                self.assertIsNone(body["intent"]["min_year"])
                self.assertEqual(body["intent"]["max_year"], current_year - 5)
                self.assertTrue(years)
                self.assertTrue(all(year <= current_year - 5 for year in years))

    def test_auto_mode_intersects_recency_with_explicit_year_boundaries(self):
        current_year = date.today().year
        cases = (
            (
                f"recent movies after {current_year - 6}",
                current_year - 4,
                current_year,
                True,
            ),
            (
                f"latest films before {current_year}",
                current_year - 4,
                current_year - 1,
                True,
            ),
            (
                f"no recent movies after {current_year - 16}",
                current_year - 15,
                current_year - 5,
                False,
            ),
            (
                "avoid new releases from 2001 onwards",
                2001,
                current_year - 5,
                False,
            ),
        )

        for query, min_year, max_year, prefer_recent in cases:
            with self.subTest(query=query), patch(
                "app.main.tmdb_is_configured", return_value=True
            ), patch("app.main.search_tmdb_movies") as search_tmdb:
                response = self.client.post(
                    "/api/search",
                    json={"query": query, "limit": 20},
                )

                self.assertEqual(response.status_code, 200)
                search_tmdb.assert_not_called()
                body = response.json()
                years = [result["movie"]["year"] for result in body["results"]]
                self.assertEqual(body["intent"]["prefer_recent"], prefer_recent)
                self.assertEqual(body["intent"]["min_year"], min_year)
                self.assertEqual(body["intent"]["max_year"], max_year)
                self.assertTrue(years)
                self.assertTrue(all(min_year <= year <= max_year for year in years))

    def test_auto_mode_routes_relative_year_boundaries_to_vibe_search(self):
        current_year = date.today().year
        cases = (
            ("movies before last year", None, current_year - 2),
            ("movies through last year", None, current_year - 1),
            ("movies at least 10 years old", None, current_year - 10),
            ("movies at least 10 yrs old", None, current_year - 10),
            ("movies at least a few years old", None, current_year - 3),
            ("movies at least half a dozen years old", None, current_year - 6),
            ("movies at least a dozen years old", None, current_year - 12),
            ("films at most 5 years old", current_year - 5, None),
            ("movies no more than 5 years old", current_year - 5, None),
            ("movies no older than 5 years", current_year - 5, None),
            ("movies up to 5 years old", current_year - 5, None),
            ("movies 5 years old or newer", current_year - 5, None),
            ("movies 10 years old or older", None, current_year - 10),
            ("movies younger than 5 years old", current_year - 4, None),
            ("movies younger than 5 yrs old", current_year - 4, None),
            ("movies younger than a few years old", current_year - 2, None),
            ("movies younger than half a dozen years old", current_year - 5, None),
            ("movies younger than a dozen years old", current_year - 11, None),
            ("films less than 5 years old", current_year - 4, None),
            ("movies under 5 years old", current_year - 4, None),
            ("movies newer than 5 years old", current_year - 4, None),
            ("movies older than 10 years old", None, current_year - 11),
            ("films more than 10 years old", None, current_year - 11),
            ("movies over 10 years old", None, current_year - 11),
            ("movies at most one year old", current_year - 1, None),
            ("movies older than one year old", None, current_year - 2),
            ("movies not older than 5 years old", current_year - 5, None),
            ("movies no newer than 5 years old", None, current_year - 5),
            ("movies not newer than 5 years old", None, current_year - 5),
            ("movies no younger than 5 years old", None, current_year - 5),
            ("movies not younger than 5 years old", None, current_year - 5),
            ("movies not more than 5 years old", current_year - 5, None),
            ("movies not less than 5 years old", None, current_year - 5),
            ("movies at most five years old", current_year - 5, None),
            ("movies older than ten years old", None, current_year - 11),
            ("movies not less than twenty five years old", None, current_year - 25),
            ("movies after last year", current_year, None),
            ("movies since last year", current_year - 1, None),
        )

        for query, min_year, max_year in cases:
            with self.subTest(query=query), patch(
                "app.main.tmdb_is_configured", return_value=True
            ), patch("app.main.search_tmdb_movies") as search_tmdb:
                response = self.client.post(
                    "/api/search",
                    json={"query": query, "limit": 20},
                )

                self.assertEqual(response.status_code, 200)
                search_tmdb.assert_not_called()
                body = response.json()
                self.assertEqual(body["intent"]["min_year"], min_year)
                self.assertEqual(body["intent"]["max_year"], max_year)
                self.assertTrue(all(
                    (min_year is None or result["movie"]["year"] >= min_year)
                    and (max_year is None or result["movie"]["year"] <= max_year)
                    for result in body["results"]
                ))

    def test_auto_mode_honors_inclusive_relative_year_boundaries(self):
        current_year = date.today().year
        cases = (
            ("movies not before last year", current_year - 1, None),
            ("movies not produced before 2015", 2015, None),
            ("movies not produced before last year", current_year - 1, None),
            ("movies from last year or later", current_year - 1, None),
            ("movies not after last year", None, current_year - 1),
            ("movies not produced after 2015", None, 2015),
            ("movies not produced after last year", None, current_year - 1),
            ("last year or earlier movies", None, current_year - 1),
        )

        for query, min_year, max_year in cases:
            with self.subTest(query=query), patch(
                "app.main.tmdb_is_configured", return_value=True
            ), patch("app.main.search_tmdb_movies") as search_tmdb:
                response = self.client.post(
                    "/api/search",
                    json={"query": query, "limit": 20},
                )

                self.assertEqual(response.status_code, 200)
                search_tmdb.assert_not_called()
                body = response.json()
                self.assertEqual(body["intent"]["min_year"], min_year)
                self.assertEqual(body["intent"]["max_year"], max_year)
                self.assertTrue(all(
                    (min_year is None or result["movie"]["year"] >= min_year)
                    and (max_year is None or result["movie"]["year"] <= max_year)
                    for result in body["results"]
                ))

    def test_auto_mode_routes_decade_aliases_to_vibe_search(self):
        for query, min_year, max_year in (
            ("movies from the '00s", 2000, 2009),
            ("movies from the noughties", 2000, 2009),
            ("movies from the aughts", 2000, 2009),
            ("movies from the 10s", 2010, 2019),
            ("movies from the '90s", 1990, 1999),
        ):
            with self.subTest(query=query), patch(
                "app.main.tmdb_is_configured", return_value=True
            ), patch("app.main.search_tmdb_movies") as search_tmdb:
                response = self.client.post(
                    "/api/search",
                    json={"query": query, "limit": 20},
                )

                self.assertEqual(response.status_code, 200)
                search_tmdb.assert_not_called()
                body = response.json()
                self.assertEqual(body["intent"]["min_year"], min_year)
                self.assertEqual(body["intent"]["max_year"], max_year)
                self.assertTrue(body["results"])
                self.assertTrue(
                    all(
                        min_year <= result["movie"]["year"] <= max_year
                        for result in body["results"]
                    )
                )

    def test_auto_mode_routes_decade_segments_to_vibe_search(self):
        for query, min_year, max_year in (
            ("movies from the early 2000s", 2000, 2003),
            ("movies from the mid-2010s", 2014, 2016),
            ("movies from the late 2010s", 2017, 2019),
        ):
            with self.subTest(query=query), patch(
                "app.main.tmdb_is_configured", return_value=True
            ), patch("app.main.search_tmdb_movies") as search_tmdb:
                response = self.client.post(
                    "/api/search",
                    json={"query": query, "limit": 20},
                )

                self.assertEqual(response.status_code, 200)
                search_tmdb.assert_not_called()
                body = response.json()
                self.assertEqual(body["intent"]["min_year"], min_year)
                self.assertEqual(body["intent"]["max_year"], max_year)
                self.assertTrue(body["results"])
                self.assertTrue(
                    all(
                        min_year <= result["movie"]["year"] <= max_year
                        for result in body["results"]
                    )
                )

    def test_auto_mode_intersects_decades_with_year_boundaries(self):
        for query, min_year, max_year in (
            ("movies from the 2000s but after 2004", 2005, 2009),
            ("movies from the 2010s no later than 2015", 2010, 2015),
        ):
            with self.subTest(query=query), patch(
                "app.main.tmdb_is_configured", return_value=True
            ), patch("app.main.search_tmdb_movies") as search_tmdb:
                response = self.client.post(
                    "/api/search",
                    json={"query": query, "limit": 20},
                )

                self.assertEqual(response.status_code, 200)
                search_tmdb.assert_not_called()
                body = response.json()
                self.assertEqual(body["intent"]["min_year"], min_year)
                self.assertEqual(body["intent"]["max_year"], max_year)
                self.assertTrue(body["results"])
                self.assertTrue(
                    all(
                        min_year <= result["movie"]["year"] <= max_year
                        for result in body["results"]
                    )
                )

    def test_auto_mode_applies_decade_boundary_qualifiers(self):
        for query, min_year, max_year in (
            ("movies from before the 2000s", None, 1999),
            ("movies after the 90s", 2000, None),
            ("movies through the nineties", None, 1999),
            ("movies since the 90s", 1990, None),
        ):
            with self.subTest(query=query), patch(
                "app.main.tmdb_is_configured", return_value=True
            ), patch("app.main.search_tmdb_movies") as search_tmdb:
                response = self.client.post(
                    "/api/search",
                    json={"query": query, "limit": 20},
                )

                self.assertEqual(response.status_code, 200)
                search_tmdb.assert_not_called()
                body = response.json()
                self.assertEqual(body["intent"]["min_year"], min_year)
                self.assertEqual(body["intent"]["max_year"], max_year)
                self.assertTrue(body["results"])
                self.assertTrue(all(
                    (min_year is None or result["movie"]["year"] >= min_year)
                    and (max_year is None or result["movie"]["year"] <= max_year)
                    for result in body["results"]
                ))

    def test_auto_mode_routes_century_searches_to_vibe_discovery(self):
        for query, min_year, max_year in (
            ("20th-century movies", 1901, 2000),
            ("twenty-first century films through 2010", 2001, 2010),
        ):
            with self.subTest(query=query), patch(
                "app.main.tmdb_is_configured", return_value=True
            ), patch("app.main.search_tmdb_movies") as search_tmdb:
                response = self.client.post(
                    "/api/search",
                    json={"query": query, "limit": 20},
                )

                self.assertEqual(response.status_code, 200)
                search_tmdb.assert_not_called()
                body = response.json()
                self.assertEqual(body["intent"]["min_year"], min_year)
                self.assertEqual(body["intent"]["max_year"], max_year)
                self.assertTrue(body["results"])
                self.assertTrue(all(
                    min_year <= result["movie"]["year"] <= max_year
                    for result in body["results"]
                ))

    def test_auto_mode_applies_century_boundary_qualifiers(self):
        for query, min_year, max_year in (
            ("movies after the 20th century", 2001, None),
            ("films before the twenty-first century", None, 2000),
            ("movies since the 21st century", 2001, None),
            ("films through the twentieth century", None, 2000),
            ("20th-century movies and earlier", None, 2000),
        ):
            with self.subTest(query=query), patch(
                "app.main.tmdb_is_configured", return_value=True
            ), patch("app.main.search_tmdb_movies") as search_tmdb:
                response = self.client.post(
                    "/api/search",
                    json={"query": query, "limit": 20},
                )

                self.assertEqual(response.status_code, 200)
                search_tmdb.assert_not_called()
                body = response.json()
                self.assertEqual(body["intent"]["min_year"], min_year)
                self.assertEqual(body["intent"]["max_year"], max_year)
                self.assertTrue(body["results"])
                self.assertTrue(all(
                    (min_year is None or result["movie"]["year"] >= min_year)
                    and (max_year is None or result["movie"]["year"] <= max_year)
                    for result in body["results"]
                ))

    def test_auto_mode_applies_strict_release_boundary_synonyms(self):
        for query, min_year, max_year in (
            ("movies prior to 2010", None, 2009),
            ("films later than 2020", 2021, None),
            ("movies prior to the 1990s", None, 1989),
            ("films subsequent to the eighties", 1990, None),
            ("movies prior to the 21st century", None, 2000),
            ("films subsequent to the twentieth century", 2001, None),
        ):
            with self.subTest(query=query), patch(
                "app.main.tmdb_is_configured", return_value=True
            ), patch("app.main.search_tmdb_movies") as search_tmdb:
                response = self.client.post(
                    "/api/search",
                    json={"query": query, "limit": 20},
                )

                self.assertEqual(response.status_code, 200)
                search_tmdb.assert_not_called()
                body = response.json()
                self.assertEqual(body["intent"]["min_year"], min_year)
                self.assertEqual(body["intent"]["max_year"], max_year)
                self.assertTrue(body["results"])
                self.assertTrue(all(
                    (min_year is None or result["movie"]["year"] >= min_year)
                    and (max_year is None or result["movie"]["year"] <= max_year)
                    for result in body["results"]
                ))

    def test_auto_mode_applies_inclusive_release_boundary_suffixes(self):
        for query, min_year, max_year in (
            ("movies from 2010 forward", 2010, None),
            ("films from 2010 and before", None, 2010),
            ("movies from the 1990s forward", 1990, None),
            ("movies from the 2000s and before", None, 2009),
            ("twentieth century films and after", 1901, None),
            ("21st century movies and before", None, 2100),
        ):
            with self.subTest(query=query), patch(
                "app.main.tmdb_is_configured", return_value=True
            ), patch("app.main.search_tmdb_movies") as search_tmdb:
                response = self.client.post(
                    "/api/search",
                    json={"query": query, "limit": 20},
                )

                self.assertEqual(response.status_code, 200)
                search_tmdb.assert_not_called()
                body = response.json()
                self.assertEqual(body["intent"]["min_year"], min_year)
                self.assertEqual(body["intent"]["max_year"], max_year)
                self.assertTrue(body["results"])
                self.assertTrue(all(
                    (min_year is None or result["movie"]["year"] >= min_year)
                    and (max_year is None or result["movie"]["year"] <= max_year)
                    for result in body["results"]
                ))

    def test_auto_mode_routes_natural_release_years_to_vibe_search(self):
        for query in (
            "films from 2015",
            "something from 2015",
            "anything from the year 2015",
            "one during 2015",
            "something released back in 2015",
            "something from back in 2015",
            "movies of 2015",
            "films of the year 2015",
            "best movies of 2015",
            "releases from 2015",
            "best releases of 2015",
            "titles from 2015",
            "best titles of 2015",
            "movies 2015",
            "2015 films",
            "a 2015 release",
            "2015 releases",
            "a 2015 title",
            "2015 titles",
            "movies released 2015",
            "movies that came out in 2015",
            "films that came out during the year 2015",
            "films that came out back in 2015",
        ):
            with self.subTest(query=query), patch(
                "app.main.tmdb_is_configured", return_value=True
            ), patch("app.main.search_tmdb_movies") as search_tmdb:
                response = self.client.post(
                    "/api/search",
                    json={"query": query, "limit": 20},
                )

                self.assertEqual(response.status_code, 200)
                search_tmdb.assert_not_called()
                body = response.json()
                self.assertEqual(body["intent"]["min_year"], 2015)
                self.assertEqual(body["intent"]["max_year"], 2015)
                self.assertTrue(body["results"])
                self.assertTrue(
                    all(
                        result["movie"]["year"] == 2015
                        for result in body["results"]
                    )
                )

    def test_auto_mode_routes_natural_year_ranges_to_vibe_search(self):
        for query in (
            "movies from 2013 to 2016",
            "movies from 2013 through 2016",
            "movies from 2013-2016",
            "movies from 2013–2016",
            "movies from 2013-16",
            "movies from 2016-13",
            "movies 2013-2016",
            "2013 to 2016 films",
        ):
            with self.subTest(query=query), patch(
                "app.main.tmdb_is_configured", return_value=True
            ), patch("app.main.search_tmdb_movies") as search_tmdb:
                response = self.client.post(
                    "/api/search",
                    json={"query": query, "limit": 20},
                )

                self.assertEqual(response.status_code, 200)
                search_tmdb.assert_not_called()
                body = response.json()
                self.assertEqual(body["intent"]["min_year"], 2013)
                self.assertEqual(body["intent"]["max_year"], 2016)
                self.assertTrue(body["results"])
                self.assertTrue(
                    all(
                        2013 <= result["movie"]["year"] <= 2016
                        for result in body["results"]
                    )
                )

    def test_auto_mode_routes_adjacent_release_year_alternatives_to_vibe_search(self):
        for query in (
            "movies from 2021 or 2022",
            "movies released in both 2022 and 2021",
            "2021 and 2022 films",
        ):
            with self.subTest(query=query), patch(
                "app.main.tmdb_is_configured", return_value=True
            ), patch("app.main.search_tmdb_movies") as search_tmdb:
                response = self.client.post(
                    "/api/search",
                    json={"query": query, "limit": 20},
                )

                self.assertEqual(response.status_code, 200)
                search_tmdb.assert_not_called()
                body = response.json()
                self.assertEqual(body["intent"]["min_year"], 2021)
                self.assertEqual(body["intent"]["max_year"], 2022)
                self.assertTrue(body["results"])
                self.assertTrue(all(
                    result["movie"]["year"] in {2021, 2022}
                    for result in body["results"]
                ))

    def test_auto_mode_routes_inclusive_year_boundaries_to_vibe_search(self):
        cases = (
            ("after 2018 movies", 2019, None),
            ("newer than 2018 movies", 2019, None),
            ("post-2010 movies", 2011, None),
            ("since 2019 movies", 2019, None),
            ("before 2010 movies", None, 2009),
            ("older than 2010 movies", None, 2009),
            ("pre-2010 movies", None, 2009),
            ("movies from 2015 onwards", 2015, None),
            ("movies 2015 or later", 2015, None),
            ("movies from 2015 to present", 2015, None),
            ("movies from 2015-present", 2015, None),
            ("2015-present movies", 2015, None),
            ("movies from 2015 to date", 2015, None),
            ("movies from 2015-current", 2015, None),
            ("films released 2015 through today", 2015, None),
            ("movies between 2015 and now", 2015, None),
            ("movies between 2015 and this year", 2015, None),
            ("films from 2015 to this year", 2015, None),
            ("movies not before 2015", 2015, None),
            ("movies no earlier than 2015", 2015, None),
            ("movies released on or after 2015", 2015, None),
            ("movies at least 2015", 2015, None),
            ("movies no older than 2015", 2015, None),
            ("movies not older than 2015", 2015, None),
            ("movies up to 2015", None, 2015),
            ("2015 or earlier films", None, 2015),
            ("movies not after 2015", None, 2015),
            ("movies no later than 2015", None, 2015),
            ("movies released on or before 2015", None, 2015),
            ("movies at most 2015", None, 2015),
            ("movies no newer than 2015", None, 2015),
            ("movies not newer than 2015", None, 2015),
        )

        for query, min_year, max_year in cases:
            with self.subTest(query=query), patch(
                "app.main.tmdb_is_configured", return_value=True
            ), patch("app.main.search_tmdb_movies") as search_tmdb:
                response = self.client.post(
                    "/api/search",
                    json={"query": query, "limit": 20},
                )

                self.assertEqual(response.status_code, 200)
                search_tmdb.assert_not_called()
                body = response.json()
                self.assertEqual(body["intent"]["min_year"], min_year)
                self.assertEqual(body["intent"]["max_year"], max_year)
                self.assertTrue(body["results"])
                self.assertTrue(
                    all(
                        (min_year is None or result["movie"]["year"] >= min_year)
                        and (max_year is None or result["movie"]["year"] <= max_year)
                        for result in body["results"]
                    )
                )

    def test_auto_mode_uses_parsed_themes_to_avoid_title_search(self):
        for query, theme in (
            ("biopic", "biography"),
            ("true story movies", "biography"),
            ("films based on real events", "biography"),
            ("movies based on actual events", "biography"),
            ("movies based on real life", "biography"),
            ("space movie", "space"),
            ("family movie", "family"),
            ("kids movies", "family friendly"),
            ("movies for kids", "family friendly"),
            ("period piece", "history"),
            ("costume drama", "history"),
            ("super hero films", "superhero"),
            ("comic book movies", "superhero"),
            ("war movie", "war"),
        ):
            with self.subTest(query=query), patch(
                "app.main.tmdb_is_configured", return_value=True
            ), patch("app.main.search_tmdb_movies") as search_tmdb:
                response = self.client.post(
                    "/api/search",
                    json={"query": query, "limit": 3},
                )

                self.assertEqual(response.status_code, 200)
                search_tmdb.assert_not_called()
                self.assertIn(theme, response.json()["intent"]["include_themes"])
                self.assertTrue(response.json()["results"])

                if query in {
                    "biopic",
                    "true story movies",
                    "films based on real events",
                    "movies based on actual events",
                    "movies based on real life",
                }:
                    self.assertEqual(
                        {
                            result["movie"]["title"]
                            for result in response.json()["results"][:2]
                        },
                        {"Oppenheimer", "Dangal"},
                    )
                if query in {"kids movies", "movies for kids"}:
                    self.assertEqual(
                        response.json()["results"][0]["movie"]["title"],
                        "Coco",
                    )
                    self.assertTrue(all(
                        "Family" in result["movie"]["genres"]
                        for result in response.json()["results"]
                    ))
                    self.assertIn(
                        "matches family friendly",
                        response.json()["results"][0]["why"],
                    )
                if query in {"period piece", "costume drama"}:
                    self.assertIn(
                        "History",
                        response.json()["results"][0]["movie"]["genres"],
                    )
                if query in {"super hero films", "comic book movies"}:
                    self.assertIn(
                        "superhero",
                        response.json()["results"][0]["movie"]["themes"],
                    )

    @patch("app.main.search_tmdb_movies")
    @patch("app.main.tmdb_is_configured", return_value=True)
    def test_title_mode_bypasses_title_guessing(self, _configured, search_tmdb):
        search_tmdb.return_value = [
            MovieDNA(
                title="The Dark Knight",
                year=2008,
                country="USA",
                genres=["Action", "Crime"],
                themes=["justice"],
                dimensions={"action": 94, "darkness": 89},
                summary="A fictional TMDB-backed test movie.",
                source="tmdb",
                source_id="155",
            )
        ]

        response = self.client.post(
            "/api/search",
            json={"query": "The Dark Knight", "mode": "title"},
        )

        self.assertEqual(response.status_code, 200)
        search_tmdb.assert_called_once_with("The Dark Knight", 6)
        self.assertEqual(response.json()["results"][0]["movie"]["source"], "tmdb")

    def test_vibe_mode_never_triggers_title_search(self):
        with patch("app.main.tmdb_is_configured", return_value=True), patch(
            "app.main.search_tmdb_movies"
        ) as search_tmdb:
            response = self.client.post(
                "/api/search",
                json={"query": "Arrival", "mode": "vibe"},
            )

        self.assertEqual(response.status_code, 200)
        search_tmdb.assert_not_called()

    @patch("app.main.tmdb_is_configured", return_value=False)
    def test_topic_requests_do_not_treat_incidental_words_as_titles(self, _configured):
        cases = (
            ("movies about first contact", [], []),
            ("Films About Grief After the Arrival of Aliens", ["grief"], []),
            ("Movies about grief like Arrival", ["grief"], ["Arrival"]),
            ("Movies about grief, not like Arrival", ["grief"], []),
        )
        for mode in ("auto", "vibe"):
            for query, themes, references in cases:
                with self.subTest(mode=mode, query=query):
                    response = self.client.post(
                        "/api/search", json={"query": query, "mode": mode},
                    )
                    self.assertEqual(response.status_code, 200)
                    body = response.json()
                    self.assertEqual(body["ai_provider"], "rule-based-v0.1")
                    self.assertEqual(body["intent"]["include_themes"], themes)
                    self.assertEqual(body["intent"]["reference_titles"], references)
                    self.assertTrue(body["results"])

    @patch("app.main.tmdb_is_configured", return_value=False)
    def test_exact_title_with_topic_prefix_still_uses_title_search(self, _configured):
        movie = MOVIES[0].model_copy(update={"title": "A Film About Grief"})
        with patch("app.main.MOVIES", [movie]):
            response = self.client.post("/api/search", json={"query": movie.title})

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["ai_provider"], "cinedna-title-catalog")
        self.assertEqual(body["results"][0]["movie"]["title"], movie.title)

    def test_auto_mode_keeps_reference_recommendations_out_of_title_search(self):
        interstellar = next(movie for movie in MOVIES if movie.title == "Interstellar")
        cases = (
            ("Like Interstellar, but darker and less complicated", "darkness"),
            ("Interstellar but funnier", "humor"),
        )

        for query, adjusted_dimension in cases:
            with self.subTest(query=query), patch(
                "app.main.tmdb_is_configured", return_value=True
            ), patch("app.main.search_tmdb_movies") as search_tmdb, patch(
                "app.main.discover_tmdb_movies", return_value=[]
            ) as discover_tmdb:
                response = self.client.post("/api/search", json={"query": query})

                self.assertEqual(response.status_code, 200)
                search_tmdb.assert_not_called()
                discover_tmdb.assert_called_once()
                intent = response.json()["intent"]
                self.assertEqual(intent["reference_titles"], ["Interstellar"])
                self.assertNotEqual(
                    intent["target_dimensions"][adjusted_dimension],
                    interstellar.dimensions[adjusted_dimension],
                )

    def test_external_movie_dna_drives_more_like_this_search(self):
        interstellar = next(movie for movie in MOVIES if movie.title == "Interstellar")
        external_reference = MovieDNA(
            title="Remote Space Story",
            year=2026,
            country="International",
            genres=["Science Fiction"],
            themes=["space", "family"],
            dimensions=dict(interstellar.dimensions),
            summary="A fictional expanded-catalog reference movie.",
            source="tmdb",
            source_id="987654",
        )

        response = self.client.post(
            "/api/search",
            json={
                "query": "Like Remote Space Story, but show me a different movie with similar DNA",
                "mode": "vibe",
                "reference_movie": external_reference.model_dump(mode="json"),
            },
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["intent"]["reference_titles"], ["Remote Space Story"])
        self.assertEqual(body["intent"]["target_dimensions"], interstellar.dimensions)
        self.assertEqual(body["results"][0]["movie"]["title"], "Interstellar")

    @patch("app.main.tmdb_is_configured", return_value=False)
    def test_auto_search_uses_explicit_reference_even_for_an_exact_title(self, _configured):
        reference = next(movie for movie in MOVIES if movie.title == "Interstellar")
        body = {"query": reference.title, "reference_movie": reference.model_dump(mode="json")}

        automatic = self.client.post("/api/search", json=body)
        vibe = self.client.post("/api/search", json={**body, "mode": "vibe"})
        title = self.client.post("/api/search", json={**body, "mode": "title"})
        bare = self.client.post("/api/search", json={"query": reference.title})

        self.assertEqual(automatic.status_code, 200)
        self.assertEqual(vibe.status_code, 200)
        self.assertEqual(automatic.json()["intent"]["reference_titles"], [reference.title])
        self.assertEqual(automatic.json(), vibe.json())
        self.assertTrue(automatic.json()["results"])
        self.assertNotIn(
            reference.title,
            [result["movie"]["title"] for result in automatic.json()["results"]],
        )
        for response in (title, bare):
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["ai_provider"], "cinedna-title-catalog")
            self.assertEqual(response.json()["results"][0]["movie"]["title"], reference.title)

    def test_explicit_reference_dna_does_not_require_title_in_query(self):
        reference_movie = MOVIES[0]
        response = self.client.post(
            "/api/search",
            json={
                "query": "make it darker",
                "mode": "vibe",
                "reference_movie": reference_movie.model_dump(mode="json"),
            },
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["intent"]["reference_titles"], [reference_movie.title])
        self.assertEqual(
            body["intent"]["target_dimensions"]["world_building"],
            reference_movie.dimensions["world_building"],
        )
        self.assertGreater(
            body["intent"]["target_dimensions"]["darkness"],
            reference_movie.dimensions["darkness"],
        )
        self.assertNotIn(
            reference_movie.title,
            [result["movie"]["title"] for result in body["results"]],
        )

    @patch("app.main.discover_tmdb_movies")
    @patch("app.main.tmdb_is_configured", return_value=True)
    def test_explicit_reference_keeps_same_title_remakes(
        self,
        _configured,
        discover_tmdb,
    ):
        reference_movie = MovieDNA(
            title="Echo",
            year=2000,
            country="USA",
            genres=["Drama"],
            themes=["identity"],
            dimensions={"character_depth": 92},
            summary="The original film.",
            source="tmdb",
            source_id="100",
        )
        discover_tmdb.return_value = [
            reference_movie.model_copy(update={"source_id": "101"}),
            reference_movie.model_copy(update={
                "year": 2020,
                "summary": "A distinct remake.",
                "source_id": "200",
            }),
        ]

        response = self.client.post(
            "/api/search",
            json={
                "query": "Find a different movie with similar DNA",
                "mode": "vibe",
                "limit": 20,
                "reference_movie": reference_movie.model_dump(mode="json"),
            },
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["intent"]["reference_titles"], ["Echo"])
        self.assertEqual(
            [
                (result["movie"]["year"], result["movie"]["source_id"])
                for result in body["results"]
                if result["movie"]["title"] == "Echo"
            ],
            [(2020, "200")],
        )

    def test_explicit_reference_uses_symmetric_dna_similarity(self):
        reference_movie = MovieDNA(
            title="Reference",
            year=2000,
            country="USA",
            genres=["Drama"],
            themes=[],
            dimensions={"darkness": 70},
            summary="Reference profile.",
            source="tmdb",
            source_id="100",
        )
        candidates = [
            MovieDNA(
                title="Darker",
                year=2020,
                country="USA",
                genres=["Drama"],
                themes=[],
                dimensions={"darkness": 90},
                summary="Darker candidate.",
                source="tmdb",
                source_id="200",
            ),
            MovieDNA(
                title="Lighter",
                year=2021,
                country="USA",
                genres=["Drama"],
                themes=[],
                dimensions={"darkness": 50},
                summary="Lighter candidate.",
                source="tmdb",
                source_id="201",
            ),
        ]

        with patch("app.main.MOVIES", []), patch(
            "app.main.tmdb_is_configured", return_value=True
        ), patch(
            "app.main.discover_tmdb_movies", return_value=candidates
        ):
            response = self.client.post(
                "/api/search",
                json={
                    "query": "Find a different movie with similar DNA",
                    "mode": "vibe",
                    "limit": 20,
                    "reference_movie": reference_movie.model_dump(mode="json"),
                },
            )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["intent"]["reference_titles"], ["Reference"])
        self.assertEqual(
            {
                result["movie"]["title"]: result["score"]
                for result in body["results"]
            },
            {"Darker": 50.0, "Lighter": 50.0},
        )

    @patch("app.main.search_tmdb_movies", return_value=[])
    @patch("app.main.tmdb_is_configured", return_value=True)
    def test_title_mode_falls_back_to_local_catalog(self, _configured, _search_tmdb):
        response = self.client.post(
            "/api/search",
            json={"query": "Interstelar", "mode": "title"},
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["ai_provider"], "cinedna-title-catalog")
        self.assertEqual(body["results"][0]["movie"]["title"], "Interstellar")

    @patch("app.main.search_tmdb_movies", return_value=[])
    @patch("app.main.tmdb_is_configured", return_value=True)
    def test_title_mode_does_not_return_unrelated_vibe_results(
        self, _configured, _search_tmdb
    ):
        response = self.client.post(
            "/api/search",
            json={"query": "A Movie That Does Not Exist", "mode": "title"},
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["results"], [])
        self.assertIn("No movie title matched", body["intent"]["explanation"])

    @patch("app.main.search_tmdb_movies", return_value=[])
    @patch("app.main.tmdb_is_configured", return_value=True)
    def test_auto_mode_does_not_return_unrelated_vibes_for_missing_title(
        self,
        _configured,
        search_tmdb,
    ):
        query = "A Movie That Does Not Exist"

        response = self.client.post(
            "/api/search",
            json={"query": query},
        )

        self.assertEqual(response.status_code, 200)
        search_tmdb.assert_called_once_with(query, 6)
        body = response.json()
        self.assertEqual(body["results"], [])
        self.assertEqual(body["ai_provider"], "cinedna-title-catalog")
        self.assertIn("No movie title matched", body["intent"]["explanation"])

    @patch("app.main.tmdb_is_configured", return_value=False)
    def test_title_mode_uses_local_catalog_without_tmdb(self, _configured):
        response = self.client.post(
            "/api/search",
            json={"query": "Dune", "mode": "title"},
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["results"][0]["movie"]["title"], "Dune")
        self.assertEqual(body["results"][0]["movie"]["year"], 2021)
        self.assertIn(
            "Dune: Part Two",
            {result["movie"]["title"] for result in body["results"]},
        )
        self.assertEqual(body["ai_provider"], "cinedna-title-catalog")

    @patch("app.main.tmdb_is_configured", return_value=False)
    def test_bahubali_spelling_falls_back_to_local_catalog(self, _configured):
        response = self.client.post(
            "/api/search",
            json={"query": "bahubali"},
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["results"][0]["movie"]["title"], "Baahubali: The Beginning")
        self.assertEqual(body["ai_provider"], "cinedna-title-catalog")

    @patch("app.main.tmdb_is_configured", return_value=False)
    def test_rrr_is_available_in_local_catalog(self, _configured):
        response = self.client.post(
            "/api/search",
            json={"query": "rrr"},
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        movie = body["results"][0]["movie"]
        self.assertEqual(movie["title"], "RRR")
        self.assertEqual(movie["country"], "India")
        self.assertIn("Action", movie["genres"])
        self.assertGreaterEqual(movie["dimensions"]["action"], 95)
        self.assertGreaterEqual(movie["dimensions"]["visual_spectacle"], 95)
        self.assertEqual(body["ai_provider"], "cinedna-title-catalog")

    @patch("app.main.tmdb_is_configured", return_value=False)
    def test_expanded_catalog_resolves_popular_titles_without_tmdb(self, _configured):
        cases = {
            "titanic": ("Titanic", "USA"),
            "shawshank redemption": ("The Shawshank Redemption", "USA"),
            "avatar": ("Avatar", "USA"),
            "avengers endgame": ("Avengers: Endgame", "USA"),
            "दंगल": ("Dangal", "India"),
            "pk": ("PK", "India"),
            "ಕಾಂತಾರ": ("Kantara", "India"),
            "올드보이": ("Oldboy", "South Korea"),
            "부산행": ("Train to Busan", "South Korea"),
            "君の名は。": ("Your Name", "Japan"),
            "spider-man into the spider-verse": ("Spider-Man: Into the Spider-Verse", "USA"),
            "coco": ("Coco", "USA"),
            "amelie": ("Amélie", "France"),
            "cidade de deus": ("City of God", "Brazil"),
            "oppenheimer": ("Oppenheimer", "USA"),
            "barbie": ("Barbie", "USA"),
            "everything everywhere all at once": ("Everything Everywhere All at Once", "USA"),
            "pan's labyrinth": ("Pan's Labyrinth", "Spain"),
            "roma": ("Roma", "Mexico"),
            "el secreto de sus ojos": ("The Secret in Their Eyes", "Argentina"),
            "the babadook": ("The Babadook", "Australia"),
            "incendies": ("Incendies", "Canada"),
            "lionheart": ("Lionheart", "Nigeria"),
        }

        for query, (expected_title, expected_country) in cases.items():
            with self.subTest(query=query):
                response = self.client.post(
                    "/api/search",
                    json={"query": query, "mode": "title"},
                )

                self.assertEqual(response.status_code, 200)
                body = response.json()
                self.assertTrue(body["results"])
                self.assertEqual(body["results"][0]["movie"]["title"], expected_title)
                self.assertEqual(body["results"][0]["movie"]["country"], expected_country)
                self.assertEqual(body["ai_provider"], "cinedna-title-catalog")

    @patch("app.main.tmdb_is_configured", return_value=False)
    def test_popular_animation_profiles_are_available_without_tmdb(self, _configured):
        expected = {
            "Spider-Man: Into the Spider-Verse": (2018, "Action"),
            "Coco": (2017, "Fantasy"),
        }

        for title, (year, genre) in expected.items():
            with self.subTest(title=title):
                response = self.client.get(
                    "/api/movie",
                    params={"title": title, "source": "cinedna"},
                )

                self.assertEqual(response.status_code, 200)
                movie = response.json()
                self.assertEqual(movie["title"], title)
                self.assertEqual(movie["year"], year)
                self.assertIn("Animation", movie["genres"])
                self.assertIn(genre, movie["genres"])
                self.assertEqual(movie["source"], "cinedna")

    @patch("app.main.tmdb_is_configured", return_value=False)
    def test_international_catalog_expansion_supports_country_discovery(self, _configured):
        cases = {
            "Spanish movies": ("Pan's Labyrinth", "Spain"),
            "Mexican movies": ("Roma", "Mexico"),
            "Argentinian movies": ("The Secret in Their Eyes", "Argentina"),
            "Australian movies": ("The Babadook", "Australia"),
            "Canadian movies": ("Incendies", "Canada"),
            "Nigerian movies": ("Lionheart", "Nigeria"),
        }

        for query, (expected_title, expected_country) in cases.items():
            with self.subTest(query=query):
                response = self.client.post(
                    "/api/search",
                    json={"query": query, "mode": "vibe", "limit": 20},
                )

                self.assertEqual(response.status_code, 200)
                body = response.json()
                self.assertTrue(body["results"])
                self.assertIn(
                    expected_title,
                    {result["movie"]["title"] for result in body["results"]},
                )
                self.assertTrue(
                    all(
                        result["movie"]["country"] == expected_country
                        for result in body["results"]
                    )
                )

    @patch("app.main.tmdb_is_configured", return_value=False)
    def test_recent_catalog_expansion_supports_release_year_discovery(self, _configured):
        response = self.client.post(
            "/api/search",
            json={"query": "movies from 2023", "limit": 20},
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body["results"])
        titles = {result["movie"]["title"] for result in body["results"]}
        self.assertTrue({"Oppenheimer", "Barbie"}.issubset(titles))
        self.assertTrue(all(result["movie"]["year"] == 2023 for result in body["results"]))

    @patch("app.main.tmdb_is_configured", return_value=False)
    def test_matrix_expands_offline_1990s_coverage(self, _configured):
        title_response = self.client.post(
            "/api/search",
            json={"query": "the matrix"},
        )

        self.assertEqual(title_response.status_code, 200)
        title_body = title_response.json()
        movie = title_body["results"][0]["movie"]
        self.assertEqual(movie["title"], "The Matrix")
        self.assertEqual(movie["year"], 1999)
        self.assertIn("Science Fiction", movie["genres"])
        self.assertGreaterEqual(movie["dimensions"]["action"], 90)
        self.assertEqual(title_body["ai_provider"], "cinedna-title-catalog")

        period_response = self.client.post(
            "/api/search",
            json={"query": "movies from the 1990s", "limit": 20},
        )

        self.assertEqual(period_response.status_code, 200)
        period_body = period_response.json()
        self.assertTrue(period_body["results"])
        self.assertIn(
            "The Matrix",
            {result["movie"]["title"] for result in period_body["results"]},
        )
        self.assertTrue(
            all(
                1990 <= result["movie"]["year"] <= 1999
                for result in period_body["results"]
            )
        )

    @patch("app.main.tmdb_is_configured", return_value=False)
    def test_godfather_expands_offline_1970s_coverage(self, _configured):
        title_response = self.client.post(
            "/api/search",
            json={"query": "the godfather"},
        )

        self.assertEqual(title_response.status_code, 200)
        title_body = title_response.json()
        movie = title_body["results"][0]["movie"]
        self.assertEqual(movie["title"], "The Godfather")
        self.assertEqual(movie["year"], 1972)
        self.assertIn("Crime", movie["genres"])
        self.assertGreaterEqual(movie["dimensions"]["character_depth"], 95)
        self.assertEqual(title_body["ai_provider"], "cinedna-title-catalog")

        period_response = self.client.post(
            "/api/search",
            json={"query": "seventies crime movies", "limit": 20},
        )

        self.assertEqual(period_response.status_code, 200)
        period_body = period_response.json()
        self.assertTrue(period_body["results"])
        self.assertIn(
            "The Godfather",
            {result["movie"]["title"] for result in period_body["results"]},
        )
        self.assertTrue(
            all(
                1970 <= result["movie"]["year"] <= 1979
                for result in period_body["results"]
            )
        )

    @patch("app.main.tmdb_is_configured", return_value=False)
    def test_2001_expands_offline_1960s_coverage(self, _configured):
        title_response = self.client.post(
            "/api/search",
            json={"query": "2001: A Space Odyssey"},
        )

        self.assertEqual(title_response.status_code, 200)
        title_body = title_response.json()
        movie = title_body["results"][0]["movie"]
        self.assertEqual(movie["title"], "2001: A Space Odyssey")
        self.assertEqual(movie["year"], 1968)
        self.assertIn("Science Fiction", movie["genres"])
        self.assertGreaterEqual(movie["dimensions"]["narrative_complexity"], 90)
        self.assertEqual(title_body["ai_provider"], "cinedna-title-catalog")

        period_response = self.client.post(
            "/api/search",
            json={"query": "sixties sci-fi movies", "limit": 20},
        )

        self.assertEqual(period_response.status_code, 200)
        period_body = period_response.json()
        self.assertTrue(period_body["results"])
        self.assertIn(
            "2001: A Space Odyssey",
            {result["movie"]["title"] for result in period_body["results"]},
        )
        self.assertTrue(
            all(
                1960 <= result["movie"]["year"] <= 1969
                for result in period_body["results"]
            )
        )

    @patch("app.main.tmdb_is_configured", return_value=False)
    def test_back_to_the_future_expands_offline_1980s_coverage(self, _configured):
        title_response = self.client.post(
            "/api/search",
            json={"query": "back to the future"},
        )

        self.assertEqual(title_response.status_code, 200)
        title_body = title_response.json()
        movie = title_body["results"][0]["movie"]
        self.assertEqual(movie["title"], "Back to the Future")
        self.assertEqual(movie["year"], 1985)
        self.assertIn("Science Fiction", movie["genres"])
        self.assertGreaterEqual(movie["dimensions"]["rewatchability"], 95)
        self.assertEqual(title_body["ai_provider"], "cinedna-title-catalog")

        period_response = self.client.post(
            "/api/search",
            json={"query": "eighties sci-fi movies", "limit": 20},
        )

        self.assertEqual(period_response.status_code, 200)
        period_body = period_response.json()
        self.assertTrue(period_body["results"])
        self.assertIn(
            "Back to the Future",
            {result["movie"]["title"] for result in period_body["results"]},
        )
        self.assertTrue(
            all(
                1980 <= result["movie"]["year"] <= 1989
                for result in period_body["results"]
            )
        )

    @patch("app.main.tmdb_is_configured", return_value=False)
    def test_parasite_is_available_in_local_catalog_by_both_titles(self, _configured):
        for query in ("parasite", "기생충"):
            with self.subTest(query=query):
                response = self.client.post(
                    "/api/search",
                    json={"query": query},
                )

                self.assertEqual(response.status_code, 200)
                body = response.json()
                movie = body["results"][0]["movie"]
                self.assertEqual(movie["title"], "Parasite")
                self.assertEqual(movie["original_title"], "기생충")
                self.assertEqual(movie["country"], "South Korea")
                self.assertIn("Thriller", movie["genres"])
                self.assertGreaterEqual(movie["dimensions"]["plot_twists"], 90)
                self.assertEqual(body["ai_provider"], "cinedna-title-catalog")

    @patch("app.main.tmdb_is_configured", return_value=False)
    def test_spirited_away_is_available_by_both_titles(self, _configured):
        for query in ("spirited away", "千と千尋の神隠し"):
            with self.subTest(query=query):
                response = self.client.post(
                    "/api/search",
                    json={"query": query},
                )

                self.assertEqual(response.status_code, 200)
                body = response.json()
                movie = body["results"][0]["movie"]
                self.assertEqual(movie["title"], "Spirited Away")
                self.assertEqual(movie["original_title"], "千と千尋の神隠し")
                self.assertEqual(movie["country"], "Japan")
                self.assertIn("Animation", movie["genres"])
                self.assertGreaterEqual(movie["dimensions"]["world_building"], 95)
                self.assertEqual(body["ai_provider"], "cinedna-title-catalog")

    @patch("app.main.tmdb_is_configured", return_value=False)
    def test_auto_mode_recognizes_exact_title_with_vibe_word(self, _configured):
        response = self.client.post(
            "/api/search",
            json={"query": "The Dark Knight"},
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["results"][0]["movie"]["title"], "The Dark Knight")
        self.assertEqual(body["ai_provider"], "cinedna-title-catalog")

    @patch("app.main.tmdb_is_configured", return_value=False)
    def test_auto_mode_recognizes_misspelled_title_with_vibe_word(self, _configured):
        response = self.client.post(
            "/api/search",
            json={"query": "dark knigt"},
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["results"][0]["movie"]["title"], "The Dark Knight")
        self.assertEqual(body["ai_provider"], "cinedna-title-catalog")
        self.assertEqual(body["intent"]["target_dimensions"], {})

    @patch("app.main.tmdb_is_configured", return_value=False)
    def test_auto_mode_recognizes_misspelled_multiword_titles(self, _configured):
        queries = {
            "avenger end game": "Avengers: Endgame",
            "shawshank redemtion": "The Shawshank Redemption",
            "spirited awy": "Spirited Away",
        }

        for query, expected_title in queries.items():
            with self.subTest(query=query):
                response = self.client.post(
                    "/api/search",
                    json={"query": query},
                )

                self.assertEqual(response.status_code, 200)
                body = response.json()
                self.assertEqual(body["results"][0]["movie"]["title"], expected_title)
                self.assertEqual(body["ai_provider"], "cinedna-title-catalog")

    @patch("app.main.search_tmdb_movies")
    @patch("app.main.tmdb_is_configured", return_value=True)
    def test_auto_mode_recognizes_title_cased_external_title_with_vibe_word(
        self,
        _configured,
        search_tmdb,
    ):
        search_tmdb.return_value = [
            MovieDNA(
                title="Fast Five",
                year=2011,
                country="USA",
                genres=["Action"],
                themes=["family"],
                dimensions={"action": 90, "pacing": 88},
                summary="A fictional TMDB-backed test movie.",
                source="tmdb",
                source_id="51497",
            )
        ]

        response = self.client.post(
            "/api/search",
            json={"query": "Fast Five"},
        )

        self.assertEqual(response.status_code, 200)
        search_tmdb.assert_called_once_with("Fast Five", 6)
        self.assertEqual(
            response.json()["results"][0]["movie"]["title"],
            "Fast Five",
        )

    @patch("app.main.search_tmdb_movies")
    @patch("app.main.tmdb_is_configured", return_value=True)
    def test_auto_mode_recognizes_long_title_cased_external_title(
        self,
        _configured,
        search_tmdb,
    ):
        title = "The Assassination of Jesse James by the Coward Robert Ford"
        search_tmdb.return_value = [
            MovieDNA(
                title=title,
                year=2007,
                country="USA",
                genres=["Drama", "Western"],
                themes=["crime"],
                dimensions={"character_depth": 88, "pacing": 35},
                summary="A fictional TMDB-backed test movie.",
                source="tmdb",
                source_id="4512",
            )
        ]

        response = self.client.post(
            "/api/search",
            json={"query": title},
        )

        self.assertEqual(response.status_code, 200)
        search_tmdb.assert_called_once_with(title, 6)
        self.assertEqual(
            response.json()["results"][0]["movie"]["title"],
            title,
        )

    @patch("app.main.search_tmdb_movies")
    @patch("app.main.tmdb_is_configured", return_value=True)
    def test_auto_mode_recognizes_title_cased_something_title(
        self,
        _configured,
        search_tmdb,
    ):
        search_tmdb.return_value = [
            MovieDNA(
                title="Something Borrowed",
                year=2011,
                country="USA",
                genres=["Comedy", "Romance"],
                themes=["friendship", "love"],
                dimensions={"humor": 70, "romance": 80},
                summary="A fictional TMDB-backed test movie.",
                source="tmdb",
                source_id="49022",
            )
        ]

        response = self.client.post(
            "/api/search",
            json={"query": "Something Borrowed"},
        )

        self.assertEqual(response.status_code, 200)
        search_tmdb.assert_called_once_with("Something Borrowed", 6)
        self.assertEqual(
            response.json()["results"][0]["movie"]["title"],
            "Something Borrowed",
        )

    @patch("app.main.search_tmdb_movies")
    @patch("app.main.tmdb_is_configured", return_value=True)
    def test_auto_mode_recognizes_title_cased_more_or_less_titles(
        self,
        _configured,
        search_tmdb,
    ):
        for title in ("No More Bets", "Less Than Zero"):
            with self.subTest(title=title):
                search_tmdb.reset_mock()
                search_tmdb.return_value = [
                    MovieDNA(
                        title=title,
                        year=2023,
                        country="International",
                        genres=["Drama"],
                        themes=[],
                        dimensions={"character_depth": 70},
                        summary="A fictional TMDB-backed test movie.",
                        source="tmdb",
                        source_id="12345",
                    )
                ]

                response = self.client.post(
                    "/api/search",
                    json={"query": title},
                )

                self.assertEqual(response.status_code, 200)
                search_tmdb.assert_called_once_with(title, 6)
                self.assertEqual(
                    response.json()["results"][0]["movie"]["title"],
                    title,
                )

    @patch("app.main.search_tmdb_movies")
    @patch("app.main.tmdb_is_configured", return_value=True)
    def test_auto_mode_recognizes_lowercase_title_containing_vibe_word(
        self,
        _configured,
        search_tmdb,
    ):
        search_tmdb.return_value = [
            MovieDNA(
                title="Darkman",
                year=1990,
                country="USA",
                genres=["Action", "Science Fiction"],
                themes=["revenge"],
                dimensions={"action": 85, "darkness": 70},
                summary="A fictional TMDB-backed test movie.",
                source="tmdb",
                source_id="9556",
            )
        ]

        response = self.client.post(
            "/api/search",
            json={"query": "darkman"},
        )

        self.assertEqual(response.status_code, 200)
        search_tmdb.assert_called_once_with("darkman", 6)
        self.assertEqual(
            response.json()["results"][0]["movie"]["title"],
            "Darkman",
        )

    @patch("app.main.tmdb_is_configured", return_value=False)
    def test_short_title_does_not_match_inside_unrelated_words(self, _configured):
        response = self.client.post(
            "/api/search",
            json={"query": "It", "mode": "title"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["results"], [])


if __name__ == "__main__":
    unittest.main()



class PublicCorsTests(unittest.TestCase):
    def test_any_origin_may_call_the_public_api_without_credentials(self):
        client = TestClient(app)
        for origin in ("https://claude.ai", "https://example.claudeusercontent.com", "null"):
            response = client.options("/api/search", headers={
                "Origin": origin,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type",
            })
            self.assertEqual(response.status_code, 200, origin)
            self.assertIn(response.headers.get("access-control-allow-origin"), (origin, "*"))
            self.assertNotEqual(response.headers.get("access-control-allow-credentials"), "true")
