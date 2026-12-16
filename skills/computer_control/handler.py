"""skills/computer_control/handler.py — Built-in Skydive-style computer_control skill."""

from __future__ import annotations

from core.computer_use import SafetyGate, parse_command_line


def run(params: dict) -> dict:
    p = params or {}
    mode = str(p.get("mode") or "dry-run").lower()
    command_line = str(p.get("command") or "").strip()
    if not command_line:
        return {"ok": True, "mode": mode, "status": "ready"}
    cmd = parse_command_line(command_line)
    if cmd is None:
        return {"ok": True, "mode": mode, "status": "noop"}
    gate = SafetyGate()
    risk = gate.assess_risk(cmd, str(p.get("goal") or ""))
    if mode == "dry-run":
        return {"ok": True, "mode": "dry-run", "parsed": cmd.verb, "args": cmd.args, "risk": risk}
    if risk["requires_confirmation"] and not p.get("confirmed"):
        return {"ok": False, "mode": mode, "requires_confirmation": True, "reason": risk["reason"]}
    return {"ok": True, "mode": mode, "parsed": cmd.verb, "args": cmd.args}
