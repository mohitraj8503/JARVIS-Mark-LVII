"""JARVIS plugin — Browser Connector (Playwright & CDP verification/fetching)."""

from __future__ import annotations

from core import connectors, integrations, outcome


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters or {}
        action = str(p.get("action") or "status").strip().lower()
        url = str(p.get("url") or "https://example.com").strip()

        if action == "status":
            st = integrations.get_status("browser")
            return f"Browser Connector status: {st['state']}. {st.get('detail') or st.get('error') or ''}".strip()

        if action == "health_check":
            st = integrations.test_connection("browser")
            return f"Browser health: {st['state']} — {st.get('detail') or st.get('error')}"

        if action == "fetch_page":
            data = connectors.browser_fetch_page(url=url)
            summary = f"Opened {data['url']} | Title: {data['title']}\n\n{data['text'][:1500]}"
            if player is not None:
                try:
                    player.show_content(f"Browser: {data['title']}", summary)
                except Exception:
                    pass
            return f"Opened {data['url']} (title: '{data['title']}')."

        return outcome.failed("browser_connector", f"Unknown browser connector action: {action}")
    except Exception as exc:
        return outcome.failed("browser_connector", f"Browser connector error: {exc}")


PLUGIN = {
    "name": "browser_connector",
    "description": "Verify Playwright/CDP browser connector health and fetch verified page titles and text.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "enum": ["status", "health_check", "fetch_page"]},
            "url": {"type": "STRING", "description": "URL to open and extract title/text from."},
        },
        "required": ["action"],
    },
    "tier": "extra",
    "brief": "Playwright/CDP browser connector health and verified page fetch.",
}

PLUGIN_SETTINGS = {
    "namespace": "browser_connector",
    "title": "Browser Connector",
    "fields": [
        {"key": "browser_type", "type": "choice", "label": "Browser Engine", "options": ["auto", "chromium", "chrome", "edge", "firefox"], "default": "auto"},
        {"key": "headless", "type": "toggle", "label": "Run Headless", "default": True},
        {"key": "cdp_endpoint", "type": "text", "label": "Optional CDP Endpoint"},
    ],
    "action": {
        "label": "Test Browser Connector",
        "run": lambda _vals: (
            (res := integrations.test_connection("browser"))["connected"],
            res.get("error") or res.get("detail") or res["state"],
        ),
    },
}
