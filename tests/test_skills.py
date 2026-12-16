"""tests/test_skills.py — Tests for core/skills/loader.py."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from core.skills import SkillRegistry


class TestSkillRegistry(unittest.TestCase):
    def test_discover_query_enable_disable_and_permissions(self):
        with tempfile.TemporaryDirectory() as tmp:
            reg = SkillRegistry(skills_dir="skills", state_file=Path(tmp) / "skills_state.json")
            self.assertIn("whatsapp", reg.skills)
            self.assertTrue(reg.check_permission("whatsapp", "screen_control"))
            self.assertFalse(reg.check_permission("whatsapp", "shell"))

            matches = reg.query("please open whatsapp")
            self.assertEqual([m.name for m in matches], ["whatsapp"])

            reg.set_enabled("whatsapp", False)
            self.assertEqual(reg.query("please open whatsapp"), [])


if __name__ == "__main__":
    unittest.main()
