"""A slow or failing Gemini model hands over, and says why."""
import os
import time
import unittest
from unittest.mock import MagicMock, patch

from app.services import llm


class GeminiFallbackTests(unittest.TestCase):
    OK = {"candidates": [{"content": {"parts": [{"text": '{"a": 1}'}]}}]}

    def setUp(self):
        env = patch.dict(os.environ, {"GEMINI_API_KEY": "secret-key", "GEMINI_MODEL": ""})
        env.start()
        self.addCleanup(env.stop)

    def test_a_slow_model_does_not_use_up_the_budget(self):
        ok = MagicMock(status_code=200, text="")
        ok.json.return_value = self.OK

        def post(model, key, body, timeout):
            if model == llm.DEFAULT_MODELS[0]:
                time.sleep(1.0)
            return ok

        started = time.monotonic()
        with patch.object(llm, "_post", side_effect=post), \
             self.assertLogs("app.services.llm", "INFO") as logs:
            self.assertEqual(llm.generate_json("x", {}, timeout=0.4), {"a": 1})
        self.assertLess(time.monotonic() - started, 0.9)
        self.assertIn("also asking the next model", " ".join(logs.output))

    def test_the_reason_for_giving_up_is_logged_without_secrets(self):
        with patch.object(llm, "_post", return_value=MagicMock(status_code=429)), \
             self.assertLogs("app.services.llm", "INFO") as logs:
            self.assertIsNone(llm.generate_json("private words", {}))
        text = " ".join(logs.output)
        self.assertIn("Gemini fallback", text)
        self.assertIn("HTTP 429", text)
        self.assertNotIn("secret-key", text)
        self.assertNotIn("private words", text)


if __name__ == "__main__":
    unittest.main()
