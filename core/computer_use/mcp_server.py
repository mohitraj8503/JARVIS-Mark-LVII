"""core/computer_use/mcp_server.py — Token-authenticated localhost MCP tool router."""

from __future__ import annotations

import hmac
from typing import Any

MCP_TOOLS = ("observe", "run_task", "task_status", "act", "decide", "stop", "set_mode")
VALID_MODES = ("dry-run", "background", "drive")


class AuthenticatedMCPHandler:
    """Loopback (127.0.0.1) MCP handler requiring a bearer token."""

    def __init__(self, token: str, bind_host: str = "127.0.0.1") -> None:
        if not token:
            raise ValueError("MCP server requires a non-empty auth token.")
        self.token = token
        self.bind_host = bind_host
        self.mode = "dry-run"
        self.stopped = False

    def authorize(self, auth_header: str) -> bool:
        prefix = "Bearer "
        if not (auth_header or "").startswith(prefix):
            return False
        supplied = auth_header[len(prefix) :].strip()
        return hmac.compare_digest(supplied, self.token)

    def handle(self, tool: str, params: dict[str, Any], auth_header: str) -> dict[str, Any]:
        if not self.authorize(auth_header):
            return {"ok": False, "error": "Unauthorized"}
        if tool not in MCP_TOOLS:
            return {"ok": False, "error": f"Unknown MCP tool: {tool}"}
        if tool == "stop":
            self.stopped = True
            return {"ok": True, "stopped": True}
        if tool == "set_mode":
            mode = str(params.get("mode") or "").lower()
            if mode not in VALID_MODES:
                return {"ok": False, "error": f"Invalid mode: {mode}"}
            self.mode = mode
            return {"ok": True, "mode": self.mode}
        return {"ok": True, "tool": tool, "mode": self.mode}
