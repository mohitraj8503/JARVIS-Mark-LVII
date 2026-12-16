"""providers/llm_sarvam.py — Sarvam AI chat completions provider (sarvam-105b)."""

from __future__ import annotations

from typing import Any

import requests

SARVAM_CHAT_URL = "https://api.sarvam.ai/v1/chat/completions"
DEFAULT_MODEL = "sarvam-105b"


def chat_completion(
    messages: list[dict[str, str]],
    api_key: str,
    model: str = DEFAULT_MODEL,
    max_tokens: int = 1024,
    temperature: float = 0.4,
    timeout: int = 30,
) -> dict[str, Any]:
    if not api_key:
        raise ValueError("Sarvam AI API key is missing.")
    resp = requests.post(
        SARVAM_CHAT_URL,
        headers={
            "api-subscription-key": api_key.strip(),
            "Content-Type": "application/json",
        },
        json={
            "model": model or DEFAULT_MODEL,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
        },
        timeout=timeout,
    )
    resp.raise_for_status()
    return resp.json()


def test_key(api_key: str, model: str = DEFAULT_MODEL) -> tuple[bool, str]:
    try:
        data = chat_completion(
            messages=[{"role": "user", "content": "hi"}],
            api_key=api_key,
            model=model,
            max_tokens=16,
            timeout=10,
        )
        choices = data.get("choices") or []
        return True, f"Sarvam AI connected ({model}, choices={len(choices)})"
    except Exception as exc:
        return False, f"Sarvam AI key test failed: {exc}"
