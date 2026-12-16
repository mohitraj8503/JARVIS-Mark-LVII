"""tests/test_sarvam_and_router.py — Tests for Sarvam AI client & ProviderRouter."""

from __future__ import annotations

import unittest
from unittest.mock import MagicMock, patch

from core.provider_router import ProviderRouter, is_indian_language_text
from providers import llm_sarvam


class TestSarvamAndRouter(unittest.TestCase):
    def test_indian_language_routing_and_failover(self):
        self.assertTrue(is_indian_language_text("bhai ye kaise karo"))
        self.assertTrue(is_indian_language_text("नमस्ते"))
        self.assertFalse(is_indian_language_text("open chrome browser"))

        router = ProviderRouter(["gemini", "sarvam"])
        self.assertEqual(router.ordered_providers("bhai batao"), ["sarvam", "gemini"])

        res = router.execute(
            "bhai batao",
            {
                "sarvam": lambda: (_ for _ in ()).throw(RuntimeError("rate limit")),
                "gemini": lambda: "fallback ok",
            },
        )
        self.assertTrue(res["ok"])
        self.assertEqual(res["provider"], "gemini")

    def test_sarvam_test_key_mocked(self):
        mock_resp = MagicMock()
        mock_resp.json.return_value = {"choices": [{"message": {"content": "hello"}}]}
        with patch("requests.post", return_value=mock_resp) as post:
            ok, msg = llm_sarvam.test_key("sk_test_123")
        self.assertTrue(ok)
        self.assertIn("sarvam-105b", msg)
        post.assert_called_once()


if __name__ == "__main__":
    unittest.main()
