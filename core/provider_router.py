"""core/provider_router.py — Multi-provider priority router with failover & language routing."""

from __future__ import annotations

import re
from typing import Any, Callable


def is_indian_language_text(text: str) -> bool:
    """Detect Devanagari/Indic script or common Hinglish markers."""
    if re.search(r"[\u0900-\u097F]", text or ""):
        return True
    hinglish = ("karo", "kya", "hai", "nahi", "bhai", "mera", "tera", "batao", "kaise")
    low = f" {(text or '').lower()} "
    return any(f" {w} " in low for w in hinglish)


class ProviderRouter:
    """Routes chat requests across prioritized providers with automatic failover."""

    def __init__(self, priority: list[str] | None = None) -> None:
        self.priority = priority or ["sarvam", "groq", "gemini", "ollama", "openai"]

    def ordered_providers(self, prompt: str, manual_override: str | None = None) -> list[str]:
        if manual_override and manual_override in self.priority:
            return [manual_override] + [p for p in self.priority if p != manual_override]
        if is_indian_language_text(prompt) and "sarvam" in self.priority:
            return ["sarvam"] + [p for p in self.priority if p != "sarvam"]
        return list(self.priority)

    def execute(
        self,
        prompt: str,
        handlers: dict[str, Callable[[], Any]],
        manual_override: str | None = None,
    ) -> dict[str, Any]:
        errors: dict[str, str] = {}
        for name in self.ordered_providers(prompt, manual_override):
            fn = handlers.get(name)
            if not fn:
                continue
            try:
                return {"ok": True, "provider": name, "result": fn()}
            except Exception as exc:
                errors[name] = str(exc)
        return {"ok": False, "errors": errors}
