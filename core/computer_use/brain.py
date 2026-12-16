"""core/computer_use/brain.py — Streamed command grammar, SafetyGate & DecisionModel."""

from __future__ import annotations

import shlex
from dataclasses import dataclass, field
from typing import Any

VALID_VERBS = {
    "move", "click", "double", "drag", "scroll", "type", "press",
    "hold", "release", "wait", "inspect", "say", "done", "task", "note",
}

IRREVERSIBLE_KEYWORDS = (
    "delete", "remove", "rm ", "format", "purchase", "buy", "checkout",
    "send", "email", "install", "uninstall", "shutdown", "restart",
)


@dataclass
class ParsedCommand:
    verb: str
    args: list[str] = field(default_factory=list)
    raw: str = ""


def parse_command_line(line: str) -> ParsedCommand | None:
    """Parse one streamed command line (e.g. 'click 420 310' or 'type \"hello\"')."""
    text = (line or "").strip()
    if not text or text.startswith("#"):
        return None
    parts = shlex.split(text)
    verb = parts[0].lower()
    if verb not in VALID_VERBS:
        raise ValueError(f"Unsupported command verb: {verb}")
    return ParsedCommand(verb=verb, args=parts[1:], raw=text)


class SafetyGate:
    """Evaluates risk, enforces app allow/denylist, and gates irreversible actions."""

    def __init__(
        self,
        denylist: set[str] | None = None,
        allowlist: set[str] | None = None,
    ) -> None:
        self.denylist = {a.lower() for a in (denylist or {"1password", "bitwarden", "keepass"})}
        self.allowlist = {a.lower() for a in allowlist} if allowlist else None

    def is_app_allowed(self, app_title: str) -> tuple[bool, str]:
        low = (app_title or "").lower()
        if any(d in low for d in self.denylist):
            return False, f"App '{app_title}' is excluded by privacy denylist."
        if self.allowlist is not None and not any(a in low for a in self.allowlist):
            return False, f"App '{app_title}' is not in the configured allowlist."
        return True, "allowed"

    def assess_risk(self, cmd: ParsedCommand, goal: str = "") -> dict[str, Any]:
        combined = f"{cmd.raw} {goal}".lower()
        if any(k in combined for k in ("password", "cvv", "pin", "bank", "otp")):
            return {"risk": "high", "requires_confirmation": True, "reason": "Sensitive credential/banking context"}
        if any(k in combined for k in IRREVERSIBLE_KEYWORDS):
            return {"risk": "medium", "requires_confirmation": True, "reason": "Potentially irreversible action"}
        return {"risk": "low", "requires_confirmation": False, "reason": "Safe UI action"}


class DecisionModel:
    """Lightweight decision checks: speech-for-me, step-done, risky, stale."""

    @staticmethod
    def is_speech_for_me(transcript: str, wake_words: tuple[str, ...] = ("jarvis", "hey jarvis")) -> bool:
        low = (transcript or "").strip().lower()
        return bool(low) and (any(w in low for w in wake_words) or len(low.split()) >= 2)
