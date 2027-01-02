"""Named languages, quality floors, top-ups, Gemini fallbacks and speed."""
import os
import random
import time
import unittest
from datetime import date
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from app.data.movies import MOVIES
from app.main import app
from app.models import MovieDNA, SearchIntent
from app.services import ai_search, llm, tmdb
from app.services.ai import parse_search_intent
from app.services.expand import fill_results
from app.services.scoring import confidence_penalty, matches_hard_constraints, rank_movies


def _item(number, **overrides):
    return {
        "id": number, "title": f"Film {number}", "release_date": "2005-05-04",
        "poster_path": f"/{number}.jpg", "genre_ids": [18, 10751], "vote_count": 900,
        "vote_average": 7.0, "overview": "A family drama.", "adult": False,
        "original_language": "en", **overrides,
    }


def _movie(number, **overrides):
    return tmdb._from_tmdb(_item(number, **overrides))


def _response(results):
    response = MagicMock()
    response.json.return_value = {"results": results}
    return response


class Base(unittest.TestCase):
    def setUp(self):
        for clear in (
            ai_search._CACHE.clear, tmdb._PAGE_CACHE.clear,
            tmdb._keyword_id.cache_clear, tmdb.similar_movies.cache_clear,
        ):
            clear()
            self.addCleanup(clear)
        self.start(patch.dict(os.environ, {"TMDB_READ_TOKEN": "t", "GEMINI_API_KEY": ""}))
        self.client = TestClient(app)

    def start(self, patcher):
        patcher.start()
        self.addCleanup(patcher.stop)


