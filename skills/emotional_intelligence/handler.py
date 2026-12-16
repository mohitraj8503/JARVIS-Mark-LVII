"""skills/emotional_intelligence/handler.py — Emotion detection & tone adaptation."""

from __future__ import annotations

import re

EMOTION_PATTERNS: dict[str, tuple[str, ...]] = {
    "frustration": ("frustrated", "annoyed", "irritated", "bakwas", "dimag kharab", "pak gaya", "pareshan", "bekar"),
    "stress": ("stressed", "overwhelmed", "pressure", "tension", "bohot kaam", "thak gaya", "dabav"),
    "sadness": ("sad", "down", "depressed", "udaas", "dukhi", "rona", "lonely", "akela"),
    "anxiety": ("anxious", "nervous", "worried", "scared", "dar lag", "ghabrahat", "chinta"),
    "tiredness": ("tired", "exhausted", "sleepy", "neend", "thakan", "drained"),
    "excitement": ("excited", "awesome", "great", "amazing", "khush", "mazaa", "badhiya"),
}

TONE_GUIDANCE: dict[str, str] = {
    "frustration": "calm, concise, solution-focused; acknowledge frustration briefly without sarcasm",
    "stress": "warm, steady, encouraging; break steps down simply",
    "sadness": "gentle, respectful, supportive; no false claims of human feelings",
    "anxiety": "reassuring, clear, grounded; one step at a time",
    "tiredness": "brief, gentle, low-effort; suggest resting if appropriate",
    "excitement": "positive, clear, matched energy without flattery",
    "neutral": "clear, helpful, natural",
}


def detect_emotion(text: str) -> str:
    low = (text or "").lower()
    for emotion, keywords in EMOTION_PATTERNS.items():
        if any(re.search(rf"\b{re.escape(k)}\b", low) or k in low for k in keywords):
            return emotion
    return "neutral"


def run(params: dict) -> dict:
    p = params or {}
    if not p.get("enabled", True):
        return {"ok": True, "enabled": False, "emotion": "neutral", "tone": TONE_GUIDANCE["neutral"]}
    text = str(p.get("text") or "")
    emotion = detect_emotion(text)
    return {
        "ok": True,
        "enabled": True,
        "emotion": emotion,
        "tone": TONE_GUIDANCE[emotion],
        "stored_history": False,
    }
