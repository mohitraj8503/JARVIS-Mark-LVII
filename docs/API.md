# JARVIS Local Authenticated API

All endpoints bind to `127.0.0.1` (loopback) by default and require the pairing token in `Authorization: Bearer <token>`.

- `GET /health` — Returns `{ok: true, version}`.
- `POST /command` — Executes a text command through JARVIS.
- `GET /agents` — Lists live supervised sub-agent states.
- `GET /skills` — Lists installed skills and enabled/disabled status.
