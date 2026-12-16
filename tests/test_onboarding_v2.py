"""tests/test_onboarding_v2.py — Tests for Sarvam/Gemini onboarding UI."""

from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication

from gui.onboarding_v2 import ChooseAIOnboardingPage

_APP = QApplication.instance() or QApplication([])


class TestOnboardingV2(unittest.TestCase):
    def test_onboarding_sarvam_gemini_and_try_command(self):
        page = ChooseAIOnboardingPage()
        self.assertTrue(page.prefer_sarvam.isChecked())
        page.try_btn.click()
        self.assertIn("Hello", page.feedback.text())
        page.skip_btn.click()
        self.assertIn("Skipped", page.feedback.text())


if __name__ == "__main__":
    unittest.main()
