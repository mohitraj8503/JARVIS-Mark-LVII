"""JARVIS plugin — YouTube Data API v3 & Transcript integration."""

from __future__ import annotations

from core import connectors, integrations, outcome


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters or {}
        action = str(p.get("action") or "search").strip().lower()
        query = str(p.get("query") or "").strip()
        video_id = str(p.get("video_id") or "").strip()
        max_results = int(p.get("max_results") or 5)

        if action == "status":
            st = integrations.get_status("youtube")
            return f"YouTube status: {st['state']}. {st.get('detail') or st.get('error') or ''}".strip()

        if action == "transcript":
            if not video_id:
                return outcome.failed("youtube", "Provide a YouTube 'video_id' to fetch a transcript.")
            from youtube_transcript_api import YouTubeTranscriptApi
            entries = YouTubeTranscriptApi().fetch(video_id)
            text = " ".join(getattr(e, "text", str(e)) for e in entries)[:6000]
            if player is not None:
                try:
                    player.show_content(f"YouTube Transcript ({video_id})", text)
                except Exception:
                    pass
            return f"Fetched transcript for {video_id} ({len(text)} chars)."

        if action == "search":
            if not query:
                return outcome.failed("youtube", "Provide a search 'query'.")
            items = connectors.youtube_search(query=query, max_results=max_results)
            if not items:
                return f"No YouTube videos found for '{query}'."
            out = f"YouTube results for '{query}':\n" + "\n".join(
                f"- {i['title']} ({i['channel']}) — {i['url']}" for i in items
            )
            if player is not None:
                try:
                    player.show_content("YouTube Search", out)
                except Exception:
                    pass
            return f"Found {len(items)} YouTube video(s) for '{query}'."

        return outcome.failed("youtube", f"Unknown YouTube action: {action}")
    except Exception as exc:
        return outcome.failed("youtube", f"YouTube error: {exc}")


PLUGIN = {
    "name": "youtube",
    "description": "Search YouTube videos via YouTube Data API v3 or fetch video transcripts.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "enum": ["status", "search", "transcript"]},
            "query": {"type": "STRING", "description": "Search query for YouTube Data API v3."},
            "video_id": {"type": "STRING", "description": "11-char YouTube video ID for transcript."},
            "max_results": {"type": "INTEGER", "description": "Max search results (default 5)."},
        },
        "required": ["action"],
    },
    "tier": "extra",
    "brief": "Search YouTube Data API v3 and fetch transcripts.",
}

PLUGIN_SETTINGS = {
    "namespace": "youtube",
    "title": "YouTube Data API",
    "fields": [
        {"key": "default_region", "type": "text", "label": "Default Region Code", "default": "US"},
    ],
    "action": {
        "label": "Test YouTube API Connection",
        "run": lambda _vals: (
            (res := integrations.test_connection("youtube"))["connected"],
            res.get("error") or res.get("detail") or res["state"],
        ),
    },
}
