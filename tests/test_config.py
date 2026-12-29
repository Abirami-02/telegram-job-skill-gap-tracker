import os
import unittest
from unittest.mock import patch

from app.config import load_settings

BASE = {"OPENROUTER_API_KEY": "key", "TELEGRAM_BOT_TOKEN": "token"}


def load(**extra):
    with patch.dict(os.environ, BASE | extra, clear=True), \
            patch("app.config.load_dotenv"):
        return load_settings()


class ConfigTest(unittest.TestCase):
    def test_several_ids_and_default_limits(self):
        settings = load(ALLOWED_USER_IDS=" 11, 22 ,33,")
        self.assertEqual(settings.allowed_user_ids, {11, 22, 33})
        self.assertEqual((settings.ai_rate_limit, settings.ai_rate_window), (6, 60))

    def test_missing_or_invalid_ids_stop_startup(self):
        for value in ("", " , ", "abc", "1,two", "-5", "0", "1.5", "@name"):
            with self.assertRaises(RuntimeError, msg=value):
                load(ALLOWED_USER_IDS=value)

    def test_limits_are_configurable_and_validated(self):
        settings = load(ALLOWED_USER_IDS="1", AI_RATE_LIMIT="2",
                        AI_RATE_WINDOW_SECONDS="30")
        self.assertEqual((settings.ai_rate_limit, settings.ai_rate_window), (2, 30))
        for name in ("AI_RATE_LIMIT", "AI_RATE_WINDOW_SECONDS"):
            for value in ("0", "-1", "many"):
                with self.assertRaises(RuntimeError):
                    load(ALLOWED_USER_IDS="1", **{name: value})

    def test_secrets_are_not_in_repr(self):
        text = repr(load(ALLOWED_USER_IDS="987654321"))
        for secret in ("'key'", "'token'", "987654321"):
            self.assertNotIn(secret, text)


if __name__ == "__main__":
    unittest.main()
