"""tests/test_ui_and_self_knowledge.py — Headless PyQt6 UI & self-knowledge tests."""

from __future__ import annotations

import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication

from core import integrations, self_knowledge
from gui.overhaul_pages import AIEnginePage, AgentsPage, ComputerControlPage, ResearchPage, SkillsPage
from ui_kit.design_system import KeyField

_APP = QApplication.instance() or QApplication([])


class TestUIAndSelfKnowledge(unittest.TestCase):
    def test_pages_open_and_keyfield_never_reveals_saved_key(self):
        kf = KeyField(has_saved=True)
        self.assertTrue(kf.input.isReadOnly())
        self.assertFalse(kf.show_btn.isEnabled())
        self.assertEqual(kf.input.text(), "")

        for page_cls in (AIEnginePage, SkillsPage, ComputerControlPage, ResearchPage, AgentsPage):
            w = page_cls()
            self.assertIsNotNone(w)

    def test_skills_wizard_blocks_unapproved_install(self):
        sp = SkillsPage()
        sp.url_in.setText("https://github.com/example/skill")
        sp.approved_cb.setChecked(False)
        sp.install_btn.click()
        self.assertIn("Blocked", sp.status_lbl.text())

    def test_self_knowledge_uses_live_registries(self):
        with patch("core.integrations.get_status", return_value={"state": integrations.STATE_NOT_CONFIGURED, "detail": "Missing token"}):
            out = self_knowledge.describe_capabilities()
            self.assertIn("whatsapp", out)
            self.assertIn("computer_control", out)
            self.assertIn("Not Configured", out)


if __name__ == "__main__":
    unittest.main()
