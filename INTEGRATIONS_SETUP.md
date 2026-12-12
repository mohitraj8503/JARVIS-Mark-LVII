# JARVIS Integrations & Plugins Setup Guide

JARVIS uses a unified plugin framework (`core/plugin_framework.py`) where all 13 connectors inherit `BasePlugin` (`connect`, `disconnect`, `enable`, `health_check`, `retry`, `rate_limit`), encrypt tokens at rest via `Windows DPAPI` (Windows) or `Fernet` (`0o600` key on Linux/macOS), and report live verification status in **Settings → Integrations & Plugins**.

No third-party keys or OAuth client secrets are bundled. Configure each service via the in-app **Setup / Configure** drawer or via `.env` (copied from `.env.example`).

---

## Core 4 Integrations

### 1. Google Workspace (Google Drive, Gmail, Google Calendar)
1. In Google Cloud Console, enable **Google Drive API**, **Gmail API**, and **Google Calendar API**.
2. Create an **OAuth 2.0 Client ID → Desktop app** (do **not** use a Service Account JSON).
3. In **Settings → Integrations & Plugins**, click **Setup** on Google Drive, Gmail, or Calendar and either:
   - Click **Import OAuth Client JSON…** (saved to `config/credentials_google.json`), **or**
   - Enter **Client ID** and **Client Secret** inline and click **Save OAuth Client**, **or**
   - Set `GOOGLE_OAUTH_CLIENT_ID` and `GOOGLE_OAUTH_CLIENT_SECRET` (or `JARVIS_GOOGLE_OAUTH_CLIENT`) in `.env`.
4. Click **Connect / Re-authorize** to complete PKCE OAuth 2.0 in your browser, then **Test Connection**.
5. Verify real actions from the drawer or voice tools:
   - **Google Drive**: **Read Drive File** (`plugins/google_drive.py` `action="read_file"`).
   - **Gmail**: **Verify Action: List Unread Gmail** (`plugins/gmail.py` `action="list_unread"`).
   - **Google Calendar**: **Verify Action: Create Calendar Event** (`plugins/calendar.py` `action="create"`).

### 2. WhatsApp (Meta Business Cloud API)
1. Create a Meta App with the **WhatsApp** product in Meta for Developers.
2. Open **Settings → Integrations & Plugins → WhatsApp → Setup / Configure**.
3. Enter **Business Phone Number ID**, **Permanent Access Token** (System User token), and optional **Webhook Verify Token**, **Meta App Secret**, and **Default Recipient Phone** (or set `WHATSAPP_*` in `.env`).
4. Click **Save Credentials** → **Test Cloud API Connection** (`GET graph.facebook.com/v20.0/{phone_number_id}`).
5. Click **Send WhatsApp Test Message** (or use `whatsapp_send_message` voice tool with on-screen confirmation).

---

## Extended 9 Connectors

### 3. Notion (`notion`)
- Create an Internal Integration at `notion.so/my-integrations`, share target pages/databases with it, and enter **Notion Integration Secret** (`NOTION_API_KEY`).
- Health check: `GET /v1/users/me`. Verify action: `POST /v1/search`.

### 4. Slack (`slack`)
- Create a Slack App at `api.slack.com/apps` with `channels:read`, `channels:history`, `chat:write` scopes, install to your workspace, and enter the `xoxb-` Bot Token (`SLACK_BOT_TOKEN`).
- Health check: `POST /api/auth.test`. Verify action: `GET /api/conversations.list`.

### 5. Telegram Remote (`telegram`)
1. Create a bot using `@BotFather` and paste the **Telegram Bot Token** (`TELEGRAM_BOT_TOKEN`).
2. Optionally set a one-time **Pairing Code** and **Default Chat ID** (`TELEGRAM_CHAT_ID`).
3. Click **Test Connection** (`getMe`). To use the remote bridge, start it and send `/pair YOUR_CODE` from the target chat.
4. Only approved chat IDs in `allowed_chat_ids` can send assistant messages.

### 6. Discord (`discord`)
- Enter a **Discord Bot Token** (`DISCORD_BOT_TOKEN`) and/or a **Discord Webhook URL** (`DISCORD_WEBHOOK_URL`), plus optional **Default Channel ID**.
- Health check: `GET /api/v10/users/@me` (or `GET <webhook_url>`). Verify action: list guilds or inspect webhook.

### 7. Outlook (`outlook`)
- Register a Public Client app in Microsoft Entra ID (`http://localhost` redirect URI) with `User.Read`, `Mail.Read`, `Mail.Send`, `Calendars.ReadWrite`, `offline_access` and enter **Client ID** (`OUTLOOK_CLIENT_ID`), then click **Connect via OAuth** (PKCE) — or paste a Microsoft Graph Bearer token (`OUTLOOK_ACCESS_TOKEN`).
- Health check: `GET graph.microsoft.com/v1.0/me`. Verify action: list unread Outlook mail.

### 8. GitHub (`github`)
- Create a Personal Access Token in GitHub Developer Settings (`GITHUB_TOKEN`) and optional `owner/repo` (`GITHUB_DEFAULT_REPO`).
- Health check: `GET /user` (includes live `X-RateLimit-Remaining`). Verify action: list repositories.

### 9. Spotify Connect (`spotify`)
- Create an app in the Spotify Developer Dashboard with redirect URI `http://127.0.0.1:8888/callback` and scopes `user-read-playback-state`, `user-modify-playback-state`, `user-read-currently-playing`.
- Enter **Client ID** (`SPOTIFY_CLIENT_ID`) & **Client Secret** (`SPOTIFY_CLIENT_SECRET`), then click **Connect via OAuth** (or paste `SPOTIFY_REFRESH_TOKEN`).
- Health check: token refresh + `GET /v1/me`. Verify action: playback status.

### 10. YouTube (`youtube`)
- Enable **YouTube Data API v3** in Google Cloud Console and enter **YouTube Data API v3 Key** (`YOUTUBE_API_KEY`).
- Health check: `GET youtube/v3/videos?chart=mostPopular`. Verify action: `youtube/v3/search` query.

### 11. Browser Connector (`browser`)
- Powered by Playwright (`playwright install chromium`) or an optional Chrome DevTools Protocol endpoint (`JARVIS_BROWSER_CDP_URL`, e.g. `http://127.0.0.1:9222`).
- Health check: launches/probes Playwright engine or CDP `/json/version`. Verify action: opens `https://example.com` and reads real page `<title>`.

---

## Tests

```powershell
$env:QT_QPA_PLATFORM="offscreen"
python -m unittest tests.test_plugin_framework tests.test_integrations_and_monitor tests.test_new_integrations tests.test_drive_sync tests.test_whatsapp_and_platform -v
```
