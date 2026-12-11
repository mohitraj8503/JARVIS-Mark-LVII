"""JARVIS plugin — Microsoft Outlook integration via Microsoft Graph API."""

from __future__ import annotations

from core import confirm, connectors, integrations, outcome


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters or {}
        action = str(p.get("action") or "list_unread").strip().lower()
        to = str(p.get("to") or "").strip()
        subject = str(p.get("subject") or "").strip()
        body = str(p.get("body") or "").strip()
        max_results = int(p.get("max_results") or 8)

        if action == "status":
            st = integrations.get_status("outlook")
            return f"Outlook status: {st['state']}. {st.get('detail') or st.get('error') or ''}".strip()

        st = integrations.get_status("outlook")
        if st["state"] == integrations.STATE_NOT_CONFIGURED:
            return outcome.failed("outlook", "Outlook is Not Configured — add Microsoft Client ID or Graph token in Settings → Integrations → Outlook.")

        if action == "list_unread":
            msgs = connectors.outlook_list_unread(max_results=max_results)
            if not msgs:
                return "No unread messages in your Outlook inbox."
            out = "Unread Outlook messages:\n" + "\n".join(
                f"- {m['subject']} — {m['from']} ({m['date'][:10]})" for m in msgs
            )
            if player is not None:
                try:
                    player.show_content("Outlook Inbox", out)
                except Exception:
                    pass
            return f"Retrieved {len(msgs)} unread Outlook email(s)."

        if action == "send_email":
            if not to or "@" not in to:
                return outcome.failed("outlook", "Recipient email address ('to') is required.")
            if not subject and not body:
                return outcome.failed("outlook", "Provide a subject or body.")

            def _do_send() -> str:
                try:
                    connectors.outlook_send_email(to=to, subject=subject, body=body)
                    return outcome.done("outlook", to=to, subject=subject, verified=True)
                except Exception as exc:
                    return outcome.failed("outlook", f"Outlook send failed: {exc}")

            if confirm.pending_title():
                return outcome.ask("outlook", "another confirmation is waiting on screen")
            return confirm.request(
                key="outlook",
                title=f"Send Outlook email to {to}",
                detail=f"To: {to}\nSubject: {subject or '(none)'}\nBody: {body[:200]}",
                run=_do_send,
            )

        return outcome.failed("outlook", f"Unknown Outlook action: {action}")
    except Exception as exc:
        return outcome.failed("outlook", f"Outlook error: {exc}")


PLUGIN = {
    "name": "outlook",
    "description": "Check Outlook status, list unread Microsoft 365/Outlook emails, and send confirmed emails via Microsoft Graph.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "enum": ["status", "list_unread", "send_email"]},
            "to": {"type": "STRING", "description": "Recipient email for send_email."},
            "subject": {"type": "STRING", "description": "Email subject."},
            "body": {"type": "STRING", "description": "Email body text."},
            "max_results": {"type": "INTEGER", "description": "Max unread emails to fetch."},
        },
        "required": ["action"],
    },
    "tier": "extra",
    "brief": "Read unread Outlook emails and send confirmed mail via Microsoft Graph.",
}

PLUGIN_SETTINGS = {
    "namespace": "outlook",
    "title": "Outlook (Microsoft Graph)",
    "fields": [
        {"key": "client_id", "type": "text", "label": "Microsoft Entra Client ID"},
        {"key": "tenant_id", "type": "text", "label": "Tenant ID", "default": "common"},
    ],
    "action": {
        "label": "Test Outlook Connection",
        "run": lambda _vals: (
            (res := integrations.test_connection("outlook"))["connected"],
            res.get("error") or res.get("detail") or res["state"],
        ),
    },
}
