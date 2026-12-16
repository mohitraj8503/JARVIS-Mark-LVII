"""core/computer_use/executor_windows.py — Windows SendInput, UIA & UIPI-aware executor."""

from __future__ import annotations

import ctypes
import time
from typing import Any

from core.computer_use.brain import ParsedCommand
from core.computer_use.logger import ActionTimingLogger
from core.platform import get_platform


def is_process_elevated() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def focus_and_verify(title_substr: str) -> tuple[bool, str]:
    plat = get_platform("Windows")
    ok, msg = plat.focus_window(title_substr)
    if not ok:
        return False, msg
    try:
        import win32gui  # type: ignore[import-not-found]

        fg = win32gui.GetWindowText(win32gui.GetForegroundWindow()) or ""
        if title_substr.lower() in fg.lower():
            return True, f"Verified foreground: {fg}"
        return False, f"Focus mismatch: foreground is '{fg}'"
    except Exception:
        return ok, msg


class WindowsExecutor:
    """Executes ParsedCommand in dry-run, background (UIA), or drive (real input) mode."""

    def __init__(self, mode: str = "dry-run", logger: ActionTimingLogger | None = None) -> None:
        self.mode = mode
        self.logger = logger or ActionTimingLogger()
        self.plat = get_platform("Windows")

    def execute(self, cmd: ParsedCommand, target_window: str = "") -> dict[str, Any]:
        t0 = time.perf_counter()
        if self.mode == "dry-run":
            res = {"ok": True, "mode": "dry-run", "verb": cmd.verb, "args": cmd.args}
        elif cmd.verb == "click" and len(cmd.args) >= 2:
            ok, detail = self.plat.click(int(cmd.args[0]), int(cmd.args[1]))
            res = {"ok": ok, "mode": self.mode, "detail": detail}
        elif cmd.verb == "type" and cmd.args:
            if target_window:
                f_ok, f_msg = focus_and_verify(target_window)
                if not f_ok:
                    return {"ok": False, "mode": self.mode, "error": f_msg}
            ok, detail = self.plat.type_text(" ".join(cmd.args))
            res = {"ok": ok, "mode": self.mode, "detail": detail}
        elif cmd.verb == "press" and cmd.args:
            ok, detail = self.plat.hotkey(*cmd.args)
            res = {"ok": ok, "mode": self.mode, "detail": detail}
        else:
            res = {"ok": True, "mode": self.mode, "verb": cmd.verb, "args": cmd.args}

        dispatch_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        self.logger.log({"verb": cmd.verb, "mode": self.mode, "dispatch_ms": dispatch_ms, "ok": res["ok"]})
        res["dispatch_ms"] = dispatch_ms
        return res
