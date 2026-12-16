"""tests/test_platform_parity.py — Cross-platform parity tests (mocked GUI)."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from core.platform import get_platform
from core.platform.linux import LinuxPlatform
from core.platform.windows import WindowsPlatform


class TestPlatformParity(unittest.TestCase):
    def test_factory_selects_windows_and_linux(self):
        self.assertIsInstance(get_platform("Windows"), WindowsPlatform)
        self.assertIsInstance(get_platform("Linux"), LinuxPlatform)

    def test_linux_focus_window_graceful_when_missing_tools(self):
        plat = LinuxPlatform()
        with patch("shutil.which", return_value=None):
            ok, msg = plat.focus_window("WhatsApp")
        self.assertFalse(ok)
        self.assertIn("wmctrl", msg)

    def test_windows_open_app_mocked(self):
        plat = WindowsPlatform()
        with patch("subprocess.Popen") as popen:
            ok, _ = plat.open_app("notepad")
        self.assertTrue(ok)
        popen.assert_called_once()


if __name__ == "__main__":
    unittest.main()
