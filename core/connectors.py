"""Nine additional JARVIS integration connectors built on core.plugin_framework.

Connectors:
  - notion   : Notion API (search, read page, create page, append blocks)
  - slack    : Slack Web API (auth.test, channels, history, post message)
  - telegram : Telegram Bot API (getMe, sendMessage, paired remote bridge)
  - discord  : Discord Bot / Webhook API (users/@me, guilds, messages, send)
  - outlook  : Microsoft Graph API (PKCE OAuth2 / Bearer, mail & calendar)
  - github   : GitHub REST API (user, repos, issues, create issue)
  - spotify  : Spotify Web API (PKCE OAuth2 / refresh token, player & control)
  - youtube  : YouTube Data API v3 / Google OAuth + transcript/HUD support
  - browser  : Playwright / CDP Browser Connector (health check, navigate, extract)
"""

from __future__ import annotations

import base64
import concurrent.futures
import hashlib
import http.server
import importlib.util
import json
import os
import secrets
import shutil
import threading
import time
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse

from core.plugin_framework import (
    BasePlugin,
    CredentialField,
    RateLimitConfig,
    RetryConfig,
)
from memory import config_manager


def _integ():
    from core import integrations
    return integrations


# ── Shared PKCE Browser OAuth Helper (Outlook & Spotify) ──────────────────────

