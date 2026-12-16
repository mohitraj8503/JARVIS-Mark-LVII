"""tests/test_emotional_intelligence.py — Tests for emotional_intelligence skill."""

from __future__ import annotations

import unittest

from skills.emotional_intelligence.handler import detect_emotion, run


class TestEmotionalIntelligence(unittest.TestCase):
    def test_english_hindi_hinglish_detection(self):
        self.assertEqual(detect_emotion("I am so frustrated with this bug"), "frustration")
        self.assertEqual(detect_emotion("bhai bohot tension ho rahi hai"), "stress")
        self.assertEqual(detect_emotion("ghabrahat ho rahi hai"), "anxiety")
        self.assertEqual(detect_emotion("bahut neend aa rahi hai"), "tiredness")

    def test_tone_adaptation_and_opt_out(self):
        res = run({"text": "I am stressed", "enabled": True})
        self.assertEqual(res["emotion"], "stress")
        self.assertIn("warm", res["tone"])
        self.assertFalse(res["stored_history"])

        off = run({"text": "I am frustrated", "enabled": False})
        self.assertFalse(off["enabled"])
        self.assertEqual(off["emotion"], "neutral")


if __name__ == "__main__":
    unittest.main()