class LanguageTests(Base):
    def test_words_become_language_codes(self):
        for query, codes in (
            ("feel-good Telugu family drama", ["te"]),
            ("a Tollywood action film", ["te"]),
            ("Kollywood gangster movie", ["ta"]),
            ("Mollywood thriller", ["ml"]),
            ("Sandalwood crime", ["kn"]),
            ("Bollywood romance", ["hi"]),
            ("Korean revenge thriller", ["ko"]),
            ("cozy anime", ["ja"]),
            ("Spanish horror", ["es"]),
            ("French comedy", ["fr"]),
            ("south indian movie", ["ta", "te", "ml", "kn"]),
            ("something like The French Dispatch", []),
            ("a heist movie", []),
        ):
            with self.subTest(query=query):
                self.assertEqual(parse_search_intent(query, MOVIES).languages, codes)

    def test_ruling_out_hindi_keeps_other_indian_films(self):
        intent = parse_search_intent("south indian thriller, not Hindi", MOVIES)
        self.assertEqual(intent.excluded_countries, [])
        self.assertEqual(intent.preferred_countries, ["India"])

    def test_named_language_is_a_hard_filter(self):
        intent = SearchIntent(target_dimensions={}, languages=["te"])
        self.assertTrue(matches_hard_constraints(_movie(1, original_language="te"), intent))
        self.assertFalse(matches_hard_constraints(_movie(2, original_language="hi"), intent))
        self.assertFalse(matches_hard_constraints(_movie(3, original_language=None), intent))

    def test_discovery_validates_language_before_counting_candidates(self):
        intent = SearchIntent(target_dimensions={}, languages=["te"])
        rows = [
            _item(1, original_language=None),
            _item(2, original_language="hi"),
            _item(3, original_language="te"),
        ]
        with patch("app.services.tmdb.httpx.get", return_value=_response(rows)):
            short = tmdb.discover_tmdb_movies(intent, limit=1)
        self.assertEqual([movie.source_id for movie in short], ["3"])

        with patch("app.services.tmdb._discover_page", return_value=rows):
            long, _ = tmdb.discover_tmdb_pool(intent)
            topup = next(tmdb.topup_tiers(intent))
        self.assertEqual([movie.source_id for movie, _ in long], ["3"])
        self.assertEqual({movie.source_id for movie in topup}, {"3"})

    def test_ai_intent_carries_the_language(self):
        explicit = parse_search_intent("Malayalam thriller", MOVIES)
        self.assertEqual(ai_search._intent_from({}, explicit).languages, ["ml"])

    def test_indian_language_exclusions_are_not_country_exclusions(self):
        for query, wanted, blocked, countries in (
            ("South Indian thriller without Tamil", ["te", "ml", "kn"], ["ta"], ["India"]),
            ("thrillers without Hindi or Tamil", [], ["ta", "hi"], []),
            ("Telugu films, not Hindi", ["te"], ["hi"], ["India"]),
        ):
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)
                self.assertEqual(intent.languages, wanted)
                self.assertEqual(intent.excluded_languages, blocked)
                self.assertEqual(intent.preferred_countries, countries)
                self.assertEqual(intent.excluded_countries, [])
                merged = ai_search._intent_from({}, intent)
                self.assertEqual(merged.excluded_languages, blocked)
                for code in blocked:
                    self.assertFalse(matches_hard_constraints(_movie(1, original_language=code), merged))
                self.assertTrue(matches_hard_constraints(_movie(2, original_language="te"), merged))

    def test_search_drops_excluded_languages_and_keeps_verified_matches(self):
        movies = [
            _movie(1, original_language="hi"),
            _movie(2, original_language=None),
            _movie(3, original_language="te"),
        ]
        with patch("app.main._discover", return_value=(movies, [])), \
             patch("app.main.with_tmdb_artwork", side_effect=list):
            response = self.client.post("/api/search", json={
                "query": "dramas without Hindi",
            })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [row["movie"]["source_id"] for row in response.json()["results"]], ["3"],
        )

    def test_rule_search_returns_only_the_named_language(self):
        def page(params):
            start = params["page"] * 100 + ("with_genres" in params) * 1000
            return [
                _item(start + i, original_language="te" if i % 2 else "hi")
                for i in range(20)
            ]

        def http(url, **kwargs):
            self.assertEqual(kwargs["params"]["with_original_language"], "te")
            self.assertEqual(kwargs["params"]["vote_count.gte"], 40)
            return _response(page(kwargs["params"]))

        with patch("app.services.tmdb.httpx.get", side_effect=http), \
             patch("app.services.tmdb._tmdb_get", side_effect=lambda path, params=None: (
                 {"results": page(params)} if path == "/discover/movie" else {"results": []}
             )), patch("app.main.with_tmdb_artwork", side_effect=list):
            for limit in (20, 60):
                results = self.client.post("/api/search", json={
                    "query": "feel-good Telugu family drama", "mode": "vibe", "limit": limit,
                }).json()["results"]
                self.assertTrue(results)
                self.assertTrue(all(r["movie"]["source"] == "tmdb" for r in results))
                self.assertTrue(all(int(r["movie"]["source_id"]) % 2 for r in results))
                self.assertNotIn("original_language", results[0]["movie"])
                self.assertNotIn("vote_count", results[0]["movie"])


class GenreRecencyTests(unittest.TestCase):
    def test_recency_keeps_language_and_country_filters(self):
        cases = (
            ("new Tamil movies", ["ta"], ["India"], (2023, 2027), True),
            ("latest Korean thrillers", ["ko"], ["South Korea"], (2023, 2027), True),
            ("new South Indian action films", ["ta", "te", "ml", "kn"], ["India"], (2023, 2027), True),
            ("no recent French comedies", ["fr"], ["France"], (None, 2022), False),
            ("latest New Zealand documentaries", [], ["New Zealand"], (2023, 2027), True),
            ("New Zealand documentaries", [], ["New Zealand"], (None, None), False),
        )
        with patch("app.services.ai.date") as clock:
            clock.today.return_value = date(2027, 2, 15)
            for query, languages, countries, bounds, recent in cases:
                with self.subTest(query=query):
                    intent = parse_search_intent(query, MOVIES)
                    self.assertEqual(intent.languages, languages)
                    self.assertEqual(intent.preferred_countries, countries)
                    self.assertEqual((intent.min_year, intent.max_year), bounds)
                    self.assertEqual(intent.prefer_recent, recent)

    def test_genre_phrases_request_recent_or_older_releases(self):
        cases = (
            ("recent comedies", "comedy", (2023, 2027), True),
            ("latest documentaries", "documentary", (2023, 2027), True),
            ("new sci-fi films", "science fiction", (2023, 2027), True),
            ("no recent thrillers", "thriller", (None, 2022), False),
        )
        with patch("app.services.ai.date") as clock:
            clock.today.return_value = date(2027, 2, 15)
            for query, genre, bounds, recent in cases:
                with self.subTest(query=query):
                    intent = parse_search_intent(query, MOVIES)
                    self.assertIn(genre, intent.include_themes)
                    self.assertEqual((intent.min_year, intent.max_year), bounds)
                    self.assertEqual(intent.prefer_recent, recent)

    def test_new_in_story_description_does_not_request_new_releases(self):
        for query in ("movies about new sci-fi technology", "films about recent comedy shows"):
            with self.subTest(query=query):
                intent = parse_search_intent(query, MOVIES)
                self.assertFalse(intent.prefer_recent)
                self.assertIsNone(intent.min_year)
                self.assertIsNone(intent.max_year)


