"""skills/whatsapp/handler.py — Windows UWP + Cross-Platform WhatsApp skill."""

from __future__ import annotations

import platform
import subprocess
from urllib.parse import quote

from core.platform import get_platform


def find_whatsapp_aumid() -> str | None:
    """Find Microsoft Store WhatsApp AppUserModelID on Windows via Get-StartApps."""
    if platform.system() != "Windows":
        return None
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Command", "(Get-StartApps | Where-Object { $_.Name -like '*WhatsApp*' } | Select-Object -First 1).AppID"],
            capture_output=True,
            text=True,
            timeout=8,
            check=False,
        )
        aumid = res.stdout.strip()
        return aumid or None
    except Exception:
        return None


def open_whatsapp() -> tuple[bool, str]:
    plat = get_platform()
    if platform.system() == "Windows":
        aumid = find_whatsapp_aumid()
        if aumid:
            subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{aumid}"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True, f"Launched WhatsApp UWP ({aumid})"
        ok, msg = plat.open_app("whatsapp:")
        if ok:
            return True, "Launched WhatsApp via whatsapp: URI"
    ok, msg = plat.open_app("WhatsApp")
    if ok:
        return True, msg
    return plat.open_app("https://web.whatsapp.com")


def run(params: dict) -> dict:
    action = str((params or {}).get("action") or "open").lower()
    phone = str((params or {}).get("phone") or "").strip()
    message = str((params or {}).get("message") or "").strip()

    if action == "open":
        ok, detail = open_whatsapp()
        return {"ok": ok, "action": "open", "detail": detail}

    if phone:
        digits = "".join(c for c in phone if c.isdigit())
        url = f"https://wa.me/{digits}?text={quote(message)}" if message else f"https://wa.me/{digits}"
        ok, detail = get_platform().open_app(url)
        return {"ok": ok, "action": "open_chat", "url": url, "detail": detail, "verified": False}

    return {"ok": False, "error": "Provide 'phone' or use action='open'"}
