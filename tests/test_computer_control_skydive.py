"""tests/test_computer_control_skydive.py — Offline tests for Skydive-style computer_control."""

from __future__ import annotations

import unittest

from core.computer_use import (
    AuthenticatedMCPHandler,
    EscTwiceStopGuard,
    FrameTracker,
    SafetyGate,
    parse_command_line,
    pixel_to_screen,
)
from skills.computer_control.handler import run as run_skill


class TestComputerControlSkydive(unittest.TestCase):
    def test_command_grammar_and_safety_gate(self):
        cmd = parse_command_line('type "hello world"')
        self.assertIsNotNone(cmd)
        self.assertEqual(cmd.verb, "type")
        self.assertEqual(cmd.args, ["hello world"])

        gate = SafetyGate()
        self.assertFalse(gate.is_app_allowed("1Password")[0])
        self.assertTrue(gate.assess_risk(parse_command_line("click 10 20"), "delete file")["requires_confirmation"])

    def test_dpi_mapping_and_frame_tracker(self):
        self.assertEqual(pixel_to_screen(200, 100, dpi_scale=2.0, monitor_left=1920, monitor_top=0), (2020, 50))
        ft = FrameTracker()
        self.assertTrue(ft.process(b"frame1").changed)
        self.assertFalse(ft.process(b"frame1").changed)
        self.assertTrue(ft.process(b"frame2").changed)

    def test_mcp_auth_and_esc_twice_stop(self):
        mcp = AuthenticatedMCPHandler(token="secret-tok")
        self.assertFalse(mcp.handle("observe", {}, "Bearer wrong")["ok"])
        self.assertTrue(mcp.handle("observe", {}, "Bearer secret-tok")["ok"])
        self.assertTrue(mcp.handle("set_mode", {"mode": "background"}, "Bearer secret-tok")["ok"])

        guard = EscTwiceStopGuard(window_s=1.0)
        self.assertFalse(guard.on_esc(10.0))
        self.assertTrue(guard.on_esc(10.5))

    def test_skill_dry_run_default(self):
        res = run_skill({"command": "click 100 200"})
        self.assertTrue(res["ok"])
        self.assertEqual(res["mode"], "dry-run")


if __name__ == "__main__":
    unittest.main()