class QualityFloorTests(Base):
    def test_recent_requests_still_need_votes(self):
        for query, floor in (("new movies", 150), ("new Tamil movies", 40)):
            with self.subTest(query=query), \
                 patch("app.services.tmdb.httpx.get", return_value=_response([])) as get:
                tmdb.discover_tmdb_movies(parse_search_intent(query, MOVIES))
                self.assertEqual(get.call_args.kwargs["params"]["vote_count.gte"], floor)

    def test_long_recent_discovery_and_topups_keep_today_and_the_recent_vote_floor(self):
        today = date(2026, 5, 15)
        releases = [
            _item(1, release_date="2026-05-14", vote_count=160),
            _item(2, release_date="2026-05-16", vote_count=350),
        ]

        def discover(params):
            return [
                movie for movie in releases
                if movie["release_date"] <= params["primary_release_date.lte"]
                and movie["vote_count"] >= params["vote_count.gte"]
            ]

        intent = SearchIntent(target_dimensions={}, prefer_recent=True, max_year=2026)
        with patch("app.services.tmdb.date", wraps=date) as calendar, \
             patch("app.services.tmdb._discover_page", side_effect=discover) as page:
            calendar.today.return_value = today
            found, complete = tmdb.discover_tmdb_pool(intent)
            self.assertTrue(complete)
            self.assertEqual([movie.source_id for movie, _ in found], ["1"])
            topups = list(tmdb.topup_tiers(intent))
            self.assertEqual({movie.source_id for tier in topups for movie in tier}, {"1"})
            self.assertTrue(all(
                call.args[0]["primary_release_date.lte"] == today.isoformat()
                and call.args[0]["vote_count.gte"] == 150
                for call in page.call_args_list
            ))

    def test_a_barely_rated_new_release_ranks_below_a_well_known_film(self):
        this_year = time.gmtime().tm_year
        new = _movie(1, vote_count=500, release_date=f"{this_year}-01-02")
        classic = _movie(2, vote_count=20000)
        intent = SearchIntent(target_dimensions={}, include_themes=["drama"])
        self.assertEqual([m.source_id for m, _ in rank_movies([new, classic], intent)], ["2", "1"])

    def test_indian_films_are_judged_on_their_own_scale(self):
        intent = SearchIntent(target_dimensions={})
        self.assertEqual(confidence_penalty(_movie(1, original_language="ml", vote_count=250), intent), 0)
        self.assertGreater(confidence_penalty(_movie(2, vote_count=250), intent), 0)


