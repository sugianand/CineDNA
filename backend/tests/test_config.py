import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import app


class PublicConfigTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_auth_is_off_without_supabase_settings(self):
        with patch.dict(os.environ, {"SUPABASE_URL": "", "SUPABASE_ANON_KEY": ""}):
            self.assertEqual(self.client.get("/api/config").json(), {"auth": None})

    def test_auth_settings_are_returned_when_configured(self):
        env = {"SUPABASE_URL": "https://abcdefgh.supabase.co/", "SUPABASE_ANON_KEY": "eyJ" + "a" * 40}
        with patch.dict(os.environ, env):
            body = self.client.get("/api/config").json()
        self.assertEqual(body["auth"]["supabase_url"], "https://abcdefgh.supabase.co")
        self.assertEqual(body["auth"]["supabase_anon_key"], env["SUPABASE_ANON_KEY"])

    def test_rejects_urls_that_are_not_supabase_projects(self):
        for url in ("http://abcdefgh.supabase.co", "https://evil.example.com", "https://abc.supabase.co.evil.com"):
            with patch.dict(os.environ, {"SUPABASE_URL": url, "SUPABASE_ANON_KEY": "k" * 40}):
                self.assertEqual(self.client.get("/api/config").json(), {"auth": None}, url)


if __name__ == "__main__":
    unittest.main()
