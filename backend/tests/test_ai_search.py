import os
import unittest
import unittest.mock
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from threading import Barrier, Event
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import app
from app.models import MovieDNA, SearchIntent
from app.services import ai_search


def _movie(title, year, genres=("Comedy",), summary="A plot."):
    return MovieDNA(title=title, year=year, country="USA", genres=list(genres), themes=[],
                    dimensions={"humor": 70}, summary=summary, source="tmdb", source_id=str(abs(hash(title)) % 10**6))


UNDERSTANDING = {
    "summary": "A light, funny heist with a charming crew.",
    "genres": ["Comedy", "Crime"], "exclude_genres": ["Horror"], "keywords": ["heist"],
    "min_year": None, "max_year": None,
    "traits": [{"name": "humor", "value": 80}, {"name": "darkness", "value": 25}, {"name": "bogus", "value": 5}],
    "mentioned_movies": [],
    "suggestions": [{"title": "Ocean's Eleven", "year": 2001}, {"title": "Logan Lucky", "year": 2017}],
}


class AiSearchTests(unittest.TestCase):
    def test_cached_last_year_search_updates_after_new_year(self):
        query = "movies from last year"

        def resolve_intent(query, _limit, catalog):
            return ai_search.parse_search_intent(query, list(catalog)), []

        with patch.object(ai_search, "_CACHE", OrderedDict()), \
             patch.object(ai_search, "date") as cache_date, \
             patch("app.services.ai.date", new=cache_date), \
             patch.object(ai_search.time, "monotonic", return_value=20), \
             patch.object(ai_search, "_ai_search", side_effect=resolve_intent) as search:
            cache_date.today.return_value = date(2026, 12, 31)
            first, _ = ai_search.ai_search(query, 5, [])
            repeated, _ = ai_search.ai_search(query, 5, [])
            self.assertEqual((first.min_year, first.max_year), (2025, 2025))
            self.assertEqual(first, repeated)
            search.assert_called_once()

            cache_date.today.return_value = date(2027, 1, 1)
            refreshed, _ = ai_search.ai_search(query, 5, [])
            self.assertEqual((refreshed.min_year, refreshed.max_year), (2026, 2026))
            self.assertEqual(search.call_count, 2)

    def test_refreshed_result_is_kept_ahead_of_older_entries(self):
        today = date(2026, 12, 31)
        result = (SearchIntent(target_dimensions={}), [])
        entries = OrderedDict([
            (("expired", 6, today), (10, result)),
            (("older", 6, today), (100, result)),
        ])
        with patch.object(ai_search, "_CACHE", entries), \
             patch.object(ai_search, "_CACHE_SIZE", 2), \
             patch.object(ai_search, "date") as cache_date, \
             patch.object(ai_search.time, "monotonic", return_value=20), \
             patch.object(ai_search, "_ai_search", return_value=result):
            cache_date.today.return_value = today
            ai_search.ai_search("expired", 6, [])
            ai_search.ai_search("new", 6, [])
        self.assertEqual(list(entries), [("expired", 6, today), ("new", 6, today)])

    def test_cold_searches_do_not_hold_the_cache_lock_during_upstream_work(self):
        both_running = Barrier(2, timeout=3)
        result = (SearchIntent(target_dimensions={}), [])

        def search(*_args):
            both_running.wait()
            return result

        with patch.object(ai_search, "_CACHE", OrderedDict()), \
             patch.object(ai_search, "_ai_search", side_effect=search), \
             ThreadPoolExecutor(max_workers=2) as workers:
            pending = [workers.submit(ai_search.ai_search, query, 6, []) for query in ("a", "b")]
            self.assertEqual([job.result(timeout=4) for job in pending], [result, result])

    def test_search_cache_distinguishes_us_pronoun_from_country(self):
        def resolve_intent(query, _limit, catalog):
            return ai_search.parse_search_intent(query, list(catalog)), []

        cases = (
            ("show us movies with plot twists", []),
            ("show US movies with plot twists", ["USA"]),
        )
        self.addCleanup(ai_search._CACHE.clear)
        for order in (cases, cases[::-1]):
            ai_search._CACHE.clear()
            with patch.object(ai_search, "_ai_search", side_effect=resolve_intent) as run:
                for query, countries in order:
                    intent, _ = ai_search.ai_search(query, 5, [])
                    self.assertEqual(intent.preferred_countries, countries)
                    replay, _ = ai_search.ai_search(query.replace(" movies", "   movies"), 5, [])
                    self.assertEqual(replay.preferred_countries, countries)
                self.assertEqual(run.call_count, 2)

    def _run(self, rerank_rows):
        responses = iter([UNDERSTANDING, rerank_rows])
        lookups = {"Ocean's Eleven": _movie("Ocean's Eleven", 2001), "Logan Lucky": _movie("Logan Lucky", 2017)}
        with patch("app.services.ai_search.generate_json", side_effect=lambda *a, **k: next(responses)), \
             patch("app.services.tmdb.lookup_movie", side_effect=lambda t, y=None: lookups.get(t)), \
             patch("app.services.tmdb.discover_tmdb_movies", return_value=[_movie("Horror Heist", 2020, ("Horror",))]), \
             patch("app.services.tmdb.with_tmdb_artwork", side_effect=lambda m: list(m)):
            ai_search._CACHE.clear()
            return ai_search.ai_search("funny heist with a fun crew", 5, [])

    def test_reranks_by_model_fit_and_drops_poor_fits(self):
        intent, results = self._run([
            {"id": 0, "fit": 93, "why": "Charming crew pulls off a slick casino job."},
            {"id": 1, "fit": 85, "why": "Goofy small-town heist."},
            {"id": 2, "fit": 20, "why": "Horror, not funny."},
        ])
        self.assertEqual([r.movie.title for r in results], ["Ocean's Eleven", "Logan Lucky"])
        self.assertEqual(results[0].why, "Charming crew pulls off a slick casino job.")
        self.assertEqual(intent.target_dimensions, {"humor": 80, "darkness": 25})
        self.assertIn("heist", intent.include_themes)

    def test_returns_none_when_rerank_fails(self):
        self.assertIsNone(self._run(None))

    def test_returns_none_when_every_rerank_score_is_below_minimum(self):
        self.assertIsNone(self._run([
            {"id": 0, "fit": ai_search.MIN_FIT - 1, "why": "Weak match."},
            {"id": 1, "fit": 10, "why": "Does not match the request."},
        ]))

    def test_rerank_accepts_a_single_row_object(self):
        candidate = _movie("Ocean's Eleven", 2001)
        with patch(
            "app.services.ai_search.generate_json",
            return_value={
                "id": 0,
                "fit": 93,
                "why": "Charming crew pulls off a slick casino job.",
            },
        ):
            scores = ai_search.rerank("funny heist with a fun crew", [candidate])

        self.assertEqual(
            scores,
            {0: (93, "Charming crew pulls off a slick casino job.")},
        )

    def test_rerank_rejects_boolean_ids_and_keeps_best_duplicate(self):
        candidates = [
            _movie("Ocean's Eleven", 2001),
            _movie("Logan Lucky", 2017),
        ]
        with patch(
            "app.services.ai_search.generate_json",
            return_value=[
                {"id": True, "fit": 99, "why": "Wrong candidate."},
                {"id": 0, "fit": 90, "why": {"unexpected": "object"}},
                {"id": 0, "fit": 20, "why": "Lower duplicate."},
                {"id": 1, "fit": 85, "why": "  Goofy small-town heist.  "},
            ],
        ):
            scores = ai_search.rerank("funny heist", candidates)

        self.assertEqual(
            scores,
            {
                0: (90, ""),
                1: (85, "Goofy small-town heist."),
            },
        )

    def test_blank_or_invalid_numbers_are_skipped_instead_of_crashing(self):
        understanding = {**UNDERSTANDING, "traits": [
            {"name": "humor", "value": 80},
            {"name": "darkness", "value": None},
            {"name": "mystery"},
            {"name": "action", "value": "high"},
            {"name": "pacing", "value": float("nan")},
            {"name": "romance", "value": 10**400},
            {"name": ["romance"], "value": 50},
        ]}
        self.assertEqual(ai_search._intent_from(understanding).target_dimensions, {"humor": 80})

        _, results = self._run([
            {"id": 0, "fit": float("nan"), "why": "Broken."},
            {"id": 0, "fit": 10**400, "why": "Not a usable score."},
            {"id": 1, "fit": 85, "why": "Goofy small-town heist."},
        ])
        self.assertEqual([r.movie.title for r in results], ["Logan Lucky"])

    def test_single_model_collection_values_are_not_split_into_characters(self):
        understanding = {
            **UNDERSTANDING,
            "genres": "Comedy",
            "exclude_genres": "Horror",
            "keywords": "heist",
            "traits": {"name": "humor", "value": 80},
            "mentioned_movies": "Titanic",
            "suggestions": {"title": "Ocean's Eleven", "year": 2001},
        }

        intent = ai_search._intent_from(understanding)

        self.assertEqual(intent.include_themes, ["comedy", "heist"])
        self.assertEqual(intent.exclude_themes, ["horror"])
        self.assertEqual(intent.reference_titles, ["Titanic"])
        self.assertEqual(intent.target_dimensions, {"humor": 80})

        candidate = _movie("Ocean's Eleven", 2001)
        with patch(
            "app.services.tmdb.lookup_movie", return_value=candidate
        ) as lookup, patch(
            "app.services.tmdb.discover_tmdb_movies", return_value=[]
        ):
            candidates = ai_search.gather(understanding, intent, [])

        lookup.assert_called_once_with("Ocean's Eleven", 2001)
        self.assertEqual(candidates, [candidate])

    def test_gather_filters_suggestions_before_applying_limit(self):
        understanding = {
            **UNDERSTANDING,
            "summary": {"unexpected": "object"},
            "suggestions": [
                *({"title": "   ", "year": 2000} for _ in range(20)),
                {"title": " Coco ", "year": True},
                {"title": "Coco", "year": True},
                {"title": "Logan Lucky", "year": 2017},
                {"title": ["Invalid"], "year": 2020},
            ],
        }
        movies = {
            "Coco": _movie("Coco", 2017),
            "Logan Lucky": _movie("Logan Lucky", 2017),
        }
        intent = ai_search._intent_from(understanding)

        with patch(
            "app.services.tmdb.lookup_movie",
            side_effect=lambda title, year=None: movies[title],
        ) as lookup, patch(
            "app.services.tmdb.discover_tmdb_movies", return_value=[]
        ):
            candidates = ai_search.gather(understanding, intent, [])

        self.assertEqual(intent.explanation, "")
        self.assertEqual(
            {(call.args[0], call.args[1]) for call in lookup.call_args_list},
            {("Coco", None), ("Logan Lucky", 2017)},
        )
        self.assertEqual(
            [movie.title for movie in candidates],
            ["Coco", "Logan Lucky"],
        )

    def test_gather_overlaps_discovery_with_suggestion_lookups(self):
        discovery_started = Event()
        candidate = _movie("Coco", 2017)

        def discover(*_args):
            discovery_started.set()
            return []

        def lookup(*_args):
            if not discovery_started.wait(timeout=1):
                raise AssertionError("discovery did not start before lookup completed")
            return candidate

        with patch(
            "app.services.tmdb.lookup_movie", side_effect=lookup
        ), patch(
            "app.services.tmdb.discover_tmdb_movies", side_effect=discover
        ):
            candidates = ai_search.gather(
                {**UNDERSTANDING, "suggestions": [{"title": "Coco", "year": 2017}]},
                ai_search._intent_from(UNDERSTANDING),
                [],
            )

        self.assertEqual(candidates, [candidate])

    def test_gather_keeps_other_candidates_when_one_lookup_fails(self):
        valid = _movie("Valid Suggestion", 2017)
        discovered = _movie("Discovered Movie", 2018)
        catalog_movie = _movie("Catalog Fallback", 2019)
        understanding = {
            **UNDERSTANDING,
            "suggestions": [
                {"title": "Broken Suggestion", "year": 2016},
                {"title": "Valid Suggestion", "year": 2017},
            ],
        }

        def lookup(title, _year=None):
            if title == "Broken Suggestion":
                raise RuntimeError("unexpected lookup failure")
            return valid

        with patch(
            "app.services.tmdb.lookup_movie", side_effect=lookup
        ), patch(
            "app.services.tmdb.discover_tmdb_movies", return_value=[discovered]
        ):
            candidates = ai_search.gather(
                understanding,
                ai_search._intent_from(understanding),
                [catalog_movie],
            )

        self.assertEqual(
            [movie.title for movie in candidates],
            ["Valid Suggestion", "Discovered Movie", "Catalog Fallback"],
        )

    def test_gather_keeps_other_candidates_when_discovery_fails(self):
        valid = _movie("Valid Suggestion", 2017)
        catalog_movie = _movie("Catalog Fallback", 2019)
        understanding = {
            **UNDERSTANDING,
            "suggestions": [
                {"title": "Valid Suggestion", "year": 2017},
            ],
        }

        with patch(
            "app.services.tmdb.lookup_movie", return_value=valid
        ), patch(
            "app.services.tmdb.discover_tmdb_movies",
            side_effect=RuntimeError("unexpected discovery failure"),
        ):
            candidates = ai_search.gather(
                understanding,
                ai_search._intent_from(understanding),
                [catalog_movie],
            )

        self.assertEqual(
            [movie.title for movie in candidates],
            ["Valid Suggestion", "Catalog Fallback"],
        )

    def test_gather_enforces_exclusions_and_release_bounds_before_reranking(self):
        understanding = {
            **UNDERSTANDING,
            "genres": [],
            "exclude_genres": ["Horror"],
            "keywords": [],
            "traits": [],
            "min_year": 2000,
            "max_year": 2020,
            "suggestions": [
                {"title": "Excluded Horror", "year": 2010},
                {"title": "Unknown Year", "year": 0},
                {"title": "Too Old", "year": 1999},
                {"title": "Too New", "year": 2021},
                {"title": "Valid Drama", "year": 2015},
            ],
        }
        movies = {
            "Excluded Horror": _movie("Excluded Horror", 2010, ("Horror",)),
            "Unknown Year": _movie("Unknown Year", 0, ("Drama",)),
            "Too Old": _movie("Too Old", 1999, ("Drama",)),
            "Too New": _movie("Too New", 2021, ("Drama",)),
            "Valid Drama": _movie("Valid Drama", 2015, ("Drama",)),
        }

        with patch(
            "app.services.tmdb.lookup_movie",
            side_effect=lambda title, year=None: movies[title],
        ), patch(
            "app.services.tmdb.discover_tmdb_movies",
            return_value=[movies["Excluded Horror"], movies["Valid Drama"]],
        ):
            candidates = ai_search.gather(
                understanding,
                ai_search._intent_from(understanding),
                [],
            )

        self.assertEqual([movie.title for movie in candidates], ["Valid Drama"])

    def test_ai_search_preserves_explicit_year_range_when_model_omits_it(self):
        candidate = _movie("Valid Drama", 2015, ("Drama",))
        with patch("app.services.ai_search.understand", return_value=UNDERSTANDING), patch(
            "app.services.ai_search.gather", return_value=[candidate]
        ) as gather, patch(
            "app.services.ai_search.rerank",
            return_value={0: (91, "Matches the requested era.")},
        ), patch(
            "app.services.tmdb.with_tmdb_artwork", side_effect=lambda movies: list(movies)
        ):
            intent, _ = ai_search._ai_search(
                "no horror movies from 2000 to 2020",
                1,
                [],
            )

        self.assertEqual((intent.min_year, intent.max_year), (2000, 2020))
        gathered_intent = gather.call_args.args[1]
        self.assertEqual(
            (gathered_intent.min_year, gathered_intent.max_year),
            (2000, 2020),
        )

    def test_explicit_one_sided_year_bounds_override_model_conflicts(self):
        cases = [
            ("movies after 2020", None, 2020, (2021, None)),
            ("movies before 2000", 2000, None, (None, 1999)),
        ]

        for query, model_min, model_max, expected in cases:
            with self.subTest(query=query):
                understanding = {
                    **UNDERSTANDING,
                    "min_year": model_min,
                    "max_year": model_max,
                }
                explicit = ai_search.parse_search_intent(query, [])

                intent = ai_search._intent_from(understanding, explicit)

                self.assertEqual((intent.min_year, intent.max_year), expected)

    def test_invalid_model_only_year_range_is_discarded(self):
        understanding = {
            **UNDERSTANDING,
            "min_year": 2020,
            "max_year": 2010,
        }

        intent = ai_search._intent_from(understanding)

        self.assertEqual((intent.min_year, intent.max_year), (None, None))

    def test_impossible_explicit_year_range_never_calls_the_model(self):
        query = "comedies after 2020 and before 2000"
        explicit = ai_search.parse_search_intent(query, [])
        intent = ai_search._intent_from(UNDERSTANDING, explicit)
        self.assertEqual((intent.min_year, intent.max_year), (2021, 1999))

        with patch("app.services.ai_search.understand") as understand:
            self.assertIsNone(ai_search._ai_search(query, 5, []))
        understand.assert_not_called()

    def test_ai_search_preserves_deterministic_exclusions(self):
        understanding = {
            **UNDERSTANDING,
            "exclude_genres": [],
            "mentioned_movies": [],
        }
        catalog = [_movie("Blocked Title", 2015, ("Drama",))]
        explicit = ai_search.parse_search_intent(
            "no Indian horror movies and not Blocked Title",
            catalog,
        )

        intent = ai_search._intent_from(understanding, explicit)

        self.assertIn("horror", intent.exclude_themes)
        self.assertEqual(intent.excluded_countries, ["India"])
        self.assertEqual(intent.excluded_titles, ["Blocked Title"])

    def test_ai_search_preserves_deterministic_positive_preferences(self):
        understanding = {
            **UNDERSTANDING,
            "genres": [],
            "keywords": [],
            "traits": [],
        }
        explicit = ai_search.parse_search_intent(
            "recent movies, dark funny French comedies",
            [],
        )

        intent = ai_search._intent_from(understanding, explicit)

        self.assertEqual(intent.include_themes, ["comedy"])
        self.assertEqual(intent.preferred_countries, ["France"])
        self.assertEqual(intent.target_dimensions, explicit.target_dimensions)
        self.assertTrue(intent.prefer_recent)
        self.assertEqual(
            (intent.min_year, intent.max_year),
            (explicit.min_year, explicit.max_year),
        )

    def test_model_theme_lists_cannot_crowd_out_explicit_hard_constraints(self):
        explicit = SearchIntent(
            target_dimensions={}, include_themes=["family friendly"], exclude_themes=["horror"],
        )
        understanding = {
            **UNDERSTANDING,
            "keywords": [f"model theme {i}" for i in range(10)],
            "exclude_genres": [f"model exclusion {i}" for i in range(8)],
        }

        intent = ai_search._intent_from(understanding, explicit)

        self.assertIn("family friendly", intent.include_themes)
        self.assertIn("horror", intent.exclude_themes)
        self.assertFalse(ai_search.matches_hard_constraints(_movie("Spooky", 2020, ("Family", "Horror")), intent))
        self.assertFalse(ai_search.matches_hard_constraints(_movie("Quiet Drama", 2020, ("Drama",)), intent))

    def test_explicit_reference_titles_survive_model_limits_and_unicode(self):
        understanding = {
            **UNDERSTANDING,
            "mentioned_movies": [f"Model Title {i}" for i in range(6)],
        }
        for title in ("Interstellar", "東京物語"):
            with self.subTest(title=title):
                movie = _movie(title, 2014)
                explicit = ai_search.parse_search_intent(f"movies like {title}", [movie])
                self.assertEqual(explicit.reference_titles, [title])

                intent = ai_search._intent_from(understanding, explicit)

                self.assertEqual(intent.reference_titles[0], title)
                self.assertEqual(len(intent.reference_titles), 6)
                self.assertFalse(ai_search.matches_hard_constraints(movie, intent))

    def test_deterministic_genre_request_overrides_model_exclusion(self):
        understanding = {
            **UNDERSTANDING,
            "genres": [],
            "exclude_genres": ["Comedy", "Horror"],
            "keywords": [],
            "traits": [],
            "mentioned_movies": [],
        }
        explicit = ai_search.parse_search_intent(
            "comedy with few laughs",
            [],
        )

        intent = ai_search._intent_from(understanding, explicit)

        self.assertEqual(intent.include_themes, ["comedy"])
        self.assertEqual(intent.exclude_themes, ["horror"])
        self.assertEqual(intent.target_dimensions["humor"], 30)

    def test_deterministic_exclusions_override_model_conflicts(self):
        understanding = {
            **UNDERSTANDING,
            "genres": ["Horror"],
            "exclude_genres": [],
            "keywords": ["scary"],
            "traits": [
                {"name": "darkness", "value": 90},
                {"name": "humor", "value": 5},
                {"name": "pacing", "value": 60},
            ],
            "mentioned_movies": ["Titanic"],
        }
        explicit = ai_search.parse_search_intent(
            "funny but not scary and not Titanic",
            [_movie("Titanic", 1997, ("Drama",))],
        )

        intent = ai_search._intent_from(understanding, explicit)

        self.assertEqual(intent.include_themes, [])
        self.assertEqual(intent.exclude_themes, ["horror"])
        self.assertEqual(intent.reference_titles, [])
        self.assertEqual(intent.excluded_titles, ["Titanic"])
        self.assertEqual(intent.target_dimensions["darkness"], 10)
        self.assertEqual(intent.target_dimensions["humor"], 75)
        self.assertEqual(intent.target_dimensions["pacing"], 60)

    def test_gather_enforces_country_and_title_exclusions(self):
        understanding = {
            **UNDERSTANDING,
            "genres": [],
            "exclude_genres": [],
            "keywords": [],
            "traits": [],
            "suggestions": [
                {"title": "Excluded Country", "year": 2015},
                {"title": "Blocked Title", "year": 2015},
                {"title": "Allowed Drama", "year": 2015},
            ],
        }
        movies = {
            "Excluded Country": _movie("Excluded Country", 2015, ("Drama",)),
            "Blocked Title": _movie("Blocked Title", 2015, ("Drama",)),
            "Allowed Drama": _movie("Allowed Drama", 2015, ("Drama",)),
        }
        movies["Excluded Country"] = movies["Excluded Country"].model_copy(
            update={"country": "India"}
        )
        intent = ai_search._intent_from(understanding).model_copy(
            update={
                "excluded_countries": ["India"],
                "excluded_titles": ["Blocked Title"],
            }
        )

        with patch(
            "app.services.tmdb.lookup_movie",
            side_effect=lambda title, year=None: movies[title],
        ), patch("app.services.tmdb.discover_tmdb_movies", return_value=[]):
            candidates = ai_search.gather(understanding, intent, [])

        self.assertEqual([movie.title for movie in candidates], ["Allowed Drama"])

    def test_search_endpoint_uses_ai_when_enabled_and_falls_back(self):
        client = TestClient(app)
        fake = (ai_search._intent_from(UNDERSTANDING), [])
        with patch("app.main.llm_enabled", return_value=True), \
             patch("app.main.tmdb_is_configured", return_value=True), \
             patch("app.main.ai_search", return_value=fake):
            body = client.post("/api/search", json={"query": "a funny heist movie", "mode": "vibe"}).json()
        self.assertEqual(body["ai_provider"], "gemini+tmdb")
        with patch("app.main.llm_enabled", return_value=True), \
             patch("app.main.tmdb_is_configured", return_value=False):
            body = client.post("/api/search", json={"query": "a funny heist movie", "mode": "vibe"}).json()
        self.assertNotEqual(body["ai_provider"], "gemini+tmdb")


