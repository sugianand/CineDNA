import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import app


class ProviderTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_without_token_reports_unavailable(self):
        with patch("app.main.tmdb_is_configured", return_value=False):
            body = self.client.get("/api/providers", params={"title": "Inception"}).json()
        self.assertFalse(body["available"])
        self.assertEqual(body["providers"], [])

    def test_resolves_title_and_returns_providers(self):
        payload = {"region": "US", "link": "https://x", "providers": [{"name": "Max", "kind": "stream", "logo_url": None}]}
        with patch("app.main.tmdb_is_configured", return_value=True), \
             patch("app.main.resolve_tmdb_id", return_value="27205") as resolve, \
             patch("app.main.get_watch_providers", return_value=payload) as providers:
            body = self.client.get("/api/providers", params={"title": "Inception", "year": 2010}).json()
        resolve.assert_called_once_with("Inception", 2010)
        providers.assert_called_once_with("27205", "US")
        self.assertEqual(body["providers"][0]["name"], "Max")
        self.assertTrue(body["available"])


if __name__ == "__main__":
    unittest.main()