class TopUpTests(Base):
    INTENT = SearchIntent(target_dimensions={}, include_themes=["thriller", "heist"])

    def test_country_filtered_named_extras_require_confirmed_origin(self):
        intent = SearchIntent(target_dimensions={}, preferred_countries=["France", "Germany"])
        unknown = _movie(1).model_copy(update={"country": "International"})
        french = _movie(2).model_copy(update={"country": "France"})
        from_discovery = _movie(3).model_copy(update={"country": "International"})
        results = fill_results(
            [], [(from_discovery, True)], intent, 60, named=[unknown, french],
        )

        self.assertEqual([row.movie.source_id for row in results], ["2", "3"])

    def fake(self, path, params=None):
        if path == "/search/keyword":
            return {"results": [{"id": 1, "name": params["query"]}]}
        genres = params.get("with_genres", "")
        # The requested genre runs out; neighbours and then everything remain.
        start, genre = (
            (100, 53) if genres == "53" else (200, 80) if genres else (300, 35)
        )
        if params["page"] > 1:
            return {"results": []}
        # Broader pages can find other thrillers (e.g. crime thrillers) that
        # did not make the narrow page, but must still offer evidence of fit.
        genres = [53] if genre == 53 else [genre, 53]
        return {"results": [_item(start + i, genre_ids=genres) for i in range(20)]}

    def test_short_list_is_filled_genre_first_then_nearby_then_any(self):
        with patch("app.services.tmdb._tmdb_get", side_effect=self.fake):
            results = fill_results([], [], self.INTENT, 60, topup=tmdb.topup_tiers(self.INTENT))
        self.assertEqual(len(results), 50)
        ids = [int(r.movie.source_id) // 100 for r in results]
        self.assertEqual(ids, [1] * 20 + [2] * 20 + [3] * 10)
        scores = [r.score for r in results]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_nothing_more_is_fetched_once_there_are_fifty(self):
        pool = [(_movie(i), True) for i in range(1, 56)]
        fetched = []

        def tiers():
            fetched.append(True)
            yield []

        intent = SearchIntent(target_dimensions={}, include_themes=["drama"])
        results = fill_results([], pool, intent, 60, topup=tiers())
        self.assertEqual(len(results), 55)
        self.assertEqual(fetched, [])

    def test_every_tier_keeps_language_and_floors(self):
        intent = SearchIntent(
            target_dimensions={}, include_themes=["thriller"], languages=["ml"],
            preferred_countries=["India"],
        )
        with patch("app.services.tmdb._tmdb_get", return_value={"results": []}) as get:
            list(tmdb.topup_tiers(intent))
        self.assertEqual(get.call_count, 15)
        for call in get.call_args_list:
            params = call.args[1]
            self.assertEqual(params["with_original_language"], "ml")
            self.assertEqual(params["vote_count.gte"], 40)
            self.assertEqual(params["vote_average.gte"], 6.4)

    def test_a_catalog_that_runs_out_stays_short(self):
        with patch("app.services.tmdb._tmdb_get", return_value={"results": []}):
            self.assertEqual(fill_results([], [], self.INTENT, 60, topup=tmdb.topup_tiers(self.INTENT)), [])

    def test_broad_topups_do_not_pad_the_list_with_unrelated_films(self):
        close = _movie(1, genre_ids=[53])
        unrelated = _movie(2, genre_ids=[35])
        thematic = _movie(3, genre_ids=[80]).model_copy(update={"themes": ["heist"]})
        results = fill_results(
            [], [], self.INTENT, 60, topup=([close, unrelated], [thematic]),
        )
        self.assertEqual([row.movie.source_id for row in results], ["1", "3"])


class OrderingTests(Base):
    def test_concurrent_page_fetches_do_not_change_the_order(self):
        def fake(path, params=None):
            time.sleep(random.random() / 100)
            if path == "/search/keyword":
                return {"results": [{"id": 1, "name": params["query"]}]}
            start = params["page"] * 100 + len(params.get("with_genres", "")) * 1000 + 1
            return {"results": [_item(start + i) for i in range(5)]}

        intent = SearchIntent(target_dimensions={}, include_themes=["drama", "family", "heist"])

        def run():
            tmdb._PAGE_CACHE.clear()
            return [m.source_id for m, _ in tmdb.discover_tmdb_pool(intent)[0]]

        with patch("app.services.tmdb._tmdb_get", side_effect=fake):
            self.assertEqual(run(), run())


class FallbackLoggingTests(Base):
    def test_the_search_logs_why_it_used_the_rules(self):
        with patch.dict(os.environ, {"GEMINI_API_KEY": "k"}), \
             patch("app.services.ai_search.generate_json", return_value=None), \
             patch("app.main.discover_tmdb_movies", return_value=[]), \
             patch("app.main.with_tmdb_artwork", side_effect=list), \
             self.assertLogs("app", "INFO") as logs:
            self.client.post("/api/search", json={"query": "a funny heist movie", "mode": "vibe"})
        self.assertIn("AI search gave no result", " ".join(logs.output))


class LongAiSearchTests(Base):
    UNDERSTANDING = {
        "summary": "Thrillers.", "genres": ["Drama"], "keywords": [], "traits": [],
        "suggestions": [
            {"title": f"Pick {i}", "year": 2005, "fit": 90, "why": "Fits."} for i in range(4)
        ],
        "more_titles": ["Extra One (2001)", "Extra Two (2002)"],
    }

    def test_a_few_picks_lead_without_a_second_model_call(self):
        numbers = {"Pick 0": 1, "Pick 1": 2, "Pick 2": 3, "Pick 3": 4, "Extra One": 5, "Extra Two": 6}
        with patch("app.services.ai_search.generate_json", return_value=self.UNDERSTANDING) as model, \
             patch("app.services.tmdb.lookup_movie",
                   side_effect=lambda t, y=None: _movie(numbers[t], title=t)), \
             patch("app.services.tmdb._tmdb_get", return_value={"results": []}), \
             patch("app.services.tmdb.with_tmdb_artwork", side_effect=list):
            _, results = ai_search.ai_search("gripping drama", 60, [])
        model.assert_called_once()
        self.assertEqual([r.movie.title for r in results], list(numbers))


class SimilarLanguageTests(Base):
    def similar(self, language, recommendations, discovered):
        def fake(path, params=None):
            if path == "/discover/movie":
                self.params = params
                return {"results": discovered if params["page"] == 1 else []}
            if path.endswith("recommendations"):
                return {"results": recommendations}
            if path.endswith("similar"):
                return {"results": []}
            return {"id": 1, "original_language": language, "genres": [{"id": 28}, {"id": 53}]}

        with patch("app.services.tmdb._tmdb_get", side_effect=fake):
            body = self.client.get("/api/similar", params={"source_id": "1"}).json()
        return [int(movie["source_id"]) for movie in body]

    def test_same_language_leads_then_discovery_then_other_languages(self):
        ids = self.similar(
            "ta",
            [_item(2), _item(3, original_language="ta"), _item(4, original_language="ta", vote_count=5)],
            [_item(1, original_language="ta"), _item(3, original_language="ta"), _item(9, original_language="ta")],
        )
        self.assertEqual(ids, [3, 9, 4, 2])
        self.assertEqual(self.params["with_original_language"], "ta")
        self.assertEqual(self.params["with_genres"], "28|53")
        self.assertEqual(self.params["sort_by"], "vote_average.desc")
        self.assertEqual(self.params["vote_count.gte"], 40)

    def test_english_drops_little_known_titles_when_enough_stronger_ones_exist(self):
        strong = [_item(number) for number in range(2, 14)]
        ids = self.similar("en", [_item(50, vote_count=120), *strong], [])
        self.assertEqual(ids, list(range(2, 14)))

    def test_same_language_topup_verifies_language_and_vote_floor(self):
        ids = self.similar(
            "ta",
            [_item(2), _item(3, original_language="ta", vote_count=5)],
            [
                _item(4, original_language="hi"),
                _item(5, original_language=None),
                _item(6, original_language="ta", vote_count=39),
                _item(7, original_language="ta", vote_count=40),
            ],
        )

        # Keep a verified top-up first, then the actual related-film fallbacks.
        self.assertEqual(ids, [7, 3, 2])

    def test_english_keeps_them_otherwise(self):
        self.assertEqual(self.similar("en", [_item(50, vote_count=120), _item(2)], []), [50, 2])


if __name__ == "__main__":
    unittest.main()