def _run_local_oauth_callback(
    auth_base: str,
    params: dict[str, str],
    *,
    bind_host: str = "127.0.0.1",
    port: int = 0,
    callback_path: str = "/callback",
    timeout_seconds: int = 120,
) -> tuple[str, str]:
    """Open system browser for OAuth2 consent and capture (?code=..., state) locally."""
    from core import platform_adapter

    result: dict[str, str] = {}
    done = threading.Event()
    expected_state = params.get("state", "")

    class _Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            parsed = urlparse(self.path)
            if parsed.path != callback_path:
                self.send_response(404)
                self.end_headers()
                return
            qs = parse_qs(parsed.query)
            result["code"] = (qs.get("code") or [""])[0]
            result["state"] = (qs.get("state") or [""])[0]
            result["error"] = (qs.get("error_description") or qs.get("error") or [""])[0]

            body = (
                "<html><body style='font-family:sans-serif;padding:24px;background:#0f172a;color:#e2e8f0'>"
                "<h2>JARVIS Authorization Complete</h2>"
                "<p>You can close this browser tab and return to JARVIS.</p></body></html>"
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            done.set()

        def log_message(self, format, *args):  # noqa: A002
            return

    server = http.server.HTTPServer((bind_host, port), _Handler)
    actual_port = server.server_address[1]
    redirect_uri = f"http://{bind_host}:{actual_port}{callback_path}"
    full_params = dict(params)
    full_params.setdefault("redirect_uri", redirect_uri)
    auth_url = f"{auth_base}?{urlencode(full_params)}"

    srv_thread = threading.Thread(target=server.serve_forever, daemon=True)
    srv_thread.start()
    try:
        adapter = platform_adapter.get_adapter()
        ok, detail = adapter.open_url(auth_url)
        if not ok:
            raise RuntimeError(f"Could not open browser for OAuth: {detail}")
        if not done.wait(timeout=max(10, timeout_seconds)):
            raise TimeoutError("OAuth sign-in timed out waiting for browser callback.")
    finally:
        server.shutdown()
        server.server_close()

    if result.get("error"):
        raise PermissionError(result["error"])
    if expected_state and result.get("state") != expected_state:
        raise PermissionError("OAuth state mismatch (possible CSRF).")
    code = result.get("code") or ""
    if not code:
        raise PermissionError("OAuth callback did not return an authorization code.")
    return code, full_params["redirect_uri"]


def _pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


# ── Shared Token-Based Connector Base ─────────────────────────────────────────

class _ConnectorBasePlugin(BasePlugin):
    """Shared persistence, vault secret handling, and error mapping for connectors."""

    rate_limit_config = RateLimitConfig(requests_per_minute=60, burst=10)
    retry_config = RetryConfig(max_attempts=3, base_delay_sec=0.25, max_delay_sec=3.0)

    def _cfg(self) -> dict[str, Any]:
        return config_manager.get_plugin_config(self.namespace())

    def _sec(self) -> dict[str, Any]:
        return _integ()._vault.load_secret(self.id) or {}

    def _val(self, key: str, env_var: str = "") -> str:
        field_obj = next((f for f in self.credential_fields if f.key == key), None)
        if field_obj and field_obj.secret:
            v = self._sec().get(key)
        else:
            v = self._cfg().get(key)
        if v not in (None, ""):
            return str(v).strip()
        if env_var:
            return str(os.environ.get(env_var) or "").strip()
        if field_obj and field_obj.env_var:
            return str(os.environ.get(field_obj.env_var) or "").strip()
        return ""

    def _bool_val(self, key: str, default: bool = False) -> bool:
        raw = self._cfg().get(key)
        if raw is None:
            return default
        if isinstance(raw, bool):
            return raw
        return str(raw).strip().lower() in ("1", "true", "yes", "on")

    def is_configured(self) -> tuple[bool, str]:
        missing = []
        for f in self.credential_fields:
            if f.required and not self._val(f.key, f.env_var):
                missing.append(f.label)
        if missing:
            return False, f"Missing required {self.name} settings: {', '.join(missing)}."
        return True, ""

    def has_token(self) -> bool:
        for f in self.credential_fields:
            if f.secret and self._val(f.key, f.env_var):
                return True
        return False

    def configure(self, values: dict[str, Any]) -> dict[str, Any]:
        integ = _integ()
        cfg_patch: dict[str, Any] = {}
        sec_patch = dict(self._sec())
        sec_changed = False

        for f in self.credential_fields:
            if f.key not in values:
                continue
            raw = values.get(f.key)
            if f.secret:
                sval = str(raw or "").strip()
                if sval:
                    sec_patch[f.key] = sval
                    sec_changed = True
            elif f.field_type == "boolean":
                cfg_patch[f.key] = bool(raw)
            else:
                cfg_patch[f.key] = str(raw or "").strip()

        if cfg_patch:
            config_manager.save_plugin_config(self.namespace(), cfg_patch)
        if sec_changed and sec_patch:
            integ._vault.save_secret(self.id, sec_patch)

        configured, missing_msg = self.is_configured()
        if not configured:
            return integ._update_persisted(
                self.id,
                state=integ.STATE_NOT_CONFIGURED,
                verified=False,
                detail=missing_msg,
                error=missing_msg,
            )
        return integ._update_persisted(
            self.id,
            state=integ.STATE_DISCONNECTED,
            verified=False,
            detail=f"{self.name} configuration saved. Click Test Connection to verify.",
            error="",
        )

    def connect(self, **kwargs: Any) -> dict[str, Any]:
        if kwargs:
            self.configure(kwargs)
        return self.health_check()

    def disconnect(self) -> dict[str, Any]:
        integ = _integ()
        integ._vault.delete_secret(self.id)
        configured, missing_msg = self.is_configured()
        return integ._update_persisted(
            self.id,
            state=integ.STATE_DISCONNECTED if configured else integ.STATE_NOT_CONFIGURED,
            verified=False,
            account="",
            detail="Disconnected and stored credentials removed." if configured else missing_msg,
            error="" if configured else missing_msg,
            last_checked=integ._now_iso(),
            permissions=[],
        )

    def status(self) -> dict[str, Any]:
        return _integ().get_status(self.id)

    def _perform_health_check(self) -> dict[str, Any]:
        raise NotImplementedError

    def health_check(self) -> dict[str, Any]:
        integ = _integ()
        if integ._is_test_mock_enabled() and self.id in integ._MOCK_HANDLERS:
            return integ._MOCK_HANDLERS[self.id]("test")

        configured, missing_msg = self.is_configured()
        if not configured:
            return integ._update_persisted(
                self.id,
                state=integ.STATE_NOT_CONFIGURED,
                verified=False,
                detail=missing_msg,
                error=missing_msg,
                last_checked=integ._now_iso(),
            )
        if not self.has_token():
            return integ._update_persisted(
                self.id,
                state=integ.STATE_DISCONNECTED,
                verified=False,
                detail="No authenticated credentials stored.",
                error="Not authenticated yet. Click Connect or Configure first.",
                last_checked=integ._now_iso(),
            )
        try:
            return self._perform_health_check()
        except Exception as exc:
            return integ._update_persisted(
                self.id,
                state=integ.STATE_CONNECTION_ERROR,
                verified=False,
                detail=f"Could not reach {self.name}.",
                error=str(exc)[:260],
                last_checked=integ._now_iso(),
            )


# ── 1. Notion ─────────────────────────────────────────────────────────────────

class NotionPlugin(_ConnectorBasePlugin):
    id = "notion"
    name = "Notion"
    domain = "api.notion.com"
    description = "Search Notion pages and databases, read page content, and create confirmed notes."
    category = "Productivity"
    auth_kind = "bearer_token"
    plugin_tool_name = "notion"
    config_namespace = "notion"
    scopes = ("read_content", "insert_content")
    setup_hint = "Create an Internal Integration at notion.so/my-integrations, copy the secret token, and share target pages with it."
    sample_action_label = "Verify Action: Search Notion Workspace"
    credential_fields = (
        CredentialField("api_key", "Notion Integration Secret *", "password", required=True, secret=True, placeholder="ntn_... or secret_...", env_var="NOTION_API_KEY"),
        CredentialField("default_database_id", "Default Database / Page ID", "text", placeholder="Optional 32-char UUID", env_var="NOTION_DATABASE_ID"),
        CredentialField("api_version", "Notion API Version", "text", default="2022-06-28"),
    )

    def _headers(self) -> dict[str, str]:
        tok = self._val("api_key", "NOTION_API_KEY")
        if not tok:
            raise PermissionError("Notion API key is not configured.")
        ver = self._val("api_version") or "2022-06-28"
        return {
            "Authorization": f"Bearer {tok}",
            "Notion-Version": ver,
            "Content-Type": "application/json",
        }

    def _perform_health_check(self) -> dict[str, Any]:
        integ = _integ()
        resp = self.http_request("GET", "https://api.notion.com/v1/users/me", headers=self._headers(), timeout=12)
        if resp.status_code == 200:
            data = resp.json()
            bot_name = str(data.get("name") or "Notion Bot")
            ws = str(((data.get("bot") or {}).get("workspace_name")) or "")
            acct = f"{bot_name} ({ws})" if ws else bot_name
            return integ._update_persisted(
                self.id,
                state=integ.STATE_CONNECTED,
                verified=True,
                account=acct,
                detail=f"Verified Notion API access for {acct}.",
                error="",
                last_checked=integ._now_iso(),
                permissions=list(self.scopes),
            )
        st, err = integ._classify_http_failure(self.id, resp.status_code, resp.text)
        return integ._update_persisted(
            self.id, state=st, verified=False, detail="Notion API verification failed.",
            error=err, last_checked=integ._now_iso(),
        )

    def verify_action(self, **kwargs: Any) -> dict[str, Any]:
        items = notion_search(query=str(kwargs.get("query") or ""), page_size=5)
        titles = [f"- {i['title']} ({i['object']})" for i in items]
        summary = (
            f"Found {len(items)} Notion item(s):\n" + "\n".join(titles)
            if items else "Notion connected; 0 shared pages/databases found yet (share a page with your integration)."
        )
        return {"ok": True, "action": "notion_search", "summary": summary, "data": items, "status": self.status()}


def notion_search(query: str = "", page_size: int = 8) -> list[dict[str, str]]:
    integ = _integ()
    p: NotionPlugin = integ.PLUGIN_FRAMEWORK.get("notion")  # type: ignore[assignment]
    payload: dict[str, Any] = {"page_size": max(1, min(20, int(page_size)))}
    if query.strip():
        payload["query"] = query.strip()
    resp = p.http_request("POST", "https://api.notion.com/v1/search", headers=p._headers(), json=payload, timeout=15)
    if resp.status_code != 200:
        st, err = integ._classify_http_failure("notion", resp.status_code, resp.text)
        integ._update_persisted("notion", state=st, verified=False, error=err, last_checked=integ._now_iso())
        raise RuntimeError(err)
    out = []
    for item in resp.json().get("results") or []:
        title = item.get("id", "")
        props = item.get("properties") or {}
        for prop in props.values():
            if isinstance(prop, dict) and prop.get("type") == "title":
                parts = [t.get("plain_text", "") for t in (prop.get("title") or [])]
                if "".join(parts).strip():
                    title = "".join(parts).strip()
                    break
        if title == item.get("id", "") and item.get("title"):
            title = "".join(t.get("plain_text", "") for t in item["title"]) or title
        out.append({
            "id": item.get("id", ""),
            "object": item.get("object", "page"),
            "title": title,
            "url": item.get("url", ""),
        })
    return out


def notion_read_page(page_id: str) -> dict[str, Any]:
    integ = _integ()
    p: NotionPlugin = integ.PLUGIN_FRAMEWORK.get("notion")  # type: ignore[assignment]
    pid = page_id.strip()
    resp = p.http_request("GET", f"https://api.notion.com/v1/blocks/{pid}/children", headers=p._headers(), params={"page_size": 50}, timeout=15)
    if resp.status_code != 200:
        _, err = integ._classify_http_failure("notion", resp.status_code, resp.text)
        raise RuntimeError(err)
    lines = []
    for blk in resp.json().get("results") or []:
        btype = blk.get("type", "")
        bobj = blk.get(btype) or {}
        rich = bobj.get("rich_text") or []
        txt = "".join(r.get("plain_text", "") for r in rich).strip()
        if txt:
            lines.append(txt)
    return {"id": pid, "text": "\n".join(lines)}


def notion_create_page(parent_id: str, title: str, content: str = "") -> dict[str, Any]:
    integ = _integ()
    p: NotionPlugin = integ.PLUGIN_FRAMEWORK.get("notion")  # type: ignore[assignment]
    pid = (parent_id or p._val("default_database_id", "NOTION_DATABASE_ID")).strip()
    if not pid:
        raise ValueError("Provide a Notion parent page_id or database_id.")
    body: dict[str, Any] = {
        "parent": {"page_id": pid},
        "properties": {"title": {"title": [{"text": {"content": title}}]}},
    }
    if content.strip():
        body["children"] = [{
            "object": "block",
            "type": "paragraph",
            "paragraph": {"rich_text": [{"type": "text", "text": {"content": content[:1900]}}]},
        }]
    resp = p.http_request("POST", "https://api.notion.com/v1/pages", headers=p._headers(), json=body, timeout=15)
    if resp.status_code not in (200, 201):
        _, err = integ._classify_http_failure("notion", resp.status_code, resp.text)
        raise RuntimeError(err)
    return resp.json()


# ── 2. Slack ──────────────────────────────────────────────────────────────────

class SlackPlugin(_ConnectorBasePlugin):
    id = "slack"
    name = "Slack"
    domain = "slack.com"
    description = "List Slack channels, read recent messages, and post confirmed workspace updates."
    category = "Messaging"
    auth_kind = "bot_token"
    plugin_tool_name = "slack"
    config_namespace = "slack"
    scopes = ("channels:read", "channels:history", "chat:write")
    setup_hint = "Create a Slack App at api.slack.com/apps, add Bot Token Scopes (channels:read, chat:write), install to workspace, and paste the xoxb- token."
    sample_action_label = "Verify Action: List Slack Channels"
    credential_fields = (
        CredentialField("bot_token", "Slack Bot Token *", "password", required=True, secret=True, placeholder="xoxb-...", env_var="SLACK_BOT_TOKEN"),
        CredentialField("default_channel", "Default Channel ID", "text", placeholder="e.g. C0123456789", env_var="SLACK_DEFAULT_CHANNEL"),
    )

    def _headers(self) -> dict[str, str]:
        tok = self._val("bot_token", "SLACK_BOT_TOKEN")
        if not tok:
            raise PermissionError("Slack Bot Token is not configured.")
        return {"Authorization": f"Bearer {tok}", "Content-Type": "application/json; charset=utf-8"}

    def _perform_health_check(self) -> dict[str, Any]:
        integ = _integ()
        resp = self.http_request("POST", "https://slack.com/api/auth.test", headers=self._headers(), timeout=12)
        if resp.status_code != 200:
            st, err = integ._classify_http_failure(self.id, resp.status_code, resp.text)
            return integ._update_persisted(self.id, state=st, verified=False, detail="Slack API failed.", error=err, last_checked=integ._now_iso())
        data = resp.json()
        if data.get("ok"):
            team = str(data.get("team") or "Workspace")
            user = str(data.get("user") or "bot")
            acct = f"{user} @ {team}"
            return integ._update_persisted(
                self.id,
                state=integ.STATE_CONNECTED,
                verified=True,
                account=acct,
                detail=f"Verified Slack workspace '{team}' as {user}.",
                error="",
                last_checked=integ._now_iso(),
                permissions=list(self.scopes),
            )
        err_code = str(data.get("error") or "unknown_error")
        if err_code in ("invalid_auth", "token_revoked", "account_inactive", "not_authed"):
            st = integ.STATE_AUTH_EXPIRED
        elif err_code in ("missing_scope", "not_allowed_token_type"):
            st = integ.STATE_PERMISSION_REQUIRED
        else:
            st = integ.STATE_CONNECTION_ERROR
        return integ._update_persisted(
            self.id, state=st, verified=False, detail="Slack auth.test failed.",
            error=f"Slack API error: {err_code}", last_checked=integ._now_iso(),
        )

    def verify_action(self, **kwargs: Any) -> dict[str, Any]:
        chans = slack_list_channels(limit=8)
        summary = (
            f"Listed {len(chans)} Slack channel(s): " + ", ".join(f"#{c['name']} ({c['id']})" for c in chans[:5])
            if chans else "Slack connected; 0 public channels returned."
        )
        return {"ok": True, "action": "slack_list_channels", "summary": summary, "data": chans, "status": self.status()}


def slack_list_channels(limit: int = 15) -> list[dict[str, str]]:
    integ = _integ()
    p: SlackPlugin = integ.PLUGIN_FRAMEWORK.get("slack")  # type: ignore[assignment]
    resp = p.http_request(
        "GET",
        "https://slack.com/api/conversations.list",
        headers=p._headers(),
        params={"types": "public_channel,private_channel", "limit": max(1, min(50, int(limit)))},
        timeout=15,
    )
    if resp.status_code != 200:
        _, err = integ._classify_http_failure("slack", resp.status_code, resp.text)
        raise RuntimeError(err)
    data = resp.json()
    if not data.get("ok"):
        raise RuntimeError(f"Slack API error: {data.get('error', 'unknown')}")
    return [{"id": c["id"], "name": c.get("name", c["id"])} for c in (data.get("channels") or []) if c.get("id")]


def slack_read_messages(channel: str = "", limit: int = 10) -> list[dict[str, str]]:
    integ = _integ()
    p: SlackPlugin = integ.PLUGIN_FRAMEWORK.get("slack")  # type: ignore[assignment]
    ch = (channel or p._val("default_channel", "SLACK_DEFAULT_CHANNEL")).strip()
    if not ch:
        raise ValueError("Provide a Slack channel ID or configure Default Channel ID.")
    resp = p.http_request(
        "GET",
        "https://slack.com/api/conversations.history",
        headers=p._headers(),
        params={"channel": ch, "limit": max(1, min(25, int(limit)))},
        timeout=15,
    )
    data = resp.json()
    if not data.get("ok"):
        raise RuntimeError(f"Slack API error: {data.get('error', 'unknown')}")
    return [{"ts": m.get("ts", ""), "user": m.get("user", ""), "text": m.get("text", "")} for m in (data.get("messages") or [])]


def slack_send_message(text: str, channel: str = "") -> dict[str, Any]:
    integ = _integ()
    p: SlackPlugin = integ.PLUGIN_FRAMEWORK.get("slack")  # type: ignore[assignment]
    ch = (channel or p._val("default_channel", "SLACK_DEFAULT_CHANNEL")).strip()
    if not ch:
        raise ValueError("Provide a Slack channel ID or configure Default Channel ID.")
    resp = p.http_request(
        "POST",
        "https://slack.com/api/chat.postMessage",
        headers=p._headers(),
        json={"channel": ch, "text": text},
        timeout=15,
    )
    data = resp.json()
    if not data.get("ok"):
        raise RuntimeError(f"Slack API error: {data.get('error', 'unknown')}")
    return data


# ── 3. Telegram ───────────────────────────────────────────────────────────────

class TelegramPlugin(_ConnectorBasePlugin):
    id = "telegram"
    name = "Telegram"
    domain = "api.telegram.org"
    description = "Verify Telegram Bot API connectivity, send confirmed messages, and pair remote chat."
    category = "Messaging"
    auth_kind = "bot_token"
    plugin_tool_name = "telegram_remote"
    config_namespace = "telegram_remote"
    scopes = ("bot_messaging", "remote_pairing")
    setup_hint = "Create a bot with @BotFather on Telegram, paste the Bot Token, and optionally set a default Chat ID or pairing code."
    sample_action_label = "Verify Action: Inspect Bot Identity (getMe)"
    credential_fields = (
        CredentialField("bot_token", "Telegram Bot Token *", "password", required=True, secret=True, placeholder="123456:ABC-DEF...", env_var="TELEGRAM_BOT_TOKEN"),
        CredentialField("default_chat_id", "Default Chat ID", "text", placeholder="Numeric chat ID (optional)", env_var="TELEGRAM_CHAT_ID"),
        CredentialField("pairing_code", "One-time Pairing Code", "password", secret=True, placeholder="Optional code for /pair"),
        CredentialField("relay_replies", "Relay assistant replies", "boolean", default=True),
    )

    def _val(self, key: str, env_var: str = "") -> str:
        # Also read legacy config_manager plaintext slot if existing user configured via old overlay
        v = super()._val(key, env_var)
        if not v:
            legacy = str(self._cfg().get(key) or "").strip()
            if legacy:
                return legacy
        return v

    def has_token(self) -> bool:
        return bool(self._val("bot_token", "TELEGRAM_BOT_TOKEN"))

    def disconnect(self) -> dict[str, Any]:
        config_manager.save_plugin_config("telegram_remote", {"bot_token": ""})
        return super().disconnect()

    def configure(self, values: dict[str, Any]) -> dict[str, Any]:
        res = super().configure(values)
        # Keep non-secret pairing_code synced if telegram_remote expects it in config_manager
        if values.get("pairing_code"):
            config_manager.save_plugin_config("telegram_remote", {"pairing_code": str(values["pairing_code"]).strip()})
        return res

    def _perform_health_check(self) -> dict[str, Any]:
        integ = _integ()
        token = "".join(self._val("bot_token", "TELEGRAM_BOT_TOKEN").split())
        resp = self.http_request("GET", f"https://api.telegram.org/bot{token}/getMe", timeout=12)
        if resp.status_code == 200:
            data = resp.json()
            if data.get("ok"):
                bot = data.get("result") or {}
                uname = str(bot.get("username") or bot.get("first_name") or "Bot")
                acct = f"@{uname}" if bot.get("username") else uname
                return integ._update_persisted(
                    self.id,
                    state=integ.STATE_CONNECTED,
                    verified=True,
                    account=acct,
                    detail=f"Verified Telegram Bot API ({acct}, id={bot.get('id', '')}).",
                    error="",
                    last_checked=integ._now_iso(),
                    permissions=list(self.scopes),
                )
        st, err = integ._classify_http_failure(self.id, resp.status_code, resp.text)
        return integ._update_persisted(
            self.id, state=st, verified=False, detail="Telegram Bot API verification failed.",
            error=err, last_checked=integ._now_iso(),
        )

    def verify_action(self, **kwargs: Any) -> dict[str, Any]:
        st = self.health_check()
        if not st.get("connected"):
            raise RuntimeError(st.get("error") or st.get("detail") or "Telegram is not connected.")
        chat_id = str(kwargs.get("chat_id") or self._val("default_chat_id", "TELEGRAM_CHAT_ID") or "").strip()
        if chat_id and kwargs.get("send_test"):
            msg = str(kwargs.get("message") or "JARVIS Telegram integration verification test.")
            res = telegram_send_message(chat_id, msg)
            mid = ((res.get("result") or {}).get("message_id")) or ""
            return {"ok": True, "action": "telegram_send", "summary": f"Sent Telegram message to {chat_id} (message_id={mid}).", "data": res, "status": self.status()}
        return {"ok": True, "action": "telegram_get_me", "summary": st.get("detail") or "Verified Telegram Bot API.", "data": st, "status": st}


def telegram_send_message(chat_id: str, text: str) -> dict[str, Any]:
    integ = _integ()
    p: TelegramPlugin = integ.PLUGIN_FRAMEWORK.get("telegram")  # type: ignore[assignment]
    token = "".join(p._val("bot_token", "TELEGRAM_BOT_TOKEN").split())
    if not token:
        raise PermissionError("Telegram bot token is not configured.")
    cid = (chat_id or p._val("default_chat_id", "TELEGRAM_CHAT_ID")).strip()
    if not cid:
        raise ValueError("Provide a Telegram chat_id or configure Default Chat ID.")
    resp = p.http_request(
        "POST",
        f"https://api.telegram.org/bot{token}/sendMessage",
        json={"chat_id": cid, "text": text},
        timeout=15,
    )
    if resp.status_code != 200 or not resp.json().get("ok"):
        _, err = integ._classify_http_failure("telegram", resp.status_code, resp.text)
        raise RuntimeError(err)
    return resp.json()


# ── 4. Discord ────────────────────────────────────────────────────────────────

class DiscordPlugin(_ConnectorBasePlugin):
    id = "discord"
    name = "Discord"
    domain = "discord.com"
    description = "Verify Discord Bot or Webhook connectivity, read channel messages, and send confirmed updates."
    category = "Messaging"
    auth_kind = "bot_or_webhook"
    plugin_tool_name = "discord"
    config_namespace = "discord"
    scopes = ("bot", "messages.read", "send_messages")
    setup_hint = "Paste a Discord Bot Token (discord.com/developers) and/or a Discord Channel Webhook URL."
    sample_action_label = "Verify Action: Inspect Bot / Webhook"
    credential_fields = (
        CredentialField("bot_token", "Discord Bot Token", "password", secret=True, placeholder="Bot token (optional if using webhook)", env_var="DISCORD_BOT_TOKEN"),
        CredentialField("webhook_url", "Discord Webhook URL", "password", secret=True, placeholder="https://discord.com/api/webhooks/...", env_var="DISCORD_WEBHOOK_URL"),
        CredentialField("default_channel_id", "Default Channel ID", "text", placeholder="Optional channel ID for bot messages", env_var="DISCORD_DEFAULT_CHANNEL_ID"),
    )

    def is_configured(self) -> tuple[bool, str]:
        if self._val("bot_token", "DISCORD_BOT_TOKEN") or self._val("webhook_url", "DISCORD_WEBHOOK_URL"):
            return True, ""
        return False, "Missing Discord Bot Token or Discord Webhook URL."

    def _perform_health_check(self) -> dict[str, Any]:
        integ = _integ()
        bot_tok = self._val("bot_token", "DISCORD_BOT_TOKEN")
        hook_url = self._val("webhook_url", "DISCORD_WEBHOOK_URL")

        if bot_tok:
            resp = self.http_request(
                "GET",
                "https://discord.com/api/v10/users/@me",
                headers={"Authorization": f"Bot {bot_tok}"},
                timeout=12,
            )
            if resp.status_code == 200:
                data = resp.json()
                acct = f"{data.get('username', 'Bot')}#{data.get('discriminator', '0')}"
                return integ._update_persisted(
                    self.id,
                    state=integ.STATE_CONNECTED,
                    verified=True,
                    account=acct,
                    detail=f"Verified Discord Bot API ({acct}).",
                    error="",
                    last_checked=integ._now_iso(),
                    permissions=list(self.scopes),
                )
            st, err = integ._classify_http_failure(self.id, resp.status_code, resp.text)
            return integ._update_persisted(self.id, state=st, verified=False, detail="Discord Bot check failed.", error=err, last_checked=integ._now_iso())

        resp = self.http_request("GET", hook_url, timeout=12)
        if resp.status_code == 200:
            data = resp.json()
            name = str(data.get("name") or "Discord Webhook")
            ch_id = str(data.get("channel_id") or "")
            return integ._update_persisted(
                self.id,
                state=integ.STATE_CONNECTED,
                verified=True,
                account=name,
                detail=f"Verified Discord Webhook '{name}' (channel {ch_id}).",
                error="",
                last_checked=integ._now_iso(),
                permissions=["webhook.incoming"],
            )
        st, err = integ._classify_http_failure(self.id, resp.status_code, resp.text)
        return integ._update_persisted(self.id, state=st, verified=False, detail="Discord Webhook check failed.", error=err, last_checked=integ._now_iso())

    def verify_action(self, **kwargs: Any) -> dict[str, Any]:
        bot_tok = self._val("bot_token", "DISCORD_BOT_TOKEN")
        if bot_tok:
            guilds = discord_list_guilds()
            summary = f"Bot belongs to {len(guilds)} Discord server(s): " + ", ".join(g["name"] for g in guilds[:5])
            return {"ok": True, "action": "discord_list_guilds", "summary": summary, "data": guilds, "status": self.status()}
        st = self.health_check()
        if not st.get("connected"):
            raise RuntimeError(st.get("error") or "Discord webhook verification failed.")
        return {"ok": True, "action": "discord_webhook_check", "summary": st.get("detail") or "Discord webhook verified.", "data": st, "status": st}


def discord_list_guilds() -> list[dict[str, str]]:
    integ = _integ()
    p: DiscordPlugin = integ.PLUGIN_FRAMEWORK.get("discord")  # type: ignore[assignment]
    tok = p._val("bot_token", "DISCORD_BOT_TOKEN")
    if not tok:
        raise PermissionError("Discord Bot Token is required to list servers.")
    resp = p.http_request("GET", "https://discord.com/api/v10/users/@me/guilds", headers={"Authorization": f"Bot {tok}"}, timeout=15)
    if resp.status_code != 200:
        _, err = integ._classify_http_failure("discord", resp.status_code, resp.text)
        raise RuntimeError(err)
    return [{"id": g["id"], "name": g.get("name", g["id"])} for g in resp.json() if isinstance(g, dict) and g.get("id")]


def discord_read_messages(channel_id: str = "", limit: int = 10) -> list[dict[str, str]]:
    integ = _integ()
    p: DiscordPlugin = integ.PLUGIN_FRAMEWORK.get("discord")  # type: ignore[assignment]
    tok = p._val("bot_token", "DISCORD_BOT_TOKEN")
    ch = (channel_id or p._val("default_channel_id", "DISCORD_DEFAULT_CHANNEL_ID")).strip()
    if not tok or not ch:
        raise PermissionError("Discord Bot Token and Channel ID are required to read messages.")
    resp = p.http_request(
        "GET",
        f"https://discord.com/api/v10/channels/{ch}/messages",
        headers={"Authorization": f"Bot {tok}"},
        params={"limit": max(1, min(25, int(limit)))},
        timeout=15,
    )
    if resp.status_code != 200:
        _, err = integ._classify_http_failure("discord", resp.status_code, resp.text)
        raise RuntimeError(err)
    return [
        {"id": m.get("id", ""), "author": (m.get("author") or {}).get("username", ""), "content": m.get("content", "")}
        for m in resp.json() if isinstance(m, dict)
    ]


def discord_send_message(content: str, channel_id: str = "") -> dict[str, Any]:
    integ = _integ()
    p: DiscordPlugin = integ.PLUGIN_FRAMEWORK.get("discord")  # type: ignore[assignment]
    tok = p._val("bot_token", "DISCORD_BOT_TOKEN")
    ch = (channel_id or p._val("default_channel_id", "DISCORD_DEFAULT_CHANNEL_ID")).strip()
    hook = p._val("webhook_url", "DISCORD_WEBHOOK_URL")

    if tok and ch:
        resp = p.http_request(
            "POST",
            f"https://discord.com/api/v10/channels/{ch}/messages",
            headers={"Authorization": f"Bot {tok}", "Content-Type": "application/json"},
            json={"content": content[:2000]},
            timeout=15,
        )
    elif hook:
        resp = p.http_request("POST", hook, params={"wait": "true"}, json={"content": content[:2000]}, timeout=15)
    else:
        raise PermissionError("Configure Discord Bot Token + Channel ID, or a Discord Webhook URL.")

    if resp.status_code not in (200, 201, 204):
        _, err = integ._classify_http_failure("discord", resp.status_code, resp.text)
        raise RuntimeError(err)
    return resp.json() if resp.content else {"ok": True}


# ── 5. Outlook (Microsoft Graph) ──────────────────────────────────────────────

class OutlookPlugin(_ConnectorBasePlugin):
    id = "outlook"
    name = "Outlook"
    domain = "graph.microsoft.com"
    description = "Read unread Outlook emails, inspect calendar events, and send confirmed mail via Microsoft Graph."
    category = "Productivity"
    auth_kind = "microsoft_oauth"
    plugin_tool_name = "outlook"
    config_namespace = "outlook"
    scopes = ("User.Read", "Mail.Read", "Mail.Send", "Calendars.ReadWrite", "offline_access")
    setup_hint = (
        "Register a Public Client app in Microsoft Entra (redirect URI http://localhost), "
        "enter Client ID and click Connect — or paste a Microsoft Graph Access Token directly."
    )
    sample_action_label = "Verify Action: List Unread Outlook Mail"
    credential_fields = (
        CredentialField("client_id", "Microsoft Entra Client ID", "text", placeholder="Application (client) ID for OAuth PKCE", env_var="OUTLOOK_CLIENT_ID"),
        CredentialField("tenant_id", "Tenant ID", "text", default="common", placeholder="common, consumers, or tenant UUID", env_var="OUTLOOK_TENANT_ID"),
        CredentialField("access_token", "Graph Access Token (optional direct paste)", "password", secret=True, placeholder="Optional Bearer token if skipping OAuth", env_var="OUTLOOK_ACCESS_TOKEN"),
    )

    def is_configured(self) -> tuple[bool, str]:
        if self._val("client_id", "OUTLOOK_CLIENT_ID") or self._val("access_token", "OUTLOOK_ACCESS_TOKEN"):
            return True, ""
        return False, "Missing Microsoft Entra Client ID or Microsoft Graph Access Token."

    def has_token(self) -> bool:
        sec = self._sec()
        return bool(sec.get("access_token") or sec.get("refresh_token") or os.environ.get("OUTLOOK_ACCESS_TOKEN"))

    def _get_bearer(self) -> str:
        integ = _integ()
        sec = self._sec()
        tok = str(sec.get("access_token") or os.environ.get("OUTLOOK_ACCESS_TOKEN") or "").strip()
        exp = float(sec.get("expires_at") or 0)
        if tok and (not exp or time.time() < exp - 60):
            return tok
        refresh = str(sec.get("refresh_token") or "").strip()
        cid = self._val("client_id", "OUTLOOK_CLIENT_ID")
        tenant = self._val("tenant_id", "OUTLOOK_TENANT_ID") or "common"
        if refresh and cid:
            resp = self.http_request(
                "POST",
                f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token",
                data={
                    "client_id": cid,
                    "grant_type": "refresh_token",
                    "refresh_token": refresh,
                    "scope": " ".join(self.scopes),
                },
                timeout=15,
            )
            if resp.status_code == 200:
                d = resp.json()
                sec["access_token"] = d["access_token"]
                if d.get("refresh_token"):
                    sec["refresh_token"] = d["refresh_token"]
                sec["expires_at"] = time.time() + int(d.get("expires_in", 3600))
                integ._vault.save_secret(self.id, sec)
                return d["access_token"]
            _, err = integ._classify_http_failure(self.id, resp.status_code, resp.text)
            raise PermissionError(err)
        if tok:
            return tok
        raise PermissionError("Outlook has no valid access token. Click Connect to sign in with Microsoft.")

    def connect(self, **kwargs: Any) -> dict[str, Any]:
        if kwargs:
            self.configure(kwargs)
        integ = _integ()
        if integ._is_test_mock_enabled() and self.id in integ._MOCK_HANDLERS:
            return integ._MOCK_HANDLERS[self.id]("connect")

        if self._val("access_token", "OUTLOOK_ACCESS_TOKEN") and not self._val("client_id", "OUTLOOK_CLIENT_ID"):
            return self.health_check()

        cid = self._val("client_id", "OUTLOOK_CLIENT_ID")
        if not cid:
            return self.health_check()

        tenant = self._val("tenant_id", "OUTLOOK_TENANT_ID") or "common"
        verifier, challenge = _pkce_pair()
        state = secrets.token_urlsafe(24)
        integ._update_persisted(self.id, state=integ.STATE_CONNECTING, verified=False, detail="Waiting for Microsoft sign-in in browser…", error="")
        try:
            code, redirect_uri = _run_local_oauth_callback(
                f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/authorize",
                {
                    "client_id": cid,
                    "response_type": "code",
                    "scope": " ".join(self.scopes),
                    "state": state,
                    "code_challenge": challenge,
                    "code_challenge_method": "S256",
                },
                bind_host="localhost",
                port=0,
                callback_path="/callback",
                timeout_seconds=int(kwargs.get("timeout_seconds", 120)),
            )
            resp = self.http_request(
                "POST",
                f"https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token",
                data={
                    "client_id": cid,
                    "grant_type": "authorization_code",
                    "code": code,
                    "redirect_uri": redirect_uri,
                    "code_verifier": verifier,
                    "scope": " ".join(self.scopes),
                },
                timeout=15,
            )
            if resp.status_code != 200:
                st, err = integ._classify_http_failure(self.id, resp.status_code, resp.text)
                return integ._update_persisted(self.id, state=st, verified=False, detail="Microsoft token exchange failed.", error=err, last_checked=integ._now_iso())
            d = resp.json()
            sec = dict(self._sec())
            sec.update({
                "access_token": d["access_token"],
                "refresh_token": d.get("refresh_token", ""),
                "expires_at": time.time() + int(d.get("expires_in", 3600)),
            })
            integ._vault.save_secret(self.id, sec)
        except Exception as exc:
            return integ._update_persisted(self.id, state=integ.STATE_CONNECTION_ERROR, verified=False, detail="Outlook OAuth flow failed.", error=str(exc)[:260], last_checked=integ._now_iso())

        return self.health_check()

    def _perform_health_check(self) -> dict[str, Any]:
        integ = _integ()
        tok = self._get_bearer()
        resp = self.http_request("GET", "https://graph.microsoft.com/v1.0/me", headers={"Authorization": f"Bearer {tok}"}, timeout=12)
        if resp.status_code == 200:
            data = resp.json()
            acct = str(data.get("mail") or data.get("userPrincipalName") or data.get("displayName") or "Outlook User")
            return integ._update_persisted(
                self.id,
                state=integ.STATE_CONNECTED,
                verified=True,
                account=acct,
                detail=f"Verified Microsoft Graph API for {acct}.",
                error="",
                last_checked=integ._now_iso(),
                permissions=list(self.scopes),
            )
        st, err = integ._classify_http_failure(self.id, resp.status_code, resp.text)
        return integ._update_persisted(self.id, state=st, verified=False, detail="Outlook Graph API check failed.", error=err, last_checked=integ._now_iso())

    def verify_action(self, **kwargs: Any) -> dict[str, Any]:
        msgs = outlook_list_unread(max_results=5)
        lines = [f"- {m['subject']} ({m['from']})" for m in msgs]
        summary = f"Found {len(msgs)} unread Outlook message(s):\n" + "\n".join(lines) if msgs else "Verified Outlook inbox: 0 unread messages."
        return {"ok": True, "action": "outlook_list_unread", "summary": summary, "data": msgs, "status": self.status()}


def outlook_list_unread(max_results: int = 8) -> list[dict[str, str]]:
    integ = _integ()
    p: OutlookPlugin = integ.PLUGIN_FRAMEWORK.get("outlook")  # type: ignore[assignment]
    tok = p._get_bearer()
    resp = p.http_request(
        "GET",
        "https://graph.microsoft.com/v1.0/me/mailFolders/inbox/messages",
        headers={"Authorization": f"Bearer {tok}"},
        params={"$filter": "isRead eq false", "$top": max(1, min(25, int(max_results))), "$select": "id,subject,from,receivedDateTime,bodyPreview"},
        timeout=15,
    )
    if resp.status_code != 200:
        _, err = integ._classify_http_failure("outlook", resp.status_code, resp.text)
        raise RuntimeError(err)
    return [
        {
            "id": m.get("id", ""),
            "subject": m.get("subject", "(no subject)"),
            "from": (((m.get("from") or {}).get("emailAddress") or {}).get("address")) or "",
            "date": m.get("receivedDateTime", ""),
            "snippet": m.get("bodyPreview", ""),
        }
        for m in (resp.json().get("value") or [])
    ]


def outlook_send_email(to: str, subject: str, body: str) -> dict[str, Any]:
    integ = _integ()
    p: OutlookPlugin = integ.PLUGIN_FRAMEWORK.get("outlook")  # type: ignore[assignment]
    tok = p._get_bearer()
    resp = p.http_request(
        "POST",
        "https://graph.microsoft.com/v1.0/me/sendMail",
        headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json"},
        json={
            "message": {
                "subject": subject or "(no subject)",
                "body": {"contentType": "Text", "content": body},
                "toRecipients": [{"emailAddress": {"address": to}}],
            }
        },
        timeout=15,
    )
    if resp.status_code not in (200, 202):
        _, err = integ._classify_http_failure("outlook", resp.status_code, resp.text)
        raise RuntimeError(err)
    return {"ok": True}


# ── 6. GitHub ─────────────────────────────────────────────────────────────────

class GitHubPlugin(_ConnectorBasePlugin):
    id = "github"
    name = "GitHub"
    domain = "api.github.com"
    description = "Inspect GitHub repositories and issues, and create confirmed issues via REST API."
    category = "Developer"
    auth_kind = "pat"
    plugin_tool_name = "github"
    config_namespace = "github"
    scopes = ("repo", "read:user")
    setup_hint = "Generate a Personal Access Token (classic or fine-grained) in GitHub Settings → Developer settings."
    sample_action_label = "Verify Action: List GitHub Repositories"
    credential_fields = (
        CredentialField("token", "GitHub Personal Access Token *", "password", required=True, secret=True, placeholder="ghp_... or github_pat_...", env_var="GITHUB_TOKEN"),
        CredentialField("default_repo", "Default Repository (owner/repo)", "text", placeholder="e.g. octocat/Hello-World", env_var="GITHUB_DEFAULT_REPO"),
        CredentialField("api_base_url", "GitHub API Base URL", "text", default="https://api.github.com"),
    )

    def _base(self) -> str:
        return (self._val("api_base_url") or "https://api.github.com").rstrip("/")

    def _headers(self) -> dict[str, str]:
        tok = self._val("token", "GITHUB_TOKEN")
        if not tok:
            raise PermissionError("GitHub token is not configured.")
        return {
            "Authorization": f"Bearer {tok}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }

    def _perform_health_check(self) -> dict[str, Any]:
        integ = _integ()
        resp = self.http_request("GET", f"{self._base()}/user", headers=self._headers(), timeout=12)
        if resp.status_code == 200:
            data = resp.json()
            login = str(data.get("login") or "github-user")
            rem = resp.headers.get("X-RateLimit-Remaining", "?")
            scopes_hdr = [s.strip() for s in (resp.headers.get("X-OAuth-Scopes") or "").split(",") if s.strip()]
            return integ._update_persisted(
                self.id,
                state=integ.STATE_CONNECTED,
                verified=True,
                account=f"@{login}",
                detail=f"Verified GitHub REST API for @{login} (API rate remaining: {rem}).",
                error="",
                last_checked=integ._now_iso(),
                permissions=scopes_hdr or list(self.scopes),
            )
        st, err = integ._classify_http_failure(self.id, resp.status_code, resp.text)
        return integ._update_persisted(self.id, state=st, verified=False, detail="GitHub API verification failed.", error=err, last_checked=integ._now_iso())

    def verify_action(self, **kwargs: Any) -> dict[str, Any]:
        repos = github_list_repos(limit=5)
        summary = f"Fetched {len(repos)} GitHub repo(s): " + ", ".join(r["full_name"] for r in repos)
        return {"ok": True, "action": "github_list_repos", "summary": summary, "data": repos, "status": self.status()}


def github_list_repos(limit: int = 10) -> list[dict[str, Any]]:
    integ = _integ()
    p: GitHubPlugin = integ.PLUGIN_FRAMEWORK.get("github")  # type: ignore[assignment]
    resp = p.http_request(
        "GET",
        f"{p._base()}/user/repos",
        headers=p._headers(),
        params={"sort": "updated", "per_page": max(1, min(30, int(limit)))},
        timeout=15,
    )
    if resp.status_code != 200:
        _, err = integ._classify_http_failure("github", resp.status_code, resp.text)
        raise RuntimeError(err)
    return [
        {"full_name": r.get("full_name", ""), "private": bool(r.get("private")), "url": r.get("html_url", "")}
        for r in resp.json() if isinstance(r, dict)
    ]


def github_list_issues(repo: str = "", limit: int = 10) -> list[dict[str, Any]]:
    integ = _integ()
    p: GitHubPlugin = integ.PLUGIN_FRAMEWORK.get("github")  # type: ignore[assignment]
    target = (repo or p._val("default_repo", "GITHUB_DEFAULT_REPO")).strip()
    if "/" not in target:
        raise ValueError("Provide a repository in 'owner/repo' format.")
    resp = p.http_request(
        "GET",
        f"{p._base()}/repos/{target}/issues",
        headers=p._headers(),
        params={"state": "open", "per_page": max(1, min(30, int(limit)))},
        timeout=15,
    )
    if resp.status_code != 200:
        _, err = integ._classify_http_failure("github", resp.status_code, resp.text)
        raise RuntimeError(err)
    return [
        {"number": i.get("number"), "title": i.get("title", ""), "state": i.get("state", ""), "url": i.get("html_url", "")}
        for i in resp.json() if isinstance(i, dict)
    ]


def github_create_issue(repo: str, title: str, body: str = "") -> dict[str, Any]:
    integ = _integ()
    p: GitHubPlugin = integ.PLUGIN_FRAMEWORK.get("github")  # type: ignore[assignment]
    target = (repo or p._val("default_repo", "GITHUB_DEFAULT_REPO")).strip()
    if "/" not in target:
        raise ValueError("Provide a repository in 'owner/repo' format.")
    resp = p.http_request(
        "POST",
        f"{p._base()}/repos/{target}/issues",
        headers=p._headers(),
        json={"title": title, "body": body},
        timeout=15,
    )
    if resp.status_code not in (200, 201):
        _, err = integ._classify_http_failure("github", resp.status_code, resp.text)
        raise RuntimeError(err)
    return resp.json()


# ── 7. Spotify ────────────────────────────────────────────────────────────────

class SpotifyPlugin(_ConnectorBasePlugin):
    id = "spotify"
    name = "Spotify"
    domain = "api.spotify.com"
    description = "Verify Spotify Connect account and control playback (play, pause, next, volume)."
    category = "Media"
    auth_kind = "spotify_oauth"
    plugin_tool_name = "spotify_control"
    config_namespace = "spotify_control"
    scopes = ("user-read-playback-state", "user-modify-playback-state", "user-read-currently-playing")
    setup_hint = "Create an app in Spotify Developer Dashboard (redirect URI http://127.0.0.1:8888/callback), enter Client ID & Secret, then click Connect (or paste Refresh Token)."
    sample_action_label = "Verify Action: Check Playback Status"
    credential_fields = (
        CredentialField("client_id", "Spotify Client ID *", "text", required=True, placeholder="From Spotify Developer Dashboard", env_var="SPOTIFY_CLIENT_ID"),
        CredentialField("client_secret", "Spotify Client Secret *", "password", required=True, secret=True, placeholder="Client Secret", env_var="SPOTIFY_CLIENT_SECRET"),
        CredentialField("refresh_token", "Spotify OAuth Refresh Token", "password", secret=True, placeholder="Optional — click Connect to authorize in browser", env_var="SPOTIFY_REFRESH_TOKEN"),
    )

    def _val(self, key: str, env_var: str = "") -> str:
        v = super()._val(key, env_var)
        if not v:
            legacy = str(self._cfg().get(key) or "").strip()
            if legacy:
                return legacy
        return v

    def is_configured(self) -> tuple[bool, str]:
        cid = self._val("client_id", "SPOTIFY_CLIENT_ID")
        csec = self._val("client_secret", "SPOTIFY_CLIENT_SECRET")
        missing = []
        if not cid:
            missing.append("Spotify Client ID")
        if not csec:
            missing.append("Spotify Client Secret")
        if missing:
            return False, "Missing required Spotify settings: " + ", ".join(missing) + "."
        return True, ""

    def has_token(self) -> bool:
        return bool(self._val("refresh_token", "SPOTIFY_REFRESH_TOKEN"))

    def disconnect(self) -> dict[str, Any]:
        config_manager.save_plugin_config("spotify_control", {"refresh_token": ""})
        return super().disconnect()

    def configure(self, values: dict[str, Any]) -> dict[str, Any]:
        res = super().configure(values)
        # Keep spotify_control plaintext fields working if user relies on spotify_control directly
        compat: dict[str, Any] = {}
        for k in ("client_id", "client_secret", "refresh_token"):
            if values.get(k):
                compat[k] = str(values[k]).strip()
        if compat:
            config_manager.save_plugin_config("spotify_control", compat)
        return res

    def _exchange_refresh_token(self) -> str:
        integ = _integ()
        cid = self._val("client_id", "SPOTIFY_CLIENT_ID")
        csec = self._val("client_secret", "SPOTIFY_CLIENT_SECRET")
        refresh = self._val("refresh_token", "SPOTIFY_REFRESH_TOKEN")
        if not (cid and csec and refresh):
            raise PermissionError("Spotify Client ID, Client Secret, and Refresh Token are required.")
        basic = base64.b64encode(f"{cid}:{csec}".encode("utf-8")).decode("ascii")
        resp = self.http_request(
            "POST",
            "https://accounts.spotify.com/api/token",
            headers={"Authorization": f"Basic {basic}"},
            data={"grant_type": "refresh_token", "refresh_token": refresh},
            timeout=15,
        )
        if resp.status_code != 200:
            st, err = integ._classify_http_failure(self.id, resp.status_code, resp.text)
            raise PermissionError(err)
        data = resp.json()
        if data.get("refresh_token"):
            sec = dict(self._sec())
            sec["refresh_token"] = data["refresh_token"]
            integ._vault.save_secret(self.id, sec)
        return data["access_token"]

    def connect(self, **kwargs: Any) -> dict[str, Any]:
        if kwargs:
            self.configure(kwargs)
        integ = _integ()
        if integ._is_test_mock_enabled() and self.id in integ._MOCK_HANDLERS:
            return integ._MOCK_HANDLERS[self.id]("connect")

        if self.has_token() and not kwargs.get("force_oauth"):
            return self.health_check()

        cid = self._val("client_id", "SPOTIFY_CLIENT_ID")
        csec = self._val("client_secret", "SPOTIFY_CLIENT_SECRET")
        if not (cid and csec):
            return self.health_check()

        state = secrets.token_urlsafe(24)
        integ._update_persisted(self.id, state=integ.STATE_CONNECTING, verified=False, detail="Waiting for Spotify authorization in browser…", error="")
        try:
            code, redirect_uri = _run_local_oauth_callback(
                "https://accounts.spotify.com/authorize",
                {
                    "client_id": cid,
                    "response_type": "code",
                    "scope": " ".join(self.scopes),
                    "state": state,
                },
                bind_host="127.0.0.1",
                port=8888,
                callback_path="/callback",
                timeout_seconds=int(kwargs.get("timeout_seconds", 120)),
            )
            basic = base64.b64encode(f"{cid}:{csec}".encode("utf-8")).decode("ascii")
            resp = self.http_request(
                "POST",
                "https://accounts.spotify.com/api/token",
                headers={"Authorization": f"Basic {basic}"},
                data={"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri},
                timeout=15,
            )
            if resp.status_code != 200:
                st, err = integ._classify_http_failure(self.id, resp.status_code, resp.text)
                return integ._update_persisted(self.id, state=st, verified=False, detail="Spotify OAuth failed.", error=err, last_checked=integ._now_iso())
            d = resp.json()
            sec = dict(self._sec())
            sec["client_secret"] = csec
            if d.get("refresh_token"):
                sec["refresh_token"] = d["refresh_token"]
            integ._vault.save_secret(self.id, sec)
        except Exception as exc:
            return integ._update_persisted(self.id, state=integ.STATE_CONNECTION_ERROR, verified=False, detail="Spotify OAuth did not complete.", error=str(exc)[:260], last_checked=integ._now_iso())

        return self.health_check()

    def _perform_health_check(self) -> dict[str, Any]:
        integ = _integ()
        try:
            tok = self._exchange_refresh_token()
        except PermissionError as exc:
            return integ._update_persisted(self.id, state=integ.STATE_AUTH_EXPIRED, verified=False, detail="Spotify authentication failed.", error=str(exc)[:240], last_checked=integ._now_iso())

        resp = self.http_request("GET", "https://api.spotify.com/v1/me", headers={"Authorization": f"Bearer {tok}"}, timeout=12)
        if resp.status_code == 200:
            data = resp.json()
            acct = str(data.get("display_name") or data.get("email") or data.get("id") or "Spotify User")
            product = str(data.get("product") or "")
            return integ._update_persisted(
                self.id,
                state=integ.STATE_CONNECTED,
                verified=True,
                account=acct,
                detail=f"Verified Spotify account {acct}" + (f" ({product})." if product else "."),
                error="",
                last_checked=integ._now_iso(),
                permissions=list(self.scopes),
            )
        st, err = integ._classify_http_failure(self.id, resp.status_code, resp.text)
        return integ._update_persisted(self.id, state=st, verified=False, detail="Spotify API verification failed.", error=err, last_checked=integ._now_iso())

    def verify_action(self, **kwargs: Any) -> dict[str, Any]:
        from plugins import spotify_control
        res = spotify_control.run({"action": "status"})
        return {"ok": "failed" not in res.lower(), "action": "spotify_status", "summary": res, "status": self.status()}


# ── 8. YouTube ────────────────────────────────────────────────────────────────

class YouTubePlugin(_ConnectorBasePlugin):
    id = "youtube"
    name = "YouTube"
    domain = "www.googleapis.com"
    description = "Search YouTube Data API v3, fetch video details & transcripts, and launch HUD playback."
    category = "Media"
    auth_kind = "api_key_or_oauth"
    plugin_tool_name = "youtube"
    config_namespace = "youtube"
    scopes = ("https://www.googleapis.com/auth/youtube.readonly",)
    setup_hint = "Enable YouTube Data API v3 in Google Cloud Console and enter a YouTube API Key (or link Google OAuth)."
    sample_action_label = "Verify Action: Search YouTube Videos"
    credential_fields = (
        CredentialField("api_key", "YouTube Data API v3 Key *", "password", required=True, secret=True, placeholder="AIza...", env_var="YOUTUBE_API_KEY"),
        CredentialField("default_region", "Default Region Code", "text", default="US", placeholder="e.g. US, IN"),
    )

    def _perform_health_check(self) -> dict[str, Any]:
        integ = _integ()
        key = self._val("api_key", "YOUTUBE_API_KEY")
        region = self._val("default_region") or "US"
        resp = self.http_request(
            "GET",
            "https://www.googleapis.com/youtube/v3/videos",
            params={"part": "snippet", "chart": "mostPopular", "regionCode": region, "maxResults": 1, "key": key},
            timeout=12,
        )
        if resp.status_code == 200:
            items = resp.json().get("items") or []
            sample = ((items[0].get("snippet") or {}).get("title")) if items else "reachable"
            return integ._update_persisted(
                self.id,
                state=integ.STATE_CONNECTED,
                verified=True,
                account=f"Region {region}",
                detail=f"Verified YouTube Data API v3 (sample: {str(sample)[:60]}).",
                error="",
                last_checked=integ._now_iso(),
                permissions=["youtube.readonly"],
            )
        st, err = integ._classify_http_failure(self.id, resp.status_code, resp.text)
        return integ._update_persisted(self.id, state=st, verified=False, detail="YouTube Data API check failed.", error=err, last_checked=integ._now_iso())

    def verify_action(self, **kwargs: Any) -> dict[str, Any]:
        q = str(kwargs.get("query") or "JARVIS AI assistant demo")
        items = youtube_search(q, max_results=3)
        summary = f"Found {len(items)} YouTube video(s) for '{q}': " + "; ".join(i["title"] for i in items)
        return {"ok": True, "action": "youtube_search", "summary": summary, "data": items, "status": self.status()}


def youtube_search(query: str, max_results: int = 5) -> list[dict[str, str]]:
    integ = _integ()
    p: YouTubePlugin = integ.PLUGIN_FRAMEWORK.get("youtube")  # type: ignore[assignment]
    key = p._val("api_key", "YOUTUBE_API_KEY")
    if not key:
        raise PermissionError("YouTube Data API v3 Key is not configured.")
    resp = p.http_request(
        "GET",
        "https://www.googleapis.com/youtube/v3/search",
        params={"part": "snippet", "q": query, "type": "video", "maxResults": max(1, min(15, int(max_results))), "key": key},
        timeout=15,
    )
    if resp.status_code != 200:
        _, err = integ._classify_http_failure("youtube", resp.status_code, resp.text)
        raise RuntimeError(err)
    out = []
    for item in resp.json().get("items") or []:
        vid = (item.get("id") or {}).get("videoId") or ""
        snip = item.get("snippet") or {}
        if vid:
            out.append({
                "video_id": vid,
                "title": snip.get("title", ""),
                "channel": snip.get("channelTitle", ""),
                "url": f"https://www.youtube.com/watch?v={vid}",
            })
    return out


# ── 9. Browser Connector ──────────────────────────────────────────────────────

class BrowserConnectorPlugin(_ConnectorBasePlugin):
    id = "browser"
    name = "Browser Connector"
    domain = "playwright.dev"
    description = "Headless/live Playwright browser connector or Chrome DevTools CDP endpoint for verified web automation."
    category = "Automation"
    auth_kind = "browser_runtime"
    plugin_tool_name = "browser_connector"
    config_namespace = "browser_connector"
    scopes = ("navigate", "extract_dom", "screenshot")
    setup_hint = "Uses Playwright (built-in) or an optional Chrome DevTools Protocol (CDP) endpoint such as http://127.0.0.1:9222."
    sample_action_label = "Verify Action: Open & Read Page Title"
    credential_fields = (
        CredentialField("browser_type", "Browser Engine", "choice", default="auto", options=("auto", "chromium", "chrome", "edge", "firefox"), env_var="JARVIS_BROWSER_TYPE"),
        CredentialField("headless", "Run Headless", "boolean", default=True),
        CredentialField("cdp_endpoint", "Optional CDP DevTools Endpoint", "text", placeholder="e.g. http://127.0.0.1:9222", env_var="JARVIS_BROWSER_CDP_URL"),
        CredentialField("default_timeout_ms", "Navigation Timeout (ms)", "number", default="15000"),
    )

    def is_configured(self) -> tuple[bool, str]:
        if importlib.util.find_spec("playwright") is None and not self._val("cdp_endpoint", "JARVIS_BROWSER_CDP_URL"):
            return False, "Playwright is not installed and no CDP endpoint is configured."
        return True, ""

    def has_token(self) -> bool:
        return self.is_configured()[0]

    def _perform_health_check(self) -> dict[str, Any]:
        integ = _integ()
        cdp = self._val("cdp_endpoint", "JARVIS_BROWSER_CDP_URL")
        btype = self._val("browser_type", "JARVIS_BROWSER_TYPE") or "auto"
        if cdp:
            resp = self.http_request("GET", f"{cdp.rstrip('/')}/json/version", timeout=6)
            if resp.status_code == 200:
                info = resp.json()
                browser_ver = str(info.get("Browser") or "CDP Browser")
                return integ._update_persisted(
                    self.id,
                    state=integ.STATE_CONNECTED,
                    verified=True,
                    account=browser_ver,
                    detail=f"Connected to CDP endpoint ({browser_ver}).",
                    error="",
                    last_checked=integ._now_iso(),
                    permissions=list(self.scopes),
                )
            st, err = integ._classify_http_failure(self.id, resp.status_code, resp.text)
            return integ._update_persisted(self.id, state=st, verified=False, detail="CDP endpoint check failed.", error=err, last_checked=integ._now_iso())

        if importlib.util.find_spec("playwright") is None:
            return integ._update_persisted(
                self.id, state=integ.STATE_NOT_CONFIGURED, verified=False,
                detail="Playwright package is not installed.", error="Install playwright and run 'playwright install chromium'.",
                last_checked=integ._now_iso(),
            )

        def _probe_playwright() -> tuple[str, str]:
            from playwright.sync_api import sync_playwright
            with sync_playwright() as pw:
                b, label = _launch_playwright_browser(pw, btype, headless=True)
                ver = b.version
                b.close()
                return label, ver

        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            label, ver = pool.submit(_probe_playwright).result(timeout=20)

        return integ._update_persisted(
            self.id,
            state=integ.STATE_CONNECTED,
            verified=True,
            account=f"{label} {ver}",
            detail=f"Verified Playwright {label} ({ver}).",
            error="",
            last_checked=integ._now_iso(),
            permissions=list(self.scopes),
        )

    def verify_action(self, **kwargs: Any) -> dict[str, Any]:
        url = str(kwargs.get("url") or "https://example.com").strip()
        data = browser_fetch_page(url)
        return {
            "ok": True,
            "action": "browser_navigate",
            "summary": f"Opened {data['url']} — Title: '{data['title']}'",
            "data": data,
            "status": self.status(),
        }


def _launch_playwright_browser(pw, btype: str, *, headless: bool = True):
    """Launch requested Playwright browser or auto-select installed Chromium/Chrome/Edge."""
    mode = (btype or "auto").strip().lower()
    if mode == "auto":
        if pw.chromium.executable_path and Path(pw.chromium.executable_path).exists():
            return pw.chromium.launch(headless=headless), "chromium"
        for ch, lbl in (("chrome", "chrome"), ("msedge", "edge")):
            try:
                return pw.chromium.launch(headless=headless, channel=ch), lbl
            except Exception:
                continue
        raise FileNotFoundError(
            "No Playwright browser binary found. Run 'playwright install chromium' or select Chrome/Edge."
        )
    if mode == "firefox":
        exe = pw.firefox.executable_path
        if not exe or not Path(exe).exists():
            raise FileNotFoundError(f"Playwright firefox binary not installed at {exe}. Run: playwright install firefox")
        return pw.firefox.launch(headless=headless), "firefox"
    if mode in ("chrome", "edge"):
        ch = "chrome" if mode == "chrome" else "msedge"
        return pw.chromium.launch(headless=headless, channel=ch), mode
    exe = pw.chromium.executable_path
    if not exe or not Path(exe).exists():
        raise FileNotFoundError(f"Playwright chromium binary not installed at {exe}. Run: playwright install chromium")
    return pw.chromium.launch(headless=headless), "chromium"


def browser_fetch_page(url: str = "https://example.com", max_chars: int = 2000) -> dict[str, Any]:
    integ = _integ()
    p: BrowserConnectorPlugin = integ.PLUGIN_FRAMEWORK.get("browser")  # type: ignore[assignment]
    target = url.strip() if "://" in url else f"https://{url.strip()}"
    btype = p._val("browser_type", "JARVIS_BROWSER_TYPE") or "auto"
    headless = p._bool_val("headless", True)
    timeout_ms = int(float(p._val("default_timeout_ms") or 15000))
    cdp = p._val("cdp_endpoint", "JARVIS_BROWSER_CDP_URL")

    def _run() -> dict[str, Any]:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            if cdp:
                browser = pw.chromium.connect_over_cdp(cdp)
                close_browser = False
            else:
                browser, _ = _launch_playwright_browser(pw, btype, headless=headless)
                close_browser = True
            try:
                page = browser.new_page()
                page.goto(target, timeout=timeout_ms, wait_until="domcontentloaded")
                title = page.title()
                final_url = page.url
                text = (page.inner_text("body") or "")[:max_chars]
                page.close()
                return {"url": final_url, "title": title, "text": text.strip()}
            finally:
                if close_browser:
                    browser.close()

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        res = pool.submit(_run).result(timeout=max(20, timeout_ms / 1000 + 10))
    integ._update_persisted(
        "browser",
        state=integ.STATE_CONNECTED,
        verified=True,
        last_checked=integ._now_iso(),
        last_sync=integ._now_iso(),
        detail=f"Visited {res['url']} ({res['title']}).",
        error="",
    )
    return res


# ── Registration Hook ─────────────────────────────────────────────────────────

def register_connectors(registry, meta_dict: dict[str, dict[str, Any]]) -> None:
    plugins = (
        NotionPlugin(),
        SlackPlugin(),
        TelegramPlugin(),
        DiscordPlugin(),
        OutlookPlugin(),
        GitHubPlugin(),
        SpotifyPlugin(),
        YouTubePlugin(),
        BrowserConnectorPlugin(),
    )
    for plugin in plugins:
        registry.register(plugin)
        meta_dict[plugin.id] = {
            "id": plugin.id,
            "name": plugin.name,
            "domain": plugin.domain,
            "kind": plugin.auth_kind,
            "category": plugin.category,
            "description": plugin.description,
            "scopes": list(plugin.scopes),
            "setup_hint": plugin.setup_hint,
            "sample_action_label": plugin.sample_action_label,
        }
