"""Comprehensive tests for the unified plugin framework, all 13 connectors, and UI."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from core import connectors, integrations, plugin_loader
from core.plugin_framework import (
    BasePlugin,
    RateLimitConfig,
    RateLimitExceededError,
    RateLimiter,
    RetryConfig,
    RetryPolicy,
    RetryablePluginError,
    load_env_file,
)
from memory import config_manager
from plugins import (
    browser_connector,
    calendar as calendar_plugin,
    discord as discord_plugin,
    github as github_plugin,
    gmail as gmail_plugin,
    google_drive as drive_plugin,
    notion as notion_plugin,
    outlook as outlook_plugin,
    slack as slack_plugin,
    youtube as youtube_plugin,
)


class _TmpEnvMixin:
    def _setup_tmp(self) -> Path:
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        (root / "config").mkdir(parents=True, exist_ok=True)
        self._patches = [
            patch.object(config_manager, "BASE_DIR", root),
            patch.object(config_manager, "CONFIG_DIR", root / "config"),
            patch.object(config_manager, "CONFIG_FILE", root / "config" / "api_keys.json"),
            patch.object(config_manager, "get_base_dir", return_value=root),
        ]
        for p in self._patches:
            p.start()
        integrations._RUNTIME_STATE.clear()
        integrations._RUNTIME_VERIFIED.clear()
        return root

    def _teardown_tmp(self) -> None:
        integrations._RUNTIME_STATE.clear()
        integrations._RUNTIME_VERIFIED.clear()
        for p in reversed(getattr(self, "_patches", [])):
            p.stop()
        if hasattr(self, "_tmp"):
            self._tmp.cleanup()


class TestRateLimiterAndRetry(unittest.TestCase):
    def test_rate_limiter_enforces_burst_and_nonblocking_error(self):
        rl = RateLimiter("demo", RateLimitConfig(requests_per_minute=60, burst=2))
        self.assertTrue(rl.acquire(blocking=False))
        self.assertTrue(rl.acquire(blocking=False))
        with self.assertRaises(RateLimitExceededError):
            rl.acquire(blocking=False)
        snap = rl.snapshot()
        self.assertEqual(snap["total_requests"], 2)
        self.assertEqual(snap["throttled_requests"], 1)

    def test_retry_policy_retries_transient_errors_and_succeeds(self):
        rp = RetryPolicy(RetryConfig(max_attempts=3, base_delay_sec=0.01, max_delay_sec=0.05))
        rl = RateLimiter("demo_retry", RateLimitConfig(requests_per_minute=600, burst=10))
        calls = {"n": 0}

        def _flaky():
            calls["n"] += 1
            if calls["n"] < 3:
                raise RetryablePluginError("temporary 503", status_code=503)
            return "ok"

        self.assertEqual(rp.execute(_flaky, rate_limiter=rl), "ok")
        self.assertEqual(calls["n"], 3)
        self.assertEqual(rp.total_retries, 2)


class TestUnifiedPluginFramework(unittest.TestCase, _TmpEnvMixin):
    def setUp(self) -> None:
        self.root = self._setup_tmp()

    def tearDown(self) -> None:
        self._teardown_tmp()

    def test_all_13_plugins_registered_and_implement_base_interface(self):
        expected = [
            "google_drive", "gmail", "calendar", "whatsapp",
            "notion", "slack", "telegram", "discord", "outlook",
            "github", "spotify", "youtube", "browser",
        ]
        self.assertEqual(integrations.PLUGIN_FRAMEWORK.ids(), expected)
        for pid in expected:
            plugin = integrations.PLUGIN_FRAMEWORK.get(pid)
            self.assertIsInstance(plugin, BasePlugin)
            form = integrations.get_credential_form(pid)
            self.assertIn("fields", form)
            self.assertIsInstance(form["fields"], list)

        live = integrations.live_status_list()
        self.assertEqual(len(live), 13)

    def test_load_env_file_and_inline_google_oauth_setup(self):
        (self.root / ".env").write_text(
            'GOOGLE_OAUTH_CLIENT_ID="cid-from-env"\nGOOGLE_OAUTH_CLIENT_SECRET=csec-from-env\n',
            encoding="utf-8",
        )
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("GOOGLE_OAUTH_CLIENT_ID", None)
            os.environ.pop("GOOGLE_OAUTH_CLIENT_SECRET", None)
            loaded = load_env_file(self.root)
            self.assertEqual(loaded["GOOGLE_OAUTH_CLIENT_ID"], "cid-from-env")
            cfg = integrations.get_google_oauth_client_config()
            self.assertIsNotNone(cfg)
            self.assertEqual(cfg["installed"]["client_id"], "cid-from-env")

        # Inline configure writes credentials_google.json and unlocks all 3 Google apps
        ok, _ = integrations.configure_google_oauth_client("inline-cid", "inline-csec")
        self.assertTrue(ok)
        for gid in ("google_drive", "gmail", "calendar"):
            st = integrations.get_status(gid)
            self.assertTrue(st["configured"])
            self.assertEqual(st["state"], integrations.STATE_DISCONNECTED)

    def test_rejects_service_account_json_on_import(self):
        sa_path = self.root / "sa.json"
        sa_path.write_text(json.dumps({"type": "service_account", "client_email": "a@b.iam"}), encoding="utf-8")
        ok, msg = integrations.import_google_oauth_client(str(sa_path))
        self.assertFalse(ok)
        self.assertIn("Service Account JSON is not supported", msg)

    def test_core_four_real_actions_verified(self):
        integrations.configure_google_oauth_client("cid", "csec")
        fake_creds = SimpleNamespace(
            expired=False, valid=True, token="tok", refresh_token="ref",
            scopes=["s"], to_json=lambda: json.dumps({"token": "tok", "refresh_token": "ref"}),
        )
        for gid in ("google_drive", "gmail", "calendar"):
            integrations._vault.save_secret(gid, {"token": "tok", "refresh_token": "ref"})

        # 1. Google Drive read file
        drive_meta = SimpleNamespace(
            status_code=200,
            json=lambda: {"id": "f1", "name": "Notes.txt", "mimeType": "text/plain"},
            text="",
        )
        drive_dl = SimpleNamespace(status_code=200, content=b"Project deadline Friday", text="Project deadline Friday")
        with (
            patch("google.oauth2.credentials.Credentials.from_authorized_user_info", return_value=fake_creds),
            patch("requests.get", side_effect=[drive_meta, drive_dl]),
        ):
            res = integrations.verify_action("google_drive", file_id="f1")
        self.assertTrue(res["ok"])
        self.assertIn("Notes.txt", res["summary"])
        self.assertIn("Project deadline Friday", res["summary"])

        # 2. Gmail list unread
        gmail_list = SimpleNamespace(status_code=200, json=lambda: {"messages": [{"id": "m1"}]}, text="")
        gmail_msg = SimpleNamespace(
            status_code=200,
            json=lambda: {
                "id": "m1",
                "snippet": "Hello",
                "payload": {"headers": [{"name": "Subject", "value": "Standup"}, {"name": "From", "value": "lead@org.com"}]},
            },
            text="",
        )
        with (
            patch("google.oauth2.credentials.Credentials.from_authorized_user_info", return_value=fake_creds),
            patch("requests.get", side_effect=[gmail_list, gmail_msg]),
        ):
            res = integrations.verify_action("gmail")
        self.assertTrue(res["ok"])
        self.assertIn("Standup", res["summary"])

        # 3. Calendar create event
        cal_created = SimpleNamespace(
            status_code=201,
            json=lambda: {"id": "ev123", "summary": "JARVIS Sync", "htmlLink": "https://cal.test/ev123"},
            text="",
        )
        with (
            patch("google.oauth2.credentials.Credentials.from_authorized_user_info", return_value=fake_creds),
            patch("requests.post", return_value=cal_created),
        ):
            res = integrations.verify_action("calendar", title="JARVIS Sync", start_iso="2026-12-12T10:00:00Z")
        self.assertTrue(res["ok"])
        self.assertIn("ev123", res["summary"])

        # 4. WhatsApp send test message
        integrations.configure_integration("whatsapp", {
            "phone_number_id": "pn-1",
            "access_token": "wa-tok",
            "default_phone": "+917654212171",
        })
        wa_sent = SimpleNamespace(status_code=200, json=lambda: {"messages": [{"id": "wamid.xyz"}]}, text="")
        with patch("requests.post", return_value=wa_sent):
            res = integrations.verify_action("whatsapp")
        self.assertTrue(res["ok"])
        self.assertIn("wamid.xyz", res["summary"])

    def test_nine_connectors_lifecycle_health_enable_and_disconnect(self):
        # Notion
        st = integrations.configure_integration("notion", {"api_key": "ntn_secret_123"})
        self.assertEqual(st["state"], integrations.STATE_DISCONNECTED)
        self.assertNotIn("ntn_secret_123", json.dumps(st))
        with patch("requests.get", return_value=SimpleNamespace(
            status_code=200,
            json=lambda: {"name": "JARVIS Bot", "bot": {"workspace_name": "Acme"}},
            text="",
        )):
            hc = integrations.health_check("notion")
        self.assertTrue(hc["connected"])
        self.assertIn("Acme", hc["account"])

        # Slack (handles Slack's HTTP 200 ok:false error properly!)
        integrations.configure_integration("slack", {"bot_token": "xoxb-bad", "default_channel": "C123"})
        with patch("requests.post", return_value=SimpleNamespace(
            status_code=200, json=lambda: {"ok": False, "error": "invalid_auth"}, text='{"ok":false,"error":"invalid_auth"}'
        )):
            bad_slack = integrations.health_check("slack")
        self.assertEqual(bad_slack["state"], integrations.STATE_AUTH_EXPIRED)
        self.assertIn("invalid_auth", bad_slack["error"])
        with patch("requests.post", return_value=SimpleNamespace(
            status_code=200, json=lambda: {"ok": True, "team": "Eng", "user": "jarvis"}, text=""
        )):
            good_slack = integrations.health_check("slack")
        self.assertTrue(good_slack["connected"])

        # Telegram
        integrations.configure_integration("telegram", {"bot_token": "123:ABC", "default_chat_id": "999"})
        with patch("requests.get", return_value=SimpleNamespace(
            status_code=200, json=lambda: {"ok": True, "result": {"id": 1, "username": "jarvis_bot"}}, text=""
        )):
            tg = integrations.health_check("telegram")
        self.assertTrue(tg["connected"])
        self.assertEqual(tg["account"], "@jarvis_bot")

        # Discord
        integrations.configure_integration("discord", {"bot_token": "disc-tok"})
        with patch("requests.get", return_value=SimpleNamespace(
            status_code=200, json=lambda: {"username": "JarvisBot", "discriminator": "0001"}, text=""
        )):
            dc = integrations.health_check("discord")
        self.assertTrue(dc["connected"])

        # Outlook (direct Graph token mode)
        integrations.configure_integration("outlook", {"access_token": "ms-graph-tok"})
        with patch("requests.get", return_value=SimpleNamespace(
            status_code=200, json=lambda: {"mail": "user@outlook.com"}, text=""
        )):
            ol = integrations.health_check("outlook")
        self.assertTrue(ol["connected"])
        self.assertEqual(ol["account"], "user@outlook.com")

        # GitHub (including headers for rate limit)
        integrations.configure_integration("github", {"token": "ghp_abc", "default_repo": "octo/repo"})
        with patch("requests.get", return_value=SimpleNamespace(
            status_code=200,
            json=lambda: {"login": "octocat"},
            headers={"X-RateLimit-Remaining": "4999", "X-OAuth-Scopes": "repo, user"},
            text="",
        )):
            gh = integrations.health_check("github")
        self.assertTrue(gh["connected"])
        self.assertEqual(gh["account"], "@octocat")

        # Spotify
        integrations.configure_integration("spotify", {
            "client_id": "sp-cid", "client_secret": "sp-sec", "refresh_token": "sp-ref",
        })
        with (
            patch("requests.post", return_value=SimpleNamespace(status_code=200, json=lambda: {"access_token": "sp-acc"}, text="")),
            patch("requests.get", return_value=SimpleNamespace(status_code=200, json=lambda: {"display_name": "Mohit", "product": "premium"}, text="")),
        ):
            sp = integrations.health_check("spotify")
        self.assertTrue(sp["connected"])

        # YouTube
        integrations.configure_integration("youtube", {"api_key": "yt-key"})
        with patch("requests.get", return_value=SimpleNamespace(
            status_code=200, json=lambda: {"items": [{"snippet": {"title": "Trending Video"}}]}, text=""
        )):
            yt = integrations.health_check("youtube")
        self.assertTrue(yt["connected"])

        # Browser CDP health check
        integrations.configure_integration("browser", {"cdp_endpoint": "http://127.0.0.1:9222"})
        with patch("requests.get", return_value=SimpleNamespace(
            status_code=200, json=lambda: {"Browser": "Chrome/124.0"}, text=""
        )):
            br = integrations.health_check("browser")
        self.assertTrue(br["connected"])
        self.assertIn("Chrome/124.0", br["account"])

        # Enable/Disable does not drop auth
        integrations.enable_integration("github", False)
        self.assertFalse(integrations.PLUGIN_FRAMEWORK.get("github").is_enabled())
        self.assertTrue(integrations.get_status("github")["connected"])
        integrations.enable_integration("github", True)
        self.assertTrue(integrations.PLUGIN_FRAMEWORK.get("github").is_enabled())

        # Disconnect wipes secrets
        disc = integrations.disconnect("github")
        self.assertEqual(disc["state"], integrations.STATE_NOT_CONFIGURED)
        self.assertFalse(disc["has_token"])

    def test_all_plugin_files_discover_cleanly_without_collisions(self):
        plugins_dir = Path(__file__).resolve().parent.parent / "plugins"
        reg = plugin_loader.discover_plugins(plugins_dir, {"browser_control", "youtube_video"})
        items = reg.list_for_ui()
        invalid = [x for x in items if not x["valid"]]
        self.assertEqual(invalid, [], f"Invalid plugins: {invalid}")
        names = {x["name"] for x in items}
        for expected_name in (
            "google_drive", "gmail_send_email", "calendar_create_event", "whatsapp_send_message",
            "notion", "slack", "telegram_remote", "discord", "outlook", "github",
            "spotify_control", "youtube", "browser_connector",
        ):
            self.assertIn(expected_name, names)

        # Safe status calls on all new plugins never raise
        for mod in (notion_plugin, slack_plugin, discord_plugin, outlook_plugin, github_plugin, youtube_plugin, browser_connector, drive_plugin, gmail_plugin, calendar_plugin):
            out = mod.run({"action": "status"})
            self.assertIsInstance(out, str)
            self.assertTrue(len(out) > 0)

    def test_modern_settings_integrations_ui_renders_all_13_and_drawers(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PyQt6.QtWidgets import QApplication
        from gui.modern_shell import SettingsWorkspace

        app = QApplication.instance() or QApplication([])
        with patch.object(integrations, "verify_all_saved_async"):
            ws = SettingsWorkspace(callbacks={})
            ws.resize(1280, 820)
            ws.show()
            ws.select_category("integrations")
            app.processEvents()

            self.assertEqual(len(ws._integ_widgets), 13)
            self.assertEqual(len(ws._live_rows), 13)

            # Open drawers across Google Drive, WhatsApp, Notion, Browser
            for iid in ("google_drive", "whatsapp", "notion", "browser"):
                ws._open_config_drawer(iid)
                app.processEvents()
                self.assertTrue(ws._cfg_drawer.isVisible())
            ws.close()


if __name__ == "__main__":
    unittest.main()
