"""JARVIS plugin — Slack Web API integration (channels, messages, confirmed posts)."""

from __future__ import annotations

from core import confirm, connectors, integrations, outcome


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters or {}
        action = str(p.get("action") or "status").strip().lower()
        channel = str(p.get("channel") or "").strip()
        text = str(p.get("text") or p.get("message") or "").strip()
        limit = int(p.get("limit") or 10)

        if action == "status":
            st = integrations.get_status("slack")
            return f"Slack status: {st['state']}. {st.get('detail') or st.get('error') or ''}".strip()

        st = integrations.get_status("slack")
        if st["state"] == integrations.STATE_NOT_CONFIGURED:
            return outcome.failed("slack", "Slack is Not Configured — add your Bot Token in Settings → Integrations → Slack.")

        if action == "list_channels":
            chans = connectors.slack_list_channels(limit=limit)
            if not chans:
                return "No Slack channels found."
            out = "Slack channels:\n" + "\n".join(f"- #{c['name']} ({c['id']})" for c in chans)
            if player is not None:
                try:
                    player.show_content("Slack Channels", out)
                except Exception:
                    pass
            return f"Found {len(chans)} Slack channel(s)."

        if action == "read_messages":
            msgs = connectors.slack_read_messages(channel=channel, limit=limit)
            if not msgs:
                return "No recent messages in that Slack channel."
            out = "\n".join(f"- [{m['user'] or 'bot'}] {m['text']}" for m in msgs)
            if player is not None:
                try:
                    player.show_content("Slack Messages", out)
                except Exception:
                    pass
            return f"Retrieved {len(msgs)} Slack message(s)."

        if action == "send_message":
            if not text:
                return outcome.failed("slack", "Message text is required.")

            def _do_send() -> str:
                try:
                    res = connectors.slack_send_message(text=text, channel=channel)
                    return outcome.done("slack", channel=res.get("channel", channel), ts=res.get("ts", ""), verified=True)
                except Exception as exc:
                    return outcome.failed("slack", f"Slack send failed: {exc}")

            if confirm.pending_title():
                return outcome.ask("slack", "another confirmation is waiting on screen")
            return confirm.request(
                key="slack",
                title=f"Send Slack message to {channel or 'default channel'}",
                detail=f"Channel: {channel or '(default)'}\nMessage: {text[:200]}",
                run=_do_send,
            )

        return outcome.failed("slack", f"Unknown Slack action: {action}")
    except Exception as exc:
        return outcome.failed("slack", f"Slack error: {exc}")


PLUGIN = {
    "name": "slack",
    "description": "List Slack channels, read channel history, and send confirmed Slack messages.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "enum": ["status", "list_channels", "read_messages", "send_message"]},
            "channel": {"type": "STRING", "description": "Slack channel ID (e.g. C01234567)."},
            "text": {"type": "STRING", "description": "Message text for send_message."},
            "limit": {"type": "INTEGER", "description": "Max items to return."},
        },
        "required": ["action"],
    },
    "tier": "extra",
    "brief": "List channels, read messages, and send confirmed Slack posts.",
}

PLUGIN_SETTINGS = {
    "namespace": "slack",
    "title": "Slack",
    "fields": [
        {"key": "default_channel", "type": "text", "label": "Default Channel ID"},
    ],
    "action": {
        "label": "Test Slack Connection",
        "run": lambda _vals: (
            (res := integrations.test_connection("slack"))["connected"],
            res.get("error") or res.get("detail") or res["state"],
        ),
    },
}
