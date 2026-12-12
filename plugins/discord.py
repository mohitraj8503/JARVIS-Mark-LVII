"""JARVIS plugin — Discord Bot & Webhook API integration."""

from __future__ import annotations

from core import confirm, connectors, integrations, outcome


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters or {}
        action = str(p.get("action") or "status").strip().lower()
        channel_id = str(p.get("channel_id") or "").strip()
        content = str(p.get("content") or p.get("message") or "").strip()
        limit = int(p.get("limit") or 10)

        if action == "status":
            st = integrations.get_status("discord")
            return f"Discord status: {st['state']}. {st.get('detail') or st.get('error') or ''}".strip()

        st = integrations.get_status("discord")
        if st["state"] == integrations.STATE_NOT_CONFIGURED:
            return outcome.failed("discord", "Discord is Not Configured — add a Bot Token or Webhook URL in Settings → Integrations → Discord.")

        if action == "list_guilds":
            guilds = connectors.discord_list_guilds()
            out = "Discord servers:\n" + "\n".join(f"- {g['name']} ({g['id']})" for g in guilds)
            if player is not None:
                try:
                    player.show_content("Discord Servers", out)
                except Exception:
                    pass
            return f"Bot is in {len(guilds)} Discord server(s)."

        if action == "read_messages":
            msgs = connectors.discord_read_messages(channel_id=channel_id, limit=limit)
            if not msgs:
                return "No recent messages in that Discord channel."
            out = "\n".join(f"- [{m['author']}] {m['content']}" for m in msgs)
            if player is not None:
                try:
                    player.show_content("Discord Messages", out)
                except Exception:
                    pass
            return f"Retrieved {len(msgs)} Discord message(s)."

        if action == "send_message":
            if not content:
                return outcome.failed("discord", "Message content is required.")

            def _do_send() -> str:
                try:
                    res = connectors.discord_send_message(content=content, channel_id=channel_id)
                    return outcome.done("discord", message_id=str(res.get("id") or ""), verified=True)
                except Exception as exc:
                    return outcome.failed("discord", f"Discord send failed: {exc}")

            if confirm.pending_title():
                return outcome.ask("discord", "another confirmation is waiting on screen")
            return confirm.request(
                key="discord",
                title="Send Discord message",
                detail=f"Channel: {channel_id or '(default/webhook)'}\nMessage: {content[:200]}",
                run=_do_send,
            )

        return outcome.failed("discord", f"Unknown Discord action: {action}")
    except Exception as exc:
        return outcome.failed("discord", f"Discord error: {exc}")


PLUGIN = {
    "name": "discord",
    "description": "List Discord servers, read channel messages, and send confirmed Discord messages via Bot or Webhook.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "enum": ["status", "list_guilds", "read_messages", "send_message"]},
            "channel_id": {"type": "STRING", "description": "Discord channel ID."},
            "content": {"type": "STRING", "description": "Message text to post."},
            "limit": {"type": "INTEGER", "description": "Max messages to read."},
        },
        "required": ["action"],
    },
    "tier": "extra",
    "brief": "Read Discord channels and send confirmed messages.",
}

PLUGIN_SETTINGS = {
    "namespace": "discord",
    "title": "Discord",
    "fields": [
        {"key": "default_channel_id", "type": "text", "label": "Default Channel ID"},
    ],
    "action": {
        "label": "Test Discord Connection",
        "run": lambda _vals: (
            (res := integrations.test_connection("discord"))["connected"],
            res.get("error") or res.get("detail") or res["state"],
        ),
    },
}
