"""scripts/diagnose_whatsapp.py — Diagnostic script for WhatsApp on Windows/Linux."""

from __future__ import annotations

import ctypes
import platform

from core.platform import get_platform
from skills.whatsapp.handler import find_whatsapp_aumid


def main() -> None:
    sys_name = platform.system()
    print(f"OS: {sys_name} ({platform.release()})")
    if sys_name == "Windows":
        try:
            is_admin = bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:
            is_admin = False
        print(f"Elevated (Admin): {is_admin}")
        print(f"WhatsApp AppUserModelID: {find_whatsapp_aumid()}")
    plat = get_platform()
    wins = plat.list_windows()
    print(f"Visible windows count: {len(wins)}")
    wa_wins = [w for w in wins if "whatsapp" in w.get("title", "").lower()]
    print(f"WhatsApp windows: {wa_wins}")
    try:
        shot = plat.screenshot()
        print(f"Screenshot sanity check: {len(shot)} bytes")
    except Exception as exc:
        print(f"Screenshot failed: {exc}")


if __name__ == "__main__":
    main()
