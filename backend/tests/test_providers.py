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

    def test_provider_lookup_failure_is_not_an_empty_availability_result(self):
        with patch("app.main.tmdb_is_configured", return_value=True), patch(
            "app.services.tmdb._tmdb_get", side_effect=[None, {"results": {}}]
        ):
            failed = self.client.get("/api/providers", params={"source_id": "42"})
            empty = self.client.get("/api/providers", params={"source_id": "42"})

        self.assertEqual(failed.status_code, 503)
        self.assertEqual(empty.status_code, 200)
        self.assertTrue(empty.json()["available"])
        self.assertEqual(empty.json()["providers"], [])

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

    def test_unicode_source_id_falls_back_to_title(self):
        payload = {"region": "US", "link": None, "providers": []}
        with patch("app.main.tmdb_is_configured", return_value=True), patch(
            "app.main.resolve_tmdb_id", return_value="42"
        ) as resolve, patch(
            "app.main.get_watch_providers", return_value=payload
        ) as providers:
            response = self.client.get(
                "/api/providers",
                params={"title": "Movie", "source_id": "\u0664\u0662"},
            )

        self.assertTrue(response.json()["available"])
        resolve.assert_called_once_with("Movie", None)
        providers.assert_called_once_with("42", "US")


if __name__ == "__main__":
    unittest.main()
