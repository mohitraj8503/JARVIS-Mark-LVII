"""JARVIS plugin — Notion API integration (search, read pages, create confirmed pages)."""

from __future__ import annotations

from core import confirm, connectors, integrations, outcome


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters or {}
        action = str(p.get("action") or "search").strip().lower()
        query = str(p.get("query") or "").strip()
        page_id = str(p.get("page_id") or "").strip()
        title = str(p.get("title") or "").strip()
        content = str(p.get("content") or "").strip()

        if action == "status":
            st = integrations.get_status("notion")
            return f"Notion status: {st['state']}. {st.get('detail') or st.get('error') or ''}".strip()

        st = integrations.get_status("notion")
        if st["state"] == integrations.STATE_NOT_CONFIGURED:
            return outcome.failed("notion", "Notion is Not Configured — add your Integration Secret in Settings → Integrations → Notion.")

        if action == "search":
            items = connectors.notion_search(query=query, page_size=8)
            if not items:
                return "No Notion pages matched your query (make sure target pages are shared with your integration)."
            text = "Notion results:\n" + "\n".join(f"- [{i['id']}] {i['title']} ({i['object']})" for i in items)
            if player is not None:
                try:
                    player.show_content("Notion Search", text)
                except Exception:
                    pass
            return f"Found {len(items)} Notion item(s)."

        if action == "read_page":
            if not page_id:
                items = connectors.notion_search(query=query, page_size=1)
                if not items:
                    return "No Notion page found to read."
                page_id = items[0]["id"]
            data = connectors.notion_read_page(page_id)
            body = data.get("text") or "(empty page)"
            if player is not None:
                try:
                    player.show_content(f"Notion Page {page_id[:8]}", body)
                except Exception:
                    pass
            return f"Read Notion page: {body[:220]}"

        if action == "create_page":
            if not title:
                return outcome.failed("notion", "Provide a 'title' for the new Notion page.")

            def _do_create() -> str:
                try:
                    res = connectors.notion_create_page(parent_id=page_id, title=title, content=content)
                    return outcome.done("notion", action="create_page", page_id=res.get("id", ""), title=title, verified=True)
                except Exception as exc:
                    return outcome.failed("notion", f"Notion create failed: {exc}")

            if confirm.pending_title():
                return outcome.ask("notion", "another confirmation is waiting on screen")
            return confirm.request(
                key="notion",
                title=f"Create Notion page: {title}",
                detail=f"Title: {title}\nParent: {page_id or '(default)'}\nContent: {content[:180]}",
                run=_do_create,
            )

        return outcome.failed("notion", f"Unknown Notion action: {action}")
    except Exception as exc:
        return outcome.failed("notion", f"Notion error: {exc}")


PLUGIN = {
    "name": "notion",
    "description": "Search Notion pages/databases, read page blocks, or create a confirmed Notion page.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "enum": ["status", "search", "read_page", "create_page"]},
            "query": {"type": "STRING", "description": "Search query for pages/databases."},
            "page_id": {"type": "STRING", "description": "Target Notion page or parent database UUID."},
            "title": {"type": "STRING", "description": "Title for create_page."},
            "content": {"type": "STRING", "description": "Body paragraph for create_page."},
        },
        "required": ["action"],
    },
    "tier": "extra",
    "brief": "Search, read, and create Notion pages via Notion API.",
}

PLUGIN_SETTINGS = {
    "namespace": "notion",
    "title": "Notion",
    "fields": [
        {"key": "default_database_id", "type": "text", "label": "Default Database / Page ID"},
        {"key": "api_version", "type": "text", "label": "Notion API Version", "default": "2022-06-28"},
    ],
    "action": {
        "label": "Test Notion Connection",
        "run": lambda _vals: (
            (res := integrations.test_connection("notion"))["connected"],
            res.get("error") or res.get("detail") or res["state"],
        ),
    },
}
