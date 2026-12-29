import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import app
from app.services.provider_links import provider_key, provider_url


class ProviderLinkTests(unittest.TestCase):
    def test_plan_and_channel_variants_map_to_the_right_service(self):
        cases = {
            "Netflix": "netflix",
            "netflix Standard with Ads": "netflix",
            "Amazon Prime Video with Ads": "amazon",
            "Amazon Prime Video Free with Ads": "amazon",
            "Amazon Video": "amazon",
            "Apple TV": "apple",
            "Apple TV+": "apple",
            "Apple TV Store": "apple",
            "Apple TV Amazon Channel": "amazon",
            "HBO Max Amazon Channel": "amazon",
            "Starz Apple TV channel": "apple",
            "Paramount+ Roku Premium Channel": "roku",
            "HBO Max": "max",
            "Max": "max",
            "Disney Plus": "disney",
            "Paramount Plus Premium": "paramount",
            "Paramount Plus Basic with Ads": "paramount",
            "Peacock Premium Plus": "peacock",
            "Fandango At Home": "fandango",
            "Fandango at Home Free": "fandango",
            "YouTube": "youtube",
            "YouTube TV": "youtubetv",
            "Tubi TV": "tubi",
            "Sun Nxt": "sunnxt",
            "JioHotstar": "hotstar",
            "Zee5": "zee5",
            "Sony Liv": "sonyliv",
            "Amazon MX Player": "mxplayer",
            "VI movies and tv": "vi",
            "aha": "aha",
            "MGM Plus": "mgmplus",
            "AMC+": "amcplus",
        }
        for name, key in cases.items():
            with self.subTest(name=name):
                self.assertEqual(provider_key(name), key)
                self.assertTrue(provider_url(name, "RRR", 2022).startswith("https://"))

    def test_unknown_services_and_missing_titles_get_no_url(self):
        for name in ("CosmoGo", "Premium", "with Ads", ""):
            self.assertIsNone(provider_url(name, "Contact", 1997))
        self.assertIsNone(provider_url("Netflix", "  "))

    def test_titles_are_encoded(self):
        self.assertEqual(
            provider_url("Netflix", "Fast & Furious?#"),
            "https://www.netflix.com/search?q=Fast+%26+Furious%3F%23",
        )
        self.assertEqual(
            provider_url("Hulu", "Ocean's Eleven"),
            "https://www.hulu.com/search?q=Ocean%27s+Eleven",
        )
        self.assertEqual(
            provider_url("Netflix", "Amélie"),
            "https://www.netflix.com/search?q=Am%C3%A9lie",
        )
        self.assertEqual(
            provider_url("Tubi TV", "Face/Off & Co"),
            "https://tubitv.com/search/Face%20Off%20%26%20Co",
        )
        self.assertEqual(
            provider_url("YouTube", "Heat", 1995),
            "https://www.youtube.com/results?search_query=Heat+1995",
        )
        self.assertEqual(
            provider_url("Apple TV Store", "Paddington 2", 2017),
            "https://tv.apple.com/search?term=Paddington%202",
        )

    def test_amazon_and_apple_follow_the_region(self):
        self.assertEqual(
            provider_url("Amazon Video", "96", region="IN"),
            "https://www.amazon.in/s?k=96&i=instant-video",
        )
        self.assertEqual(
            provider_url("Apple TV", "96", region="IN"),
            "https://tv.apple.com/in/search?term=96",
        )

    def test_endpoint_adds_urls_using_details_when_only_an_id_is_given(self):
        listing = {"region": "US", "link": "https://www.themoviedb.org/x", "providers": [
            {"name": "Netflix", "kind": "stream", "logo_url": None},
            {"name": "CosmoGo", "kind": "rent", "logo_url": None},
        ]}
        with patch("app.main.tmdb_is_configured", return_value=True), \
             patch("app.main.get_watch_providers", return_value=listing), \
             patch("app.main.get_movie_details",
                   return_value={"title": "Contact", "release_date": "1997-07-11"}):
            body = TestClient(app).get("/api/providers", params={"source_id": "686"}).json()
        self.assertEqual(
            [item["url"] for item in body["providers"]],
            ["https://www.netflix.com/search?q=Contact", None],
        )
        self.assertEqual(body["link"], listing["link"])


if __name__ == "__main__":
    unittest.main()
