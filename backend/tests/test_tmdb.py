import os
import unittest
from unittest.mock import Mock, patch

from app.data.movies import MOVIES
from app.models import MovieDNA, SearchIntent
from app.services.tmdb import (
    _from_tmdb,
    discover_tmdb_movies,
    get_movie_details,
    get_watch_providers,
    has_exact_local_title,
    lookup_movie,
    looks_like_title_query,
    resolve_tmdb_id,
    search_local_movies,
    search_tmdb_movies,
)


class TMDBProfileTests(unittest.TestCase):

    def test_generated_dna_does_not_depend_on_genre_order_or_duplicates(self):
        item = {"id": 42, "title": "Horror Comedy", "overview": "A strange evening."}
        # Horror and thriller add darkness, comedy subtracts it. The total
        # should be capped after all three contributions are counted.
        original = _from_tmdb({**item, "genre_ids": [27, 53, 35]})
        reordered = _from_tmdb({**item, "genre_ids": [35, 53, 27, 27]})
        self.assertEqual(original.dimensions["darkness"], 100)
        self.assertEqual(reordered.dimensions, original.dimensions)
        self.assertEqual(reordered.genres.count("Horror"), 1)

    @patch("app.services.tmdb._tmdb_get")
    def test_lookup_movie_ignores_malformed_result_collections(self, get):
        for results in (42, {"unexpected": "mapping"}, "unexpected"):
            with self.subTest(results=results):
                lookup_movie.cache_clear()
                get.return_value = {"results": results}

                self.assertIsNone(lookup_movie("Coco"))

    @patch("app.services.tmdb._tmdb_get")
    def test_lookup_movie_keeps_valid_items_from_mixed_results(self, get):
        lookup_movie.cache_clear()
        get.return_value = {"results": [
            None,
            "invalid",
            {"id": 354912, "title": "Coco", "release_date": "2017-10-27"},
        ]}

        movie = lookup_movie("Coco")

        self.assertIsNotNone(movie)
        self.assertEqual(movie.source_id, "354912")

    @patch("app.services.tmdb._tmdb_get")
    def test_lookup_movie_disambiguates_remakes_by_year(self, get):
        lookup_movie.cache_clear()
        get.return_value = {"results": [
            {"id": 841, "title": "Dune", "release_date": "1984-12-14"},
            {"id": 438631, "title": "Dune", "release_date": "2021-09-15"},
        ]}

        movie = lookup_movie("Dune", 2021)

        self.assertIsNotNone(movie)
        self.assertEqual(movie.source_id, "438631")

    @patch("app.services.tmdb._tmdb_get")
    def test_lookup_movie_rejects_wrong_year_fallback(self, get):
        lookup_movie.cache_clear()
        get.side_effect = [
            {"results": []},
            {"results": [
                {"id": 841, "title": "Dune", "release_date": "1984-12-14"},
            ]},
        ]

        self.assertIsNone(lookup_movie("Dune", 2021))

    @patch("app.services.tmdb._tmdb_get")
    def test_lookup_movie_checks_all_fallback_remakes_for_the_requested_year(self, get):
        lookup_movie.cache_clear()
        self.addCleanup(lookup_movie.cache_clear)
        get.side_effect = [
            {"results": []},
            {"results": [
                {"id": 841, "title": "Dune", "release_date": "1984-12-14"},
                {"id": 987, "title": "Dune"},
                {"id": 438631, "title": "Dune", "release_date": "2021-09-15"},
            ]},
        ]

        movie = lookup_movie("Dune", 2021)

        self.assertIsNotNone(movie)
        self.assertEqual(movie.source_id, "438631")
        self.assertEqual(get.call_args_list[0].args[1]["year"], 2021)
        self.assertNotIn("year", get.call_args_list[1].args[1])

    @patch("app.services.tmdb._tmdb_get")
    def test_lookup_movie_skips_unrelated_titles_and_loose_wrong_year_matches(self, get):
        lookup_movie.cache_clear()
        self.addCleanup(lookup_movie.cache_clear)
        get.return_value = {"results": [
            {"id": 1, "title": "Unrelated Movie", "release_date": "2021-01-01"},
            {"id": 2, "title": "Dune: Part Two", "release_date": "2024-03-01"},
            {"id": 3, "title": "Dune: Part One", "release_date": "2021-09-15"},
        ]}

        self.assertEqual(lookup_movie("Dune", 2021).source_id, "3")
        self.assertIsNone(lookup_movie("Coco", 2021))
        self.assertIsNone(lookup_movie("Dune", 1984))

    @patch("app.services.tmdb._tmdb_get")
    def test_lookup_movie_requires_exact_alias_for_unknown_year_fallback(self, get):
        lookup_movie.cache_clear()
        self.addCleanup(lookup_movie.cache_clear)
        get.side_effect = [
            {"results": []},
            {"results": [{"id": 2, "title": "Dune: Part Two"}]},
        ]

        self.assertIsNone(lookup_movie("Dune", 2021))

    @patch("app.services.tmdb._tmdb_get")
    def test_lookup_movie_retries_transient_misses_but_caches_success(self, get):
        lookup_movie.cache_clear()
        get.side_effect = [
            None,
            {"results": [
                {"id": 354912, "title": "Coco", "release_date": "2017-10-27"},
            ]},
        ]

        self.assertIsNone(lookup_movie("Coco"))
        movie = lookup_movie("Coco")
        cached = lookup_movie("Coco")

        self.assertIsNotNone(movie)
        self.assertIs(cached, movie)
        self.assertEqual(get.call_count, 2)

    @patch("app.services.tmdb._tmdb_get")
    def test_resolve_tmdb_id_skips_malformed_results_and_ids(self, get):
        get.return_value = {"results": [
            {"title": "Coco"},
            {"id": "354912", "title": "Coco"},
            {"id": True, "title": "Coco"},
            {"id": 354912, "title": "Coco"},
        ]}

        self.assertEqual(resolve_tmdb_id("Coco"), "354912")

        for results in ({"unexpected": "mapping"}, "unexpected", None):
            with self.subTest(results=results):
                get.return_value = {"results": results}
                self.assertIsNone(resolve_tmdb_id("Coco"))

    @patch("app.services.tmdb._tmdb_get")
    def test_resolve_tmdb_id_uses_first_safe_fallback(self, get):
        get.return_value = {"results": [
            {"id": 1, "title": "Restricted", "adult": True},
            {"id": -2, "title": "Invalid"},
            {"id": 3, "title": "Coco Before Chanel", "adult": False},
        ]}

        self.assertEqual(resolve_tmdb_id("Coco"), "3")

    @patch("app.services.tmdb._tmdb_get")
    def test_resolve_tmdb_id_disambiguates_remakes_by_year(self, get):
        get.return_value = {"results": [
            {"id": 841, "title": "Dune", "release_date": "1984-12-14"},
            {"id": 438631, "title": "Dune", "release_date": "2021-09-15"},
        ]}

        self.assertEqual(resolve_tmdb_id("Dune", 2021), "438631")

    @patch("app.services.tmdb._tmdb_get")
    def test_resolve_tmdb_id_rejects_conflicting_remake_years(self, get):
        get.return_value = {"results": [
            {"id": 841, "title": "Dune", "release_date": "1984-12-14"},
            {"id": 438631, "title": "Dune", "release_date": "2021-09-15"},
        ]}

        self.assertIsNone(resolve_tmdb_id("Dune", 2000))

    @patch("app.services.tmdb._tmdb_get")
    def test_resolve_tmdb_id_checks_year_even_for_non_exact_titles(self, get):
        get.return_value = {"results": [
            {"id": 77, "title": "Unrelated Film", "release_date": "2021-01-01"},
            {"id": 693134, "title": "Dune: Part Two", "release_date": "2024-02-27"},
            {"id": 438631, "title": "Dune: Part One", "release_date": "2021-09-15"},
            {"id": 42, "title": "Dune: Additional Footage"},
        ]}

        self.assertEqual(resolve_tmdb_id("Dune", 2021), "438631")
        self.assertIsNone(resolve_tmdb_id("Dune", 1984))

    @patch("app.services.tmdb._tmdb_get")
    def test_resolve_tmdb_id_does_not_attach_an_unrelated_movies_details(self, get):
        get.return_value = {"results": [
            {"id": 77, "title": "Unrelated Film", "release_date": "2021-01-01"},
        ]}

        self.assertIsNone(resolve_tmdb_id("Dune", 2021))
        self.assertIsNone(resolve_tmdb_id("Dune"))

    @patch("app.services.tmdb._tmdb_get")
    def test_watch_providers_skip_malformed_upstream_entries(self, get):
        get.return_value = {
            "results": {
                "US": {
                    "link": " https://www.themoviedb.org/movie/42/watch?locale=US ",
                    "flatrate": [
                        None,
                        "invalid",
                        {"provider_name": ["Invalid"]},
                        {"provider_name": " Max ", "logo_path": "//invalid.png"},
                        {"provider_name": "Max", "logo_path": "/duplicate.png"},
                    ],
                    "rent": {"provider_name": "Not a list"},
                    "buy": [
                        {"provider_name": "Store", "logo_path": "/store.png"},
                    ],
                },
            },
        }

        result = get_watch_providers("42", "US")

        self.assertEqual(
            result,
            {
                "region": "US",
                "link": "https://www.themoviedb.org/movie/42/watch?locale=US",
                "providers": [
                    {"name": "Max", "kind": "stream", "logo_url": None},
                    {
                        "name": "Store",
                        "kind": "buy",
                        "logo_url": "https://image.tmdb.org/t/p/w92/store.png",
                    },
                ],
            },
        )

    @patch("app.services.tmdb._tmdb_get")
    def test_watch_providers_normalize_and_dedupe_names(self, get):
        get.return_value = {
            "results": {
                "US": {
                    "flatrate": [
                        {
                            "provider_name": "  Apple   TV+\n",
                            "logo_path": "/apple.png",
                        },
                    ],
                    "rent": [
                        {
                            "provider_name": "apple tv+",
                            "logo_path": "/duplicate.png",
                        },
                    ],
                    "buy": [
                        {"provider_name": "x" * 101, "logo_path": "/long.png"},
                    ],
                },
            },
        }

        result = get_watch_providers("42", "US")

        self.assertEqual(
            result["providers"],
            [
                {
                    "name": "Apple TV+",
                    "kind": "stream",
                    "logo_url": "https://image.tmdb.org/t/p/w92/apple.png",
                },
            ],
        )

    @patch("app.services.tmdb._tmdb_get")
    def test_watch_providers_require_mapping_results_and_safe_link(self, get):
        for payload in ({"results": ["invalid"]}, {"results": {"US": ["invalid"]}}):
            with self.subTest(payload=payload):
                get.return_value = payload
                self.assertIsNone(get_watch_providers("42", "US"))

        get.return_value = {"results": {"US": {"link": "javascript:alert(1)"}}}
        self.assertEqual(
            get_watch_providers("42", "US"),
            {"region": "US", "link": None, "providers": []},
        )

    @patch("app.services.tmdb._tmdb_get")
    def test_watch_providers_only_expose_official_tmdb_links(self, get):
        invalid_links = (
            "https://example.com/movie/42/watch",
            "https://www.themoviedb.org.example.com/movie/42/watch",
            "https://user@www.themoviedb.org/movie/42/watch",
            "http://www.themoviedb.org/movie/42/watch",
            "https://www.themoviedb.org:444/movie/42/watch",
        )
        for link in invalid_links:
            with self.subTest(link=link):
                get.return_value = {"results": {"US": {"link": link}}}

                self.assertEqual(
                    get_watch_providers("42", "US"),
                    {"region": "US", "link": None, "providers": []},
                )

        get.return_value = {
            "results": {
                "US": {
                    "link": " https://themoviedb.org/movie/42/watch?locale=US "
                }
            }
        }
        self.assertEqual(
            get_watch_providers("42", "US")["link"],
            "https://themoviedb.org/movie/42/watch?locale=US",
        )

    @patch("app.services.tmdb._tmdb_get")
    def test_tmdb_resource_ids_are_positive_ascii_and_canonical(self, get):
        for invalid_id in ("0", "\u0664\u0662", "-1", "42/path"):
            with self.subTest(invalid_id=invalid_id):
                self.assertEqual(
                    get_watch_providers(invalid_id),
                    {"region": "US", "link": None, "providers": []},
                )
                self.assertIsNone(get_movie_details(invalid_id))
        get.assert_not_called()

        get.return_value = {"results": {}}
        get_watch_providers("00042")
        get.assert_called_once_with("/movie/42/watch/providers")

    def test_generated_profiles_only_use_valid_tmdb_poster_paths(self):
        item = {
            "id": 42,
            "title": "Poster Test",
            "release_date": "2024-01-01",
        }

        for poster_path in (
            {"unexpected": "shape"},
            ["/poster.jpg"],
            "https://example.com/poster.jpg",
            "//example.com/poster.jpg",
            "poster.jpg",
            "   ",
        ):
            with self.subTest(poster_path=poster_path):
                movie = _from_tmdb({**item, "poster_path": poster_path})

                self.assertIsNone(movie.poster_url)

        movie = _from_tmdb({**item, "poster_path": " /poster.jpg "})

        self.assertEqual(
            movie.poster_url,
            "https://image.tmdb.org/t/p/w500/poster.jpg",
        )

    def test_generated_profiles_require_valid_iso_release_dates(self):
        item = {
            "id": 42,
            "title": "Release Date Test",
        }

        for release_date in (
            "2024-02-30",
            "2024-99-99",
            "2024 garbage",
            "2024",
        ):
            with self.subTest(release_date=release_date):
                movie = _from_tmdb({**item, "release_date": release_date})

                self.assertEqual(movie.year, 0)

        movie = _from_tmdb({**item, "release_date": "2024-02-29"})

        self.assertEqual(movie.year, 2024)

    def test_generated_profiles_reject_out_of_range_ratings(self):
        item = {
            "id": 42,
            "title": "Rating Test",
            "release_date": "2024-01-01",
        }

        for vote_average in (-1, 10.1, "100"):
            with self.subTest(vote_average=vote_average):
                movie = _from_tmdb(
                    {**item, "vote_average": vote_average}
                )

                self.assertEqual(
                    movie.dimensions["rewatchability"],
                    35,
                )

        movie = _from_tmdb({**item, "vote_average": 7.5})

        self.assertEqual(movie.dimensions["rewatchability"], 80)

    @patch.dict(os.environ, {"TMDB_READ_TOKEN": "test-token"})
    @patch("app.services.tmdb.httpx.get")
    def test_movie_detail_fetch_by_id(self, get):
        from app.services.tmdb import get_tmdb_movie
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {
            "id": 256040, "title": "Baahubali: The Beginning",
            "genres": [{"id": 28, "name": "Action"}],
            "origin_country": ["IN"], "release_date": "2015-07-10",
            "overview": "An epic story.", "vote_average": 7.5,
        }
        get.return_value = response
        movie = get_tmdb_movie("256040")
        self.assertEqual(movie.title, "Baahubali: The Beginning")
        self.assertEqual(movie.genres, ["Action"])
        self.assertEqual(movie.source_id, "256040")

    @patch.dict(os.environ, {"TMDB_READ_TOKEN": "test-token"})
    @patch("app.services.tmdb.httpx.get")
    def test_movie_detail_uses_production_country_when_origin_is_missing(self, get):
        from app.services.tmdb import get_tmdb_movie
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {
            "id": 42,
            "title": "French Profile",
            "genres": [{"id": 18, "name": "Drama"}],
            "production_countries": [
                {"iso_3166_1": "FR", "name": "France"},
            ],
            "original_language": "en",
            "release_date": "2024-05-10",
            "overview": "A profile loaded from TMDB movie details.",
            "vote_average": 7.2,
        }
        get.return_value = response

        movie = get_tmdb_movie("42")

        self.assertEqual(movie.country, "France")

    @patch.dict(os.environ, {"TMDB_READ_TOKEN": "test-token"})
    @patch("app.services.tmdb.httpx.get")
    def test_movie_detail_preserves_unmapped_production_country_name(self, get):
        from app.services.tmdb import get_tmdb_movie
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {
            "id": 42,
            "title": "Dutch Profile",
            "genres": [{"id": 18, "name": "Drama"}],
            "production_countries": [
                {"iso_3166_1": "NL", "name": "Netherlands"},
            ],
            "original_language": "nl",
            "release_date": "2024-05-10",
        }
        get.return_value = response

        movie = get_tmdb_movie("42")

        self.assertEqual(movie.country, "Netherlands")

    def test_generated_profiles_reject_untrusted_country_name_fallbacks(self):
        item = {
            "id": 42,
            "title": "Country Test",
            "release_date": "2024-05-10",
        }

        for production_country in (
            {"iso_3166_1": "NLD", "name": "Netherlands"},
            {"iso_3166_1": "NL", "name": ["Netherlands"]},
            {"iso_3166_1": "NL", "name": " "},
            {"name": "Netherlands"},
        ):
            with self.subTest(production_country=production_country):
                movie = _from_tmdb({
                    **item,
                    "production_countries": [production_country],
                })

                self.assertEqual(movie.country, "International")

    @patch.dict(os.environ, {"TMDB_READ_TOKEN": "test-token"})
    def test_invalid_movie_id_does_not_trigger_network(self):
        from app.services.tmdb import get_tmdb_movie
        with patch("app.services.tmdb.httpx.get") as get:
            self.assertIsNone(get_tmdb_movie("../search"))
            self.assertIsNone(get_tmdb_movie("bad"))
            self.assertIsNone(get_tmdb_movie("\u0662\u0665\u0666\u0660\u0664\u0660"))
            self.assertIsNone(get_tmdb_movie("0"))
            get.assert_not_called()

    @patch.dict(os.environ, {"TMDB_READ_TOKEN": "test-token"})
    @patch("app.services.tmdb.httpx.get")
    def test_movie_detail_requires_the_requested_identity(self, get):
        from app.services.tmdb import get_tmdb_movie
        response = Mock()
        response.raise_for_status.return_value = None
        get.return_value = response

        invalid_payloads = (
            {"title": "Missing ID"},
            {"id": 0, "title": "Invalid ID"},
            {"id": "256040", "title": "String ID"},
            {"id": 999, "title": "Different Movie"},
            {"id": 256040, "title": "   ", "original_title": ""},
        )
        for payload in invalid_payloads:
            with self.subTest(payload=payload):
                response.json.return_value = payload

                self.assertIsNone(get_tmdb_movie("256040"))

    @patch.dict(os.environ, {"TMDB_READ_TOKEN": "test-token"})
    @patch("app.services.tmdb.httpx.get")
    def test_movie_detail_rejects_adult_content(self, get):
        from app.services.tmdb import get_tmdb_movie
        response = Mock()
        response.raise_for_status.return_value = None
        get.return_value = response

        for adult_value in (True, 1, "true", {"unexpected": "shape"}):
            with self.subTest(adult=adult_value):
                response.json.return_value = {
                    "id": 256040,
                    "title": "Restricted Movie",
                    "adult": adult_value,
                    "genres": [{"id": 18, "name": "Drama"}],
                }

                self.assertIsNone(get_tmdb_movie("256040"))

    @patch.dict(os.environ, {"TMDB_READ_TOKEN": "test-token"})
    @patch("app.services.tmdb.httpx.get")
    def test_movie_detail_tolerates_malformed_optional_text(self, get):
        from app.services.tmdb import get_tmdb_movie
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {
            "id": 256040,
            "title": "Stable Movie",
            "overview": ["unexpected", "shape"],
            "genres": [{"id": 18, "name": "Drama"}],
            "release_date": "2024-01-01",
        }
        get.return_value = response

        movie = get_tmdb_movie("256040")

        self.assertEqual(movie.title, "Stable Movie")
        self.assertEqual(movie.summary, "Movie metadata supplied by TMDB.")

    @patch.dict(os.environ, {"TMDB_READ_TOKEN": "test-token"})
    @patch("app.services.tmdb.httpx.get")
    def test_movie_detail_tolerates_malformed_optional_numbers(self, get):
        from app.services.tmdb import get_tmdb_movie
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {
            "id": 256040,
            "title": "Stable Movie",
            "genres": [{"id": 18, "name": "Drama"}],
            "release_date": {"unexpected": "shape"},
            "vote_average": ["unexpected", "shape"],
        }
        get.return_value = response

        movie = get_tmdb_movie("256040")

        self.assertEqual(movie.title, "Stable Movie")
        self.assertEqual(movie.year, 0)
        self.assertEqual(movie.dimensions["rewatchability"], 35)

    @patch.dict(os.environ, {"TMDB_READ_TOKEN": "test-token"})
    @patch("app.services.tmdb.httpx.get")
    def test_movie_detail_tolerates_malformed_optional_genres(self, get):
        from app.services.tmdb import get_tmdb_movie
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {
            "id": 256040,
            "title": "Stable Movie",
            "genres": None,
            "release_date": "2024-01-01",
        }
        get.return_value = response

        movie = get_tmdb_movie("256040")

        self.assertEqual(movie.title, "Stable Movie")
        self.assertEqual(movie.genres, ["Movie"])

    @patch.dict(os.environ, {"TMDB_READ_TOKEN": "test-token"})
    @patch("app.services.tmdb.httpx.get")
    def test_movie_detail_tolerates_malformed_optional_language(self, get):
        from app.services.tmdb import get_tmdb_movie
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {
            "id": 256040,
            "title": "Stable Movie",
            "original_language": ["unexpected", "shape"],
            "release_date": "2024-01-01",
        }
        get.return_value = response

        movie = get_tmdb_movie("256040")

        self.assertEqual(movie.title, "Stable Movie")
        self.assertEqual(movie.country, "International")

    def test_local_title_search_normalizes_unicode(self):
        amelie = MovieDNA(
            title="Amélie",
            year=2001,
            country="France",
            genres=["Comedy", "Romance"],
            themes=["love"],
            dimensions={},
            summary="A test movie with an accented title.",
        )
        baahubali = next(
            movie for movie in MOVIES
            if movie.title == "Baahubali: The Beginning"
        )

        self.assertTrue(has_exact_local_title("Amelie", [amelie]))
        self.assertEqual(search_local_movies("Amelie", [amelie]), [amelie])
        self.assertTrue(has_exact_local_title("బాహుబలి", [baahubali]))
        self.assertEqual(search_local_movies("బాహుబలి", [baahubali]), [baahubali])

    def test_title_casing_disambiguates_titles_with_vibe_words(self):
        for title in (
            "Fast Five",
            "Dark City",
            "Scary Movie",
            "Something Borrowed",
            "No More Bets",
            "Less Than Zero",
            "The Fast and the Furious",
            "The Assassination of Jesse James by the Coward Robert Ford",
        ):
            with self.subTest(title=title):
                self.assertTrue(looks_like_title_query(title))

        for description in (
            "fast action movie",
            "A dark mystery",
            "Like Interstellar",
            "scary movie",
            "something funny and romantic",
        ):
            with self.subTest(description=description):
                self.assertFalse(looks_like_title_query(description))

    def test_parsed_vibe_preferences_override_lowercase_title_guessing(self):
        self.assertTrue(looks_like_title_query("space movie"))
        self.assertFalse(looks_like_title_query("space movie", True))
        self.assertTrue(looks_like_title_query("Space Movie", True))

    def test_title_blockers_do_not_match_inside_larger_words(self):
        for title in ("darkman", "darkness falls", "breakfast at tiffanys"):
            with self.subTest(title=title):
                self.assertTrue(looks_like_title_query(title))

    @patch.dict(os.environ, {"TMDB_READ_TOKEN": "test-token"})
    @patch("app.services.tmdb.httpx.get")
    def test_invalid_catalog_json_fails_closed(self, get):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.side_effect = ValueError("invalid JSON")
        get.return_value = response

        self.assertEqual(search_tmdb_movies("Dune"), [])

    @patch.dict(os.environ, {"TMDB_READ_TOKEN": "test-token"})
    @patch("app.services.tmdb.httpx.get")
    def test_invalid_catalog_items_do_not_discard_valid_movies(self, get):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {
            "results": [
                None,
                {"title": "Broken", "vote_average": "not-a-number"},
                {
                    "id": 3,
                    "title": "Valid Movie",
                    "genre_ids": [18],
                    "overview": "A family faces a difficult choice.",
                    "vote_average": 7.5,
                    "release_date": "2026-01-01",
                },
            ]
        }
        get.return_value = response

        movies = search_tmdb_movies("Valid Movie", limit=1)

        self.assertEqual([movie.title for movie in movies], ["Valid Movie"])

    @patch.dict(os.environ, {"TMDB_READ_TOKEN": "test-token"})
    @patch("app.services.tmdb.httpx.get")
    def test_title_search_tolerates_malformed_optional_text(self, get):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {
            "results": [{
                "id": 3,
                "title": "Valid Movie",
                "overview": {"unexpected": "shape"},
                "release_date": "2024-01-01",
            }]
        }
        get.return_value = response

        movies = search_tmdb_movies("Valid Movie", limit=1)

        self.assertEqual([movie.title for movie in movies], ["Valid Movie"])
        self.assertEqual(movies[0].summary, "Movie metadata supplied by TMDB.")

    @patch.dict(os.environ, {"TMDB_READ_TOKEN": "test-token"})
    @patch("app.services.tmdb.httpx.get")
    def test_title_search_tolerates_malformed_optional_numbers(self, get):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {
            "results": [{
                "id": 3,
                "title": "Valid Movie",
                "release_date": {"unexpected": "shape"},
                "vote_average": ["unexpected", "shape"],
            }]
        }
        get.return_value = response

        movies = search_tmdb_movies("Valid Movie", limit=1)

        self.assertEqual([movie.title for movie in movies], ["Valid Movie"])
        self.assertEqual(movies[0].year, 0)
        self.assertEqual(movies[0].dimensions["rewatchability"], 35)

    @patch.dict(os.environ, {"TMDB_READ_TOKEN": "test-token"})
    @patch("app.services.tmdb.httpx.get")
    def test_title_search_tolerates_malformed_optional_genres(self, get):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {
            "results": [{
                "id": 3,
                "title": "Valid Movie",
                "genre_ids": None,
                "release_date": "2024-01-01",
            }]
        }
        get.return_value = response

        movies = search_tmdb_movies("Valid Movie", limit=1)

        self.assertEqual([movie.title for movie in movies], ["Valid Movie"])
        self.assertEqual(movies[0].genres, ["Movie"])

    @patch.dict(os.environ, {"TMDB_READ_TOKEN": "test-token"})
    @patch("app.services.tmdb.httpx.get")
    def test_title_search_tolerates_malformed_optional_language(self, get):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {
            "results": [{
                "id": 3,
                "title": "Valid Movie",
                "original_language": {"unexpected": "shape"},
                "release_date": "2024-01-01",
            }]
        }
        get.return_value = response

        movies = search_tmdb_movies("Valid Movie", limit=1)

        self.assertEqual([movie.title for movie in movies], ["Valid Movie"])
        self.assertEqual(movies[0].country, "International")

    @patch.dict(os.environ, {"TMDB_READ_TOKEN": "test-token"})
    @patch("app.services.tmdb.httpx.get")
    def test_title_search_skips_punctuation_only_results_without_losing_matches(self, get):
        get.return_value.json.return_value = {"results": [
            {"id": 7, "title": "!!!", "original_title": "…"},
            {"id": 8, "title": "Coco", "release_date": "2017-10-27"},
        ]}
        self.assertEqual([movie.title for movie in search_tmdb_movies("Coco")], ["Coco"])

    @patch.dict(os.environ, {"TMDB_READ_TOKEN": "test-token"})
    @patch("app.services.tmdb.httpx.get")
    def test_title_search_skips_irrelevant_results_before_applying_limit(self, get):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {
            "results": [
                {
                    "id": 1,
                    "title": "Completely Different",
                    "release_date": "2024-01-01",
                },
                {
                    "id": 2,
                    "title": "Dune: Part Two",
                    "release_date": "2024-03-01",
                },
            ]
        }
        get.return_value = response

        movies = search_tmdb_movies("Dune", limit=1)

        self.assertEqual([movie.title for movie in movies], ["Dune: Part Two"])

    @patch.dict(os.environ, {"TMDB_READ_TOKEN": "test-token"})
    @patch("app.services.tmdb.httpx.get")
    def test_title_search_ranks_later_exact_match_before_limit(self, get):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {
            "results": [
                {"id": 11, "title": "Dune: Part Two", "release_date": "2024-03-01"},
                {"id": 12, "title": "Dune: Part One", "release_date": "2021-10-22"},
                {"id": 13, "title": "Dune", "release_date": "1984-12-14"},
            ]
        }
        get.return_value = response

        movies = search_tmdb_movies("Dune", limit=1)

        self.assertEqual([movie.title for movie in movies], ["Dune"])
        get.assert_called_once()

    def test_local_title_search_ranks_exact_title_before_subtitle(self):
        sequel = MovieDNA(
            title="Dune: Part Two", year=2024, country="USA",
            genres=["Science Fiction"], themes=[], dimensions={},
            summary="A sequel with the requested title as its prefix.",
        )
        exact = MovieDNA(
            title="Dune", year=2021, country="USA",
            genres=["Science Fiction"], themes=[], dimensions={},
            summary="The exact requested title.",
        )

        movies = search_local_movies("Dune", [sequel, exact], limit=2)

        self.assertEqual([movie.title for movie in movies], ["Dune", "Dune: Part Two"])

    @patch.dict(os.environ, {"TMDB_READ_TOKEN": "test-token"})
    @patch("app.services.tmdb.httpx.get")
    def test_title_search_prioritizes_exact_original_title(self, get):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {
            "results": [
                {
                    "id": 21,
                    "title": "The Quiet Sea: The Return",
                    "release_date": "2021-01-01",
                },
                {
                    "id": 22,
                    "title": "Ocean Story",
                    "original_title": "The Quiet Sea",
                    "release_date": "2020-01-01",
                },
            ]
        }
        get.return_value = response

        movies = search_tmdb_movies("The Quiet Sea", limit=1)

        self.assertEqual([movie.title for movie in movies], ["Ocean Story"])
        self.assertEqual(movies[0].source_id, "22")

    @patch.dict(os.environ, {"TMDB_READ_TOKEN": "test-token"})
    @patch("app.services.tmdb.httpx.get")
    def test_catalog_items_require_a_stable_profile_identity(self, get):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {
            "results": [
                {"title": "Missing ID"},
                {"id": 0, "title": "Invalid ID"},
                {"id": "123", "title": "String ID"},
                {"id": 4, "title": "   ", "original_title": ""},
                {"id": 5, "title": "   ", "original_title": "Stable Original Title"},
            ]
        }
        get.return_value = response

        movies = search_tmdb_movies("Stable Original Title", limit=1)

        self.assertEqual([movie.title for movie in movies], ["Stable Original Title"])
        self.assertEqual(movies[0].original_title, "Stable Original Title")
        self.assertEqual(movies[0].source_id, "5")


    @patch.dict(os.environ, {"TMDB_READ_TOKEN": "test-token"})
    @patch("app.services.tmdb.httpx.get")
    def test_discovery_filters_country_year_genres_and_exclusions(self, get):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {
            "results": [{
                "id": 101,
                "title": "Regional Thriller",
                "release_date": "2015-03-01",
                "genre_ids": [53],
                "origin_country": ["IN"],
            }]
        }
        get.return_value = response
        intent = SearchIntent(
            target_dimensions={},
            include_themes=["thriller", "mystery"],
            exclude_themes=["comedy"],
            preferred_countries=["India"],
            min_year=2010,
            max_year=2019,
        )

        movies = discover_tmdb_movies(intent)

        self.assertEqual([movie.title for movie in movies], ["Regional Thriller"])
        self.assertEqual(movies[0].country, "India")
        args, kwargs = get.call_args
        self.assertEqual(args[0], "https://api.themoviedb.org/3/discover/movie")
        self.assertEqual(kwargs["params"]["with_genres"], "53|9648")
        self.assertEqual(kwargs["params"]["without_genres"], "35")
        self.assertEqual(kwargs["params"]["with_origin_country"], "IN")
        self.assertEqual(kwargs["params"]["primary_release_date.gte"], "2010-01-01")
        self.assertEqual(kwargs["params"]["primary_release_date.lte"], "2019-12-31")
        self.assertEqual(kwargs["timeout"], 4.0)

    @patch.dict(os.environ, {"TMDB_READ_TOKEN": "test-token"})
    @patch("app.services.tmdb.httpx.get")
    def test_recent_discovery_requests_newest_releases_first(self, get):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {"results": []}
        get.return_value = response

        discover_tmdb_movies(SearchIntent(
            target_dimensions={},
            min_year=2022,
            max_year=2026,
            prefer_recent=True,
        ))

        self.assertEqual(
            get.call_args.kwargs["params"]["sort_by"],
            "primary_release_date.desc",
        )

    @patch.dict(os.environ, {"TMDB_READ_TOKEN": "test-token"})
    @patch("app.services.tmdb.httpx.get")
    def test_single_country_filter_labels_results_without_origin_metadata(self, get):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {
            "results": [{
                "id": 102,
                "title": "French Discovery",
                "release_date": "2024-03-01",
                "genre_ids": [18],
                "original_language": "en",
            }]
        }
        get.return_value = response

        movies = discover_tmdb_movies(SearchIntent(
            target_dimensions={},
            preferred_countries=["France"],
        ))

        self.assertEqual([movie.country for movie in movies], ["France"])

    @patch.dict(os.environ, {"TMDB_READ_TOKEN": "test-token"})
    @patch("app.services.tmdb.httpx.get")
    def test_explicit_origin_metadata_wins_over_country_filter_hint(self, get):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {
            "results": [{
                "id": 103,
                "title": "International Co-production",
                "release_date": "2024-04-01",
                "genre_ids": [18],
                "origin_country": ["DE"],
            }]
        }
        get.return_value = response

        movies = discover_tmdb_movies(SearchIntent(
            target_dimensions={},
            preferred_countries=["France"],
        ))

        self.assertEqual([movie.country for movie in movies], ["Germany"])

    @patch.dict(os.environ, {"TMDB_READ_TOKEN": "test-token"})
    @patch("app.services.tmdb.httpx.get")
    def test_country_filtered_coproductions_keep_a_requested_origin(self, get):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {
            "results": [{
                "id": 104,
                "title": "European Co-production",
                "release_date": "2024-05-01",
                "genre_ids": [18],
                "origin_country": ["DE", "IT", "FR"],
            }]
        }
        get.return_value = response

        for preferred_countries, expected_country in (
            (["France"], "France"),
            (["France", "Italy"], "France"),
            (["Italy", "France"], "Italy"),
        ):
            with self.subTest(preferred_countries=preferred_countries):
                movies = discover_tmdb_movies(SearchIntent(
                    target_dimensions={},
                    preferred_countries=preferred_countries,
                ))

                self.assertEqual(
                    [movie.country for movie in movies],
                    [expected_country],
                )

    @patch.dict(os.environ, {"TMDB_READ_TOKEN": "test-token"})
    @patch("app.services.tmdb.httpx.get")
    def test_discovery_excludes_any_requested_genre(self, get):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {"results": []}
        get.return_value = response

        discover_tmdb_movies(SearchIntent(
            target_dimensions={},
            exclude_themes=["horror", "comedy", "horror"],
        ))

        self.assertEqual(
            get.call_args.kwargs["params"]["without_genres"],
            "27|35",
        )

    @patch.dict(os.environ, {"TMDB_READ_TOKEN": "test-token"})
    @patch("app.services.tmdb.httpx.get")
    def test_discovery_filters_genres_missing_from_offline_catalog(self, get):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {"results": []}
        get.return_value = response

        discover_tmdb_movies(SearchIntent(
            target_dimensions={},
            include_themes=["documentary", "history", "music", "western"],
        ))

        self.assertEqual(
            get.call_args.kwargs["params"]["with_genres"],
            "99|36|10402|37",
        )

    @patch.dict(os.environ, {"TMDB_READ_TOKEN": "test-token"})
    @patch("app.services.tmdb.httpx.get")
    def test_discovery_maps_family_audience_to_family_genre(self, get):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {"results": []}
        get.return_value = response

        discover_tmdb_movies(SearchIntent(
            target_dimensions={},
            include_themes=["family friendly"],
            exclude_themes=["family friendly"],
        ))

        params = get.call_args.kwargs["params"]
        self.assertEqual(params["with_genres"], "10751")
        self.assertEqual(params["without_genres"], "10751")

    @patch.dict(os.environ, {"TMDB_READ_TOKEN": "test-token"})
    @patch("app.services.tmdb.httpx.get")
    def test_discovery_filters_newly_supported_countries(self, get):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {"results": []}
        get.return_value = response

        for country, country_code in (
            ("Argentina", "AR"),
            ("Australia", "AU"),
            ("Brazil", "BR"),
            ("Canada", "CA"),
            ("China", "CN"),
            ("France", "FR"),
            ("Germany", "DE"),
            ("Hong Kong", "HK"),
            ("Ireland", "IE"),
            ("Italy", "IT"),
            ("Mexico", "MX"),
            ("New Zealand", "NZ"),
            ("Nigeria", "NG"),
            ("Norway", "NO"),
            ("Poland", "PL"),
            ("South Africa", "ZA"),
            ("Spain", "ES"),
            ("Sweden", "SE"),
            ("Denmark", "DK"),
            ("Turkey", "TR"),
            ("United Kingdom", "GB"),
        ):
            with self.subTest(country=country):
                discover_tmdb_movies(SearchIntent(
                    target_dimensions={},
                    preferred_countries=[country],
                ))

                self.assertEqual(
                    get.call_args.kwargs["params"]["with_origin_country"],
                    country_code,
                )

    @patch.dict(os.environ, {"TMDB_READ_TOKEN": "test-token"})
    @patch("app.services.tmdb.httpx.get")
    def test_discovery_combines_multiple_preferred_countries(self, get):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {"results": []}
        get.return_value = response

        discover_tmdb_movies(SearchIntent(
            target_dimensions={},
            preferred_countries=["Canada", "Mexico", "Canada"],
        ))

        self.assertEqual(get.call_count, 1)
        self.assertEqual(
            get.call_args.kwargs["params"]["with_origin_country"],
            "CA|MX",
        )

    @patch.dict(os.environ, {"TMDB_READ_TOKEN": "test-token"})
    @patch("app.services.tmdb.httpx.get", side_effect=__import__("httpx").TimeoutException("slow"))
    def test_discovery_timeout_preserves_offline_fallback(self, _get):
        self.assertEqual(discover_tmdb_movies(SearchIntent(target_dimensions={})), [])

    @patch.dict(os.environ, {"TMDB_READ_TOKEN": "test-token"})
    @patch("app.services.tmdb.httpx.get")
    def test_discovery_preserves_movies_with_unknown_release_year(self, get):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {
            "results": [
                {
                    "id": 104,
                    "title": "Undated Discovery",
                    "genre_ids": [18],
                },
                {
                    "id": 105,
                    "title": "Malformed Date Discovery",
                    "genre_ids": [18],
                    "release_date": {"unexpected": "shape"},
                },
            ]
        }
        get.return_value = response

        movies = discover_tmdb_movies(
            SearchIntent(target_dimensions={}),
            limit=2,
        )

        self.assertEqual(
            [movie.title for movie in movies],
            ["Undated Discovery", "Malformed Date Discovery"],
        )
        self.assertEqual([movie.year for movie in movies], [0, 0])

    @patch.dict(os.environ, {"TMDB_READ_TOKEN": "test-token"})
    @patch("app.services.tmdb.httpx.get")
    def test_discovery_counts_only_movies_within_requested_years(self, get):
        get.return_value.json.return_value = {
            "results": [
                {"id": 10, "title": "Undated Movie"},
                {"id": 11, "title": "Old Movie", "release_date": "1999-01-01"},
                {"id": 12, "title": "Future Movie", "release_date": "2025-01-01"},
                {"id": 13, "title": "Matching Movie", "release_date": "2020-12-31"},
            ]
        }
        intent = SearchIntent(target_dimensions={}, min_year=2000, max_year=2020)

        movies = discover_tmdb_movies(intent, limit=1)

        self.assertEqual([movie.title for movie in movies], ["Matching Movie"])

    @patch.dict(os.environ, {"TMDB_READ_TOKEN": ""})
    @patch("app.services.tmdb.httpx.get")
    def test_discovery_requires_token(self, get):
        self.assertEqual(discover_tmdb_movies(SearchIntent(target_dimensions={})), [])
        get.assert_not_called()

    def test_overview_keywords_do_not_match_inside_unrelated_words(self):
        movie = _from_tmdb(
            {
                "id": 1,
                "title": "The Artisan",
                "genre_ids": [],
                "overview": "An award-winning artist designs gloves for a celebration.",
                "vote_average": 7.0,
                "release_date": "2026-01-01",
            }
        )

        self.assertEqual(movie.dimensions["action"], 30)
        self.assertEqual(movie.dimensions["romance"], 25)
        self.assertNotIn("war", movie.themes)
        self.assertNotIn("love", movie.themes)

    def test_whole_overview_keywords_still_shape_movie_dna(self):
        movie = _from_tmdb(
            {
                "id": 2,
                "title": "Home Front",
                "genre_ids": [],
                "overview": "A family faces survival during a war, confronts murder, and finds love.",
                "vote_average": 7.0,
                "release_date": "2026-01-01",
            }
        )

        self.assertEqual(movie.dimensions["emotional_intensity"], 62)
        self.assertEqual(movie.dimensions["pacing"], 60)
        self.assertEqual(movie.dimensions["action"], 40)
        self.assertEqual(movie.dimensions["romance"], 37)
        self.assertEqual(movie.dimensions["darkness"], 54)
        self.assertTrue({"family", "survival", "war", "murder", "love"} <= set(movie.themes))

    def test_survival_inflections_shape_generated_movie_dna_once(self):
        overviews = (
            "They struggle to survive against impossible odds.",
            "She survives alone in the wilderness.",
            "He survived a dangerous expedition.",
            "A family is surviving after the disaster.",
            "A survivor searches for safety.",
            "The survivors rebuild their community.",
            "A survival story in an unforgiving landscape.",
            "Survivors fight for survival and struggle to survive.",
        )

        for overview in overviews:
            with self.subTest(overview=overview):
                movie = _from_tmdb({
                    "id": 3,
                    "title": "Survival Test",
                    "genre_ids": [],
                    "overview": overview,
                    "vote_average": 7.0,
                    "release_date": "2026-01-01",
                })

                self.assertEqual(movie.dimensions["pacing"], 60)
                self.assertIn("survival", movie.themes)

    def test_origin_country_is_preserved_in_generated_profiles(self):
        cases = (
            ({"origin_country": ["US"], "original_language": "en"}, "USA"),
            (
                {"origin_country": ["GB", "US"], "original_language": "en"},
                "United Kingdom",
            ),
            ({"origin_country": ["IN"], "original_language": "en"}, "India"),
            ({"origin_country": ["NG"], "original_language": "en"}, "Nigeria"),
            ({"origin_country": ["NO"], "original_language": "no"}, "Norway"),
            ({"origin_country": ["SE"], "original_language": "sv"}, "Sweden"),
            ({"origin_country": ["DK"], "original_language": "da"}, "Denmark"),
            ({"origin_country": ["AR"], "original_language": "es"}, "Argentina"),
            ({"origin_country": ["IE"], "original_language": "en"}, "Ireland"),
            ({"origin_country": ["NZ"], "original_language": "en"}, "New Zealand"),
            ({"origin_country": ["PL"], "original_language": "pl"}, "Poland"),
            ({"origin_country": ["ZA"], "original_language": "en"}, "South Africa"),
            ({"origin_country": ["TR"], "original_language": "tr"}, "Turkey"),
            ({"origin_country": [], "original_language": "ja"}, "Japan"),
            ({"original_language": "ko"}, "South Korea"),
            (
                {"origin_country": ["ZZ"], "original_language": "en"},
                "International",
            ),
        )

        for metadata, expected_country in cases:
            with self.subTest(metadata=metadata):
                movie = _from_tmdb(
                    {
                        "id": 4,
                        "title": "Country Test",
                        "genre_ids": [18],
                        "overview": "A test movie.",
                        "vote_average": 7.0,
                        "release_date": "2026-01-01",
                        **metadata,
                    }
                )

                self.assertEqual(movie.country, expected_country)


if __name__ == "__main__":
    unittest.main()
