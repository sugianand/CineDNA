import os
import re
import shutil
import tempfile
import threading
import unittest
from html.parser import HTMLParser
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.services import link_previews, tmdb

# The real source page, so a change to its tags cannot silently stop rewriting.
INDEX = Path(__file__).resolve().parents[2] / "frontend" / "index.html"
BASE = "https://cinedna-hpji.onrender.com"
DEFAULT_IMAGE = f"{BASE}/og-image.png"
ATTACK = '"><script>alert(1)</script>\'&\\1 \\g<0>'


class _Tags(HTMLParser):
    def __init__(self, page):
        super().__init__()
        self.meta = {}
        self.scripts = 0
        self.feed(page)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "script":
            self.scripts += 1
        if tag == "meta" and "content" in attrs:
            self.meta[attrs.get("property") or attrs.get("name")] = attrs["content"]


class LinkPreviewTests(unittest.TestCase):
    def setUp(self):
        dist = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, dist)
        shutil.copy(INDEX, dist / "index.html")
        (dist / "asset.txt").write_text("asset")
        app = FastAPI()
        link_previews.mount_frontend(app, dist)
        self.client = TestClient(app)
        env = patch.dict(os.environ, {"TMDB_READ_TOKEN": "", "PUBLIC_URL": ""})
        env.start()
        self.addCleanup(env.stop)
        link_previews._tmdb_movie.cache_clear()
        tmdb._cached_lookup.cache_clear()
        self.source = INDEX.read_text()
        self.default = _Tags(self.source)

    def get(self, **params):
        response = self.client.get("/", params=params)
        self.assertEqual(response.status_code, 200)
        return response.text, _Tags(response.text)

    def test_plain_front_page_and_assets_are_served_unchanged(self):
        self.assertEqual(self.get()[0], self.source)
        self.assertEqual(self.client.head("/").status_code, 200)
        self.assertEqual(self.client.get("/asset.txt").text, "asset")
        self.assertEqual(self.default.meta["og:image"], DEFAULT_IMAGE)
        self.assertEqual(self.default.meta["og:url"], f"{BASE}/")

    def test_search_link_describes_the_search(self):
        _, tags = self.get(q="slow  rainy mystery", mode="vibe")
        self.assertEqual(tags.meta["og:title"], "“slow rainy mystery” — CineDNA search")
        self.assertEqual(tags.meta["twitter:title"], tags.meta["og:title"])
        self.assertIn("feel like “slow rainy mystery”", tags.meta["og:description"])
        self.assertEqual(tags.meta["og:image"], DEFAULT_IMAGE)
        self.assertEqual(
            parse_qs(urlsplit(tags.meta["og:url"]).query),
            {"q": ["slow rainy mystery"], "mode": ["vibe"]},
        )

    def test_repeated_link_parameters_use_the_first_value_like_the_frontend(self):
        cases = (
            (
                "/?q=Up&q=crime+thrillers&mode=title&mode=vibe",
                "“Up” — CineDNA search",
                {"q": ["Up"], "mode": ["title"]},
            ),
            (
                "/?movie=Interstellar&movie=Coco",
                "Interstellar (2014) — CineDNA",
                {"movie": ["Interstellar"], "year": ["2014"]},
            ),
        )
        for url, title, params in cases:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                tags = _Tags(response.text)
                self.assertEqual(tags.meta["og:title"], title)
                self.assertEqual(parse_qs(urlsplit(tags.meta["og:url"]).query), params)

    def test_query_is_escaped_everywhere(self):
        page, tags = self.get(q=ATTACK)
        self.assertNotIn("<script>alert", page)
        self.assertEqual(tags.scripts, self.default.scripts)
        self.assertEqual(set(tags.meta), set(self.default.meta))
        # Round-trips as text, so the quote never closed the attribute.
        self.assertIn(ATTACK, tags.meta["og:title"])
        self.assertIn("&quot;&gt;&lt;script&gt;", page)

    def test_text_is_capped_and_control_characters_are_dropped(self):
        _, tags = self.get(q="x" * 500)
        for key in ("og:title", "twitter:title"):
            self.assertLessEqual(len(tags.meta[key]), link_previews.MAX_TITLE_LENGTH)
        self.assertLessEqual(len(tags.meta["og:description"]), link_previews.MAX_DESCRIPTION_LENGTH)
        self.assertIn("…", tags.meta["og:title"])
        _, tags = self.get(q="rain\x00\u202eheist")
        self.assertEqual(tags.meta["og:title"], "“rain heist” — CineDNA search")

    def test_unusable_links_fall_back_to_the_default_page(self):
        for params in (
            {"q": ""}, {"q": "ab"}, {"q": "x" * 501},
            {"movie": "No Such Film " + ATTACK},
            {"movie": "x" * 201},
            {"movie": "Coco", "source": "elsewhere"},
            {"movie": "Coco", "year": "soon"},
            {"movie": "Interstella", "year": "2014"},
            {"movie": "Coco", "source": "tmdb", "source_id": "1/../2"},
        ):
            with self.subTest(params=params):
                self.assertEqual(self.get(**params)[0], self.source)

    def test_a_failure_while_building_falls_back_to_the_default_page(self):
        with patch.object(link_previews, "preview_for", side_effect=RuntimeError), \
                self.assertLogs(link_previews.logger):
            self.assertEqual(self.get(q="slow burn")[0], self.source)

    def test_curated_movie_uses_catalog_text_and_the_default_image(self):
        _, tags = self.get(movie="interstellar", source="cinedna", q="ignored")
        self.assertEqual(tags.meta["og:title"], "Interstellar (2014) — CineDNA")
        self.assertIn("science-fiction story", tags.meta["og:description"])
        self.assertEqual(tags.meta["og:image"], DEFAULT_IMAGE)
        self.assertEqual(tags.meta["twitter:card"], "summary_large_image")

    def test_curated_movie_uses_a_cached_tmdb_poster(self):
        poster = "https://image.tmdb.org/t/p/w500/abc.jpg"
        with patch.dict(os.environ, {"TMDB_READ_TOKEN": "token"}), \
                patch.object(tmdb, "_cached_lookup", return_value=("157336", poster)):
            _, tags = self.get(movie="Interstellar", year="2014")
        self.assertEqual(tags.meta["og:image"], poster)
        self.assertEqual(tags.meta["twitter:image"], poster)
        self.assertEqual(tags.meta["twitter:card"], "summary")
        self.assertNotIn("og:image:width", tags.meta)

    def test_slow_tmdb_lookup_does_not_hold_up_the_page(self):
        release = threading.Event()
        self.addCleanup(release.set)
        with patch.dict(os.environ, {"TMDB_READ_TOKEN": "token"}), \
                patch.object(link_previews, "TMDB_WAIT_SECONDS", 0.05), \
                patch.object(tmdb, "get_tmdb_movie", side_effect=lambda _: release.wait(5) and None):
            _, tags = self.get(movie=ATTACK, source="tmdb", source_id="42")
            release.set()
        self.assertIn(ATTACK[:20], tags.meta["og:title"])
        self.assertEqual(tags.scripts, self.default.scripts)
        self.assertEqual(tags.meta["og:image"], DEFAULT_IMAGE)

    def test_tmdb_movie_link_uses_the_tmdb_record(self):
        from app.data.movies import MOVIES

        movie = MOVIES[0].model_copy(update={
            "title": 'The "Real" <Title>', "year": 2001, "source": "tmdb",
            "source_id": "42", "poster_url": "https://image.tmdb.org/t/p/w500/x.jpg",
        })
        with patch.dict(os.environ, {"TMDB_READ_TOKEN": "token"}), \
                patch.object(tmdb, "get_tmdb_movie", return_value=movie) as lookup:
            page, tags = self.get(movie="anything", source="tmdb", source_id="42")
            self.get(movie="anything", source="tmdb", source_id="42")
        lookup.assert_called_once_with("42")
        self.assertEqual(tags.meta["og:title"], 'The "Real" <Title> (2001) — CineDNA')
        self.assertNotIn("<Title>", page)
        self.assertEqual(tags.meta["og:image"], movie.poster_url)


if __name__ == "__main__":
    unittest.main()
