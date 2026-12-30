import json
import os
import tempfile
import threading
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import app
from app.services import poster_pool as module
from app.services.poster_pool import PosterPool, build_pool

LANGUAGE_BASE = {"ta": 1, "te": 2, "ml": 3, "kn": 4, "en": 5, "hi|ta|te|ml": 6, None: 7}


def record(number, kind="movie", **overrides):
    item = {"id": number, "adult": False, "poster_path": f"/p{number}.jpg"}
    if kind == "movie":
        item.update(title=f"Film {number}", release_date="2001-02-03")
    else:
        item.update(name=f"Show {number}", first_air_date="2010-05-06")
    item.update(overrides)
    return item


def fake_discover(path, params=None):
    """Twenty distinct results for every source and page."""
    kind = path.rsplit("/", 1)[1]
    start = LANGUAGE_BASE[params.get("with_original_language")] * 100_000 + params["page"] * 100
    return {"results": [record(start + i, kind) for i in range(20)]}


class PosterPoolTestCase(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "pool.json"
        self.start_patch(patch.dict(os.environ, {"TMDB_READ_TOKEN": "test-token"}))
        self.tmdb = self.start_patch(patch.object(module, "_tmdb_get", side_effect=fake_discover))

    def start_patch(self, patcher):
        mocked = patcher.start()
        self.addCleanup(patcher.stop)
        return mocked

    def built_pool(self):
        pool = PosterPool(self.path)
        pool.start()
        pool.wait(5)
        return pool

    def age(self, pool, seconds):
        items, built_at, partial = pool._snapshot
        pool._snapshot = (items, built_at - seconds, partial)
        pool._last_attempt = None


class BuildTests(PosterPoolTestCase):
    def test_mixes_groups_in_the_requested_proportions(self):
        items, partial = build_pool()
        counts = module._group_counts(items)
        self.assertFalse(partial)
        self.assertEqual(counts, {"south-indian": 450, "hollywood": 400, "tv": 150})
        self.assertEqual(len({item["id"] for item in items}), 1000)
        self.assertEqual(sum(item["id"].startswith("tmdb-tv-6") for item in items), 20)

    def test_queries_use_rating_order_and_vote_floors(self):
        build_pool()
        calls = [(call.args[0], call.args[1]) for call in self.tmdb.call_args_list]
        for _, params in calls:
            self.assertEqual(params["sort_by"], "vote_average.desc")
            self.assertEqual(params["language"], "en-US")
        floors = {
            (path, params.get("with_original_language"), params["vote_count.gte"])
            for path, params in calls
        }
        # Full pages mean no source needs its looser floors.
        self.assertEqual(floors, {
            ("/discover/movie", "ta", 150), ("/discover/movie", "te", 150),
            ("/discover/movie", "ml", 150), ("/discover/movie", "kn", 60),
            ("/discover/movie", "en", 2500), ("/discover/tv", "hi|ta|te|ml", 50),
            ("/discover/tv", None, 2000),
        })

    def test_short_language_lowers_its_floor_and_keeps_best_first(self):
        def discover(path, params=None):
            if params.get("with_original_language") != "ta":
                return fake_discover(path, params)
            if params["page"] > 1:
                return {"results": []}
            ids = {150: [1], 75: [1, 2]}.get(params["vote_count.gte"], [1, 2, 3])
            return {"results": [record(i) for i in ids]}

        self.tmdb.side_effect = discover
        items, _ = build_pool()
        self.assertEqual(
            [item["id"] for item in items[:3]],
            ["tmdb-movie-1", "tmdb-movie-2", "tmdb-movie-3"],
        )

    def test_skips_unusable_entries_and_duplicates(self):
        results = [
            record(1),
            record(1),
            record(2, poster_path=None),
            record(3, poster_path="//evil.example/x.jpg"),
            record(4, adult=True),
            record(5, title="తెలుగు"),
            record(6, title="   "),
            record(7, title="96", release_date=""),
            record(8, title="Amélie"),
            record(True),
            "junk",
        ]
        self.tmdb.side_effect = lambda path, params=None: (
            {"results": results} if path == "/discover/movie" else {"results": []}
        )
        items, _ = build_pool()
        self.assertEqual(
            [item["id"] for item in items],
            ["tmdb-movie-1", "tmdb-movie-7", "tmdb-movie-8"],
        )
        self.assertIsNone(items[1]["year"])

    def test_item_shape_is_exact_for_movies_and_shows(self):
        self.tmdb.side_effect = lambda path, params=None: {
            "results": [record(9, path.rsplit("/", 1)[1])]
        }
        items, _ = build_pool()
        self.assertEqual(items[0], {
            "id": "tmdb-movie-9", "title": "Film 9", "year": 2001, "kind": "movie",
            "group": "south-indian", "poster_url": "https://image.tmdb.org/t/p/w185/p9.jpg",
        })
        self.assertEqual(items[-1], {
            "id": "tmdb-tv-9", "title": "Show 9", "year": 2010, "kind": "tv",
            "group": "tv", "poster_url": "https://image.tmdb.org/t/p/w185/p9.jpg",
        })

    def test_partial_failures_are_tolerated(self):
        def discover(path, params=None):
            if params.get("with_original_language") == "en":
                return None
            if params.get("with_original_language") == "te":
                raise RuntimeError("boom")
            return fake_discover(path, params)

        self.tmdb.side_effect = discover
        with self.assertLogs(module.logger, "WARNING"):
            items, partial = build_pool()
        self.assertTrue(partial)
        self.assertEqual(module._group_counts(items), {"south-indian": 320, "tv": 150})


class SettledFilmTests(unittest.TestCase):
    def test_low_vote_south_indian_films_must_be_a_year_old(self):
        south = next(source for source in module.SOURCES if source.name == "ta")
        hollywood = next(source for source in module.SOURCES if source.name == "en")
        self.assertEqual(module._settled_params(south, 150), {})
        self.assertEqual(module._settled_params(hollywood, 20), {})
        cutoff = module._settled_params(south, 20)["primary_release_date.lte"]
        days_old = (datetime.now().date() - datetime.fromisoformat(cutoff).date()).days
        self.assertIn(days_old, (364, 365, 366))


class CachingTests(PosterPoolTestCase):
    def test_without_token_is_empty_and_starts_nothing(self):
        self.built_pool()
        with patch.dict(os.environ, {"TMDB_READ_TOKEN": ""}):
            self.tmdb.reset_mock()
            pool = PosterPool(self.path)
            pool.start()
            self.assertEqual(
                pool.response(),
                {"items": [], "count": 0, "built_at": None, "ready": False},
            )
        self.assertIsNone(pool._thread)
        self.tmdb.assert_not_called()

    def test_persisted_pool_is_served_after_restart(self):
        first = self.built_pool().response()
        self.tmdb.reset_mock()
        restarted = PosterPool(self.path)
        self.assertEqual(restarted.response(), first)
        self.tmdb.assert_not_called()
        datetime.fromisoformat(first["built_at"])

    def test_corrupt_or_foreign_cache_file_is_ignored(self):
        for content in ("{", "[]", '{"built_at": 1, "items": [{"id": "x"}]}'):
            with self.subTest(content=content):
                self.path.write_text(content, encoding="utf-8")
                pool = PosterPool(self.path)
                pool._load()
                self.assertIsNone(pool._snapshot)

    def test_stale_pool_is_served_while_one_rebuild_runs(self):
        pool = self.built_pool()
        self.age(pool, module.MAX_AGE + 1)
        release = threading.Event()
        builds = []
        original = pool._snapshot[0]

        def slow_build():
            builds.append(1)
            release.wait(5)
            return [{**original[0], "title": "Refreshed film"}, *original[1:]], False

        with patch.object(module, "build_pool", side_effect=slow_build):
            started = time.monotonic()
            responses = []
            callers = [threading.Thread(target=lambda: responses.append(pool.response())) for _ in range(8)]
            for caller in callers:
                caller.start()
            for caller in callers:
                caller.join(5)
            self.assertLess(time.monotonic() - started, 2)
            self.assertEqual([r["count"] for r in responses], [1000] * 8)
            release.set()
            pool.wait(5)
        self.assertEqual(len(builds), 1)
        result = pool.response()
        self.assertEqual(result["count"], 1000)
        self.assertEqual(result["items"][0]["title"], "Refreshed film")

    def test_failed_rebuild_keeps_old_pool_and_waits_before_retrying(self):
        pool = self.built_pool()
        self.age(pool, module.MAX_AGE + 1)
        self.tmdb.side_effect = lambda path, params=None: None
        self.tmdb.reset_mock()
        pool.response()
        pool.wait(5)
        calls = self.tmdb.call_count
        self.assertEqual(pool.response()["count"], 1000)
        pool.wait(5)
        self.assertEqual(self.tmdb.call_count, calls)

    def test_partial_rebuild_does_not_shrink_a_good_pool(self):
        pool = self.built_pool()
        self.age(pool, module.MAX_AGE + 1)
        self.tmdb.side_effect = lambda path, params=None: (
            None if path == "/discover/tv" else fake_discover(path, params)
        )
        pool.response()
        pool.wait(5)
        self.assertEqual(pool.response()["count"], 1000)
        self.assertEqual(json.loads(self.path.read_text())["items"], pool._snapshot[0])
        self.assertEqual(len(pool._snapshot[0]), 1000)

    def test_successful_but_sparse_rebuild_does_not_drop_a_poster_group(self):
        pool = self.built_pool()
        before = pool.response()["items"]
        saved = self.path.read_text()
        self.age(pool, module.MAX_AGE + 1)
        self.tmdb.side_effect = lambda path, params=None: (
            {"results": []} if path == "/discover/tv" else fake_discover(path, params)
        )

        pool.response()
        pool.wait(5)

        after = pool.response()
        self.assertEqual(after["count"], 1000)
        self.assertIs(after["items"], before)
        self.assertEqual(self.path.read_text(), saved)


class EndpointTests(PosterPoolTestCase):
    def test_ready_response_is_cacheable(self):
        pool = self.built_pool()
        with patch("app.main.poster_pool", pool):
            response = TestClient(app).get("/api/poster-pool")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["cache-control"], "public, max-age=3600")
        self.assertEqual(set(response.json()), {"items", "count", "built_at", "ready"})
        self.assertEqual(response.json()["count"], 1000)

    def test_app_startup_builds_and_unready_response_is_not_cached(self):
        release = threading.Event()
        self.tmdb.side_effect = lambda path, params=None: release.wait(5) and None
        pool = PosterPool(self.path)
        with patch("app.main.poster_pool", pool), TestClient(app) as client:
            self.assertTrue(pool._thread.is_alive())
            response = client.get("/api/poster-pool")
            release.set()
            pool.wait(5)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["ready"])
        self.assertNotIn("cache-control", response.headers)


if __name__ == "__main__":
    unittest.main()
