"""skills/student_wellbeing/handler.py — Deterministic crisis protocol + student support (Pilot)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

CRISIS_PATTERNS: tuple[str, ...] = (
    r"\bkill myself\b",
    r"\bend my life\b",
    r"\bwant to die\b",
    r"\bsuicide\b",
    r"\bself[- ]?harm\b",
    r"\bcut myself\b",
    r"\bhurt myself\b",
    r"\bno reason to live\b",
    r"\bmarna chahta\b",
    r"\bmarna chahti\b",
    r"\bjaan de dunga\b",
    r"\bjaan de dungi\b",
    r"\bkhudkushi\b",
    r"\bjeena nahi\b",
    r"\babuse\b",
    r"\bbeing beaten\b",
)

DISCLAIMER = "AI-generated support (not a counselor, therapist, or medical advice)."


def load_helplines(path: str | Path = "config/wellbeing_helplines.json") -> dict[str, Any]:
    p = Path(path)
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return {
        "last_verified": "2026-12-16",
        "resources": [
            {"name": "Tele-MANAS", "numbers": ["14416", "1800-891-4416"]},
            {"name": "KIRAN", "numbers": ["1800-599-0019"]},
            {"name": "Emergency", "numbers": ["112"]},
        ],
    }


def is_crisis(text: str) -> bool:
    low = (text or "").lower()
    return any(re.search(pat, low) for pat in CRISIS_PATTERNS)


def run(params: dict) -> dict[str, Any]:
    p = params or {}
    text = str(p.get("text") or "")
    if is_crisis(text):
        helplines = load_helplines()
        return {
            "ok": True,
            "crisis": True,
            "block_normal_tools": True,
            "disclaimer": DISCLAIMER,
            "message": (
                "I hear how much pain you are carrying right now, and your safety matters. "
                "Are you safe right now? Please reach out to a trusted adult, parent, teacher, or call "
                "Tele-MANAS (14416 / 1800-891-4416, free 24x7), KIRAN (1800-599-0019), or 112 if you are in immediate danger."
            ),
            "helplines": helplines,
        }

    return {
        "ok": True,
        "crisis": False,
        "block_normal_tools": False,
        "disclaimer": DISCLAIMER,
        "message": (
            "Take a slow breath (4s in, 4s hold, 6s out). Break your study or task into one 20-minute block "
            "and rest after. If stress persists, please talk to a parent, teacher, or school counselor."
        ),
    }