class LlmClientTests(unittest.TestCase):
    def test_disabled_without_key(self):
        from app.services import llm
        with patch.dict(os.environ, {"GEMINI_API_KEY": ""}):
            self.assertFalse(llm.llm_enabled())
            self.assertIsNone(llm.generate_json("x", {"type": "OBJECT"}))


if __name__ == "__main__":
    unittest.main()


class LlmFallbackTests(unittest.TestCase):
    def test_fallback_requests_share_one_timeout_budget(self):
        from app.services import llm

        unavailable = unittest.mock.MagicMock(status_code=429)
        with patch.dict(os.environ, {"GEMINI_API_KEY": "k", "GEMINI_MODEL": ""}), \
             patch.object(llm, "monotonic", side_effect=[0.0, 0.0, 7.0, 12.0]), \
             patch.object(llm, "_post", return_value=unavailable) as post:
            self.assertIsNone(llm.generate_json("x", {"type": "OBJECT"}, timeout=12.0))

        self.assertEqual([call.args[-1] for call in post.call_args_list], [12.0, 5.0])

    def test_thinking_compatibility_retry_also_uses_remaining_time(self):
        from app.services import llm

        incompatible = unittest.mock.MagicMock(status_code=400, text="Unsupported thinking config")
        ok = unittest.mock.MagicMock(status_code=200)
        ok.json.return_value = {"candidates": [{"content": {"parts": [{"text": "{}"}]}}]}
        with patch.dict(os.environ, {"GEMINI_API_KEY": "k", "GEMINI_MODEL": ""}), \
             patch.object(llm, "monotonic", side_effect=[0.0, 0.0, 9.0]), \
             patch.object(llm, "_post", side_effect=[incompatible, ok]) as post:
            self.assertEqual(llm.generate_json("x", {"type": "OBJECT"}), {})

        self.assertEqual([call.args[-1] for call in post.call_args_list], [12.0, 3.0])

    def test_configured_default_model_is_not_retried_twice(self):
        from app.services import llm

        missing = unittest.mock.MagicMock(status_code=404, text="not found")
        ok = unittest.mock.MagicMock(status_code=200, text="")
        ok.json.return_value = {
            "candidates": [{"content": {"parts": [{"text": '{"a": 1}'}]}}]
        }

        with patch.dict(
            os.environ,
            {
                "GEMINI_API_KEY": "k",
                "GEMINI_MODEL": llm.DEFAULT_MODELS[0],
            },
        ), patch(
            "app.services.llm.httpx.post", side_effect=[missing, ok]
        ) as post:
            self.assertEqual(
                llm.generate_json("x", {"type": "OBJECT"}),
                {"a": 1},
            )

        called_models = [
            call.args[0].split("/models/", 1)[1].split(":", 1)[0]
            for call in post.call_args_list
        ]
        self.assertEqual(called_models, list(llm.DEFAULT_MODELS[:2]))

    def test_moves_to_next_model_on_malformed_success_response(self):
        from app.services import llm

        malformed = unittest.mock.MagicMock(status_code=200, text="")
        malformed.json.return_value = {"candidates": []}
        ok = unittest.mock.MagicMock(status_code=200, text="")
        ok.json.return_value = {
            "candidates": [{"content": {"parts": [{"text": '{"a": 1}'}]}}]
        }

        with patch.dict(
            os.environ, {"GEMINI_API_KEY": "k", "GEMINI_MODEL": ""}
        ), patch(
            "app.services.llm.httpx.post", side_effect=[malformed, ok]
        ) as post:
            self.assertEqual(
                llm.generate_json("x", {"type": "OBJECT"}),
                {"a": 1},
            )

        self.assertEqual(post.call_count, 2)

    def test_moves_to_next_model_on_404_and_timeout(self):
        import httpx
        from app.services import llm

        ok = unittest.mock.MagicMock(status_code=200, text="")
        ok.json.return_value = {"candidates": [{"content": {"parts": [{"text": '{"a": 1}'}]}}]}
        missing = unittest.mock.MagicMock(status_code=404, text="not found")
        calls = iter([missing, httpx.ReadTimeout("slow"), ok])

        def fake_post(*args, **kwargs):
            result = next(calls)
            if isinstance(result, Exception):
                raise result
            return result

        with patch.dict(os.environ, {"GEMINI_API_KEY": "k", "GEMINI_MODEL": ""}), \
             patch("app.services.llm.httpx.post", side_effect=fake_post) as post:
            self.assertEqual(llm.generate_json("x", {"type": "OBJECT"}), {"a": 1})
        self.assertEqual(post.call_count, 3)


