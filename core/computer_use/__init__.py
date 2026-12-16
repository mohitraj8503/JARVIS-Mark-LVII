"""core/computer_use/__init__.py — Skydive-style computer control package."""

from __future__ import annotations

import time

from core.computer_use.brain import DecisionModel, ParsedCommand, SafetyGate, parse_command_line
from core.computer_use.capture import FramePacket, FrameTracker, pixel_to_screen
from core.computer_use.logger import ActionTimingLogger
from core.computer_use.mcp_server import AuthenticatedMCPHandler


class EscTwiceStopGuard:
    """Stops execution if Esc is pressed twice within 1.0 second."""

    def __init__(self, window_s: float = 1.0) -> None:
        self.window_s = window_s
        self._last_esc: float = 0.0
        self.triggered = False

    def on_esc(self, now: float | None = None) -> bool:
        t = time.monotonic() if now is None else now
        if self._last_esc and (t - self._last_esc) <= self.window_s:
            self.triggered = True
            return True
        self._last_esc = t
        return False


__all__ = [
    "ActionTimingLogger",
    "AuthenticatedMCPHandler",
    "DecisionModel",
    "EscTwiceStopGuard",
    "FramePacket",
    "FrameTracker",
    "ParsedCommand",
    "SafetyGate",
    "parse_command_line",
    "pixel_to_screen",
]