class FastPathTests(unittest.TestCase):
    def test_recent_recommendations_skip_future_picks_and_long_list_extras(self):
        releases = {
            "Upcoming pick": "2027-03-12",
            "Released today": "2027-02-15",
            "Released yesterday": "2027-02-14",
            "January release": "2027-01-30",
            "Upcoming extra": "2027-04-02",
            "Released extra": "2027-01-09",
        }
        understanding = {
            **UNDERSTANDING,
            "suggestions": [
                {"title": title, "year": 2027, "fit": 99 - i, "why": "Funny ensemble."}
                for i, title in enumerate(list(releases)[:4])
            ],
            "more_titles": ["Upcoming extra (2027)", "Released extra (2027)"],
        }
        movies = {
            title: ai_search.tmdb._from_tmdb({
                "id": i, "title": title, "release_date": release,
                "genre_ids": [35], "poster_path": "/poster.jpg",
            })
            for i, (title, release) in enumerate(releases.items(), start=1)
        }

        with patch("app.services.ai.date") as parser_date, \
             patch("app.services.scoring.date") as scoring_date, \
             patch.object(ai_search, "understand", return_value=understanding), \
             patch.object(ai_search.tmdb, "lookup_movie", side_effect=lambda title, _year: movies[title]), \
             patch.object(ai_search.tmdb, "discover_tmdb_pool", return_value=([], True)), \
             patch.object(ai_search.tmdb, "topup_tiers", return_value=[]):
            parser_date.today.return_value = scoring_date.today.return_value = date(2027, 2, 15)
            intent, rows = ai_search._ai_search("recent movies, comedies", 50, [])
            _, year_only = ai_search._ai_search("comedies from 2027", 50, [])

        self.assertTrue(intent.prefer_recent)
        self.assertEqual([row.movie.title for row in rows], [
            "Released today", "Released yesterday", "January release", "Released extra",
        ])
        self.assertNotIn("release_date", rows[0].movie.model_dump())
        self.assertIn("Upcoming pick", [row.movie.title for row in year_only])

    def _understanding(self, n, fit=90):
        return {
            "summary": "Cozy comfort movies.", "genres": ["Drama"], "keywords": [],
            "traits": [{"name": "humor", "value": 60}], "mentioned_movies": [],
            "suggestions": [{"title": f"Movie {i}", "year": 2000 + i, "fit": fit - i, "why": f"Reason {i}."} for i in range(n)],
        }

    def _run(self, understanding):
        ai_search._CACHE.clear()
        calls = []

        def fake_generate(*args, **kwargs):
            calls.append(args[0])
            return understanding if len(calls) == 1 else None

        with patch("app.services.ai_search.generate_json", side_effect=fake_generate), \
             patch("app.services.tmdb.lookup_movie", side_effect=lambda t, y=None: _movie(t, y, ("Drama",))), \
             patch("app.services.tmdb.discover_tmdb_movies", return_value=[]), \
             patch("app.services.tmdb.with_tmdb_artwork", side_effect=lambda m: list(m)):
            result = ai_search.ai_search("cozy rainy day movie", 10, [])
        return result, calls

    def test_uses_one_model_call_when_picks_are_scored(self):
        result, calls = self._run(self._understanding(12))
        self.assertEqual(len(calls), 1)
        _, results = result
        self.assertEqual(len(results), 10)
        self.assertEqual(results[0].movie.title, "Movie 0")
        self.assertEqual(results[0].why, "Reason 0.")
        self.assertEqual([r.score for r in results], sorted([r.score for r in results], reverse=True))

    def test_falls_back_to_rerank_when_too_few_picks(self):
        _, calls = self._run(self._understanding(4))
        self.assertEqual(len(calls), 2)

    def test_drops_low_fit_picks_then_falls_back(self):
        _, calls = self._run(self._understanding(12, fit=40))
        self.assertEqual(len(calls), 2)

    def test_fallback_reuses_lookup_attempts_only_within_the_current_search(self):
        understanding = self._understanding(8)
        understanding["suggestions"].append({"title": "Unscored", "year": 2010})
        confirmed = _movie("Movie 0", 2000)
        unscored = _movie("Unscored", 2010)
        discovered = _movie("Discovery", 2020)
        expected_calls = [
            (item["title"], item["year"]) for item in understanding["suggestions"]
        ]

        with patch.object(ai_search, "understand", return_value=understanding), \
             patch("app.services.tmdb.lookup_movie", side_effect=lambda title, _year: {
                 confirmed.title: confirmed, unscored.title: unscored,
             }.get(title)) as lookup, \
             patch("app.services.tmdb.discover_tmdb_movies", return_value=[discovered]), \
             patch.object(ai_search, "rerank", return_value={2: (95, "Discovery match.")}) as rerank, \
             patch("app.services.tmdb.with_tmdb_artwork", side_effect=list):
            for query in ("comfort movies", "cozy films"):
                with self.subTest(query=query):
                    lookup.reset_mock()
                    rerank.reset_mock()
                    _, rows = ai_search._ai_search(query, 6, [])
                    self.assertCountEqual([call.args for call in lookup.call_args_list], expected_calls)
                    rerank.assert_called_once_with(query, [confirmed, unscored, discovered])
                    self.assertEqual([row.movie for row in rows], [discovered])

    def test_fast_path_uses_the_score_and_reason_for_each_remake(self):
        understanding = self._understanding(8)
        understanding["suggestions"][:2] = [
            {"title": "Suspiria", "year": 1977, "fit": 96, "why": "Vivid classic."},
            {"title": "Suspiria", "year": 2018, "fit": 91, "why": "Brooding remake."},
        ]

        result, calls = self._run(understanding)
        self.assertEqual(len(calls), 1)
        _, rows = result
        self.assertEqual(
            [(row.movie.year, row.score, row.why) for row in rows[:2]],
            [(1977, 96, "Vivid classic."), (2018, 91, "Brooding remake.")],
        )

    def test_fast_path_keeps_suggestions_with_non_latin_titles(self):
        understanding = self._understanding(8)
        understanding["suggestions"][0]["title"] = "東京物語"

        result, calls = self._run(understanding)
        self.assertEqual(len(calls), 1)
        self.assertEqual(result[1][0].movie.title, "東京物語")

    def test_fast_path_uses_only_confirmed_preferred_countries(self):
        understanding = self._understanding(8)
        intent = SearchIntent(target_dimensions={}, preferred_countries=["France"])

        def lookup(title, year):
            country = "France" if title in {"Movie 6", "Movie 7"} else "USA"
            return _movie(title, year).model_copy(update={"country": country})

        with patch("app.services.tmdb.lookup_movie", side_effect=lookup):
            rows = ai_search.fast_results(understanding, intent, 2)
            self.assertIsNone(ai_search.fast_results(understanding, intent, 3))

        self.assertEqual([movie.title for movie, _, _ in rows], ["Movie 6", "Movie 7"])

    def test_country_search_uses_discovery_when_model_picks_miss_the_country(self):
        understanding = self._understanding(8)
        selected = _movie("French Discovery", 2020).model_copy(update={
            "country": "France", "original_language": "fr",
        })

        def lookup(title, year):
            return _movie(title, year).model_copy(update={
                "country": "Canada", "original_language": "fr",
            })

        with patch.object(ai_search, "understand", return_value=understanding), \
             patch("app.services.tmdb.lookup_movie", side_effect=lookup), \
             patch("app.services.tmdb.discover_tmdb_movies", return_value=[selected]) as discover, \
             patch.object(ai_search, "rerank", return_value={0: (95, "French drama.")}) as rerank, \
             patch("app.services.tmdb.with_tmdb_artwork", side_effect=list):
            intent, results = ai_search._ai_search("French movies", 5, [])

        discover.assert_called_once()
        rerank.assert_called_once_with("French movies", [selected])
        self.assertEqual(intent.preferred_countries, ["France"])
        self.assertEqual([row.movie for row in results], [selected])
