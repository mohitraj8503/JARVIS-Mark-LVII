"""core/platform/linux.py — Linux (X11 + Wayland graceful fallback) implementation."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

from core.platform.base import PlatformInterface


class LinuxPlatform(PlatformInterface):
    os_name = "Linux"

    def open_app(self, app_name: str) -> tuple[bool, str]:
        exe = shutil.which(app_name) or shutil.which(app_name.lower())
        if not exe:
            return False, f"'{app_name}' not found in PATH"
        subprocess.Popen([exe], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True, f"Launched {exe}"

    def focus_window(self, title_substr: str) -> tuple[bool, str]:
        if shutil.which("wmctrl"):
            res = subprocess.run(["wmctrl", "-a", title_substr], capture_output=True, text=True, check=False)
            if res.returncode == 0:
                return True, f"Focused '{title_substr}'"
        if shutil.which("xdotool"):
            res = subprocess.run(["xdotool", "search", "--name", title_substr, "windowactivate"], capture_output=True, text=True, check=False)
            if res.returncode == 0:
                return True, f"Focused '{title_substr}'"
        return False, "Window focus requires wmctrl or xdotool on X11 (restricted on Wayland)"

    def list_windows(self) -> list[dict[str, Any]]:
        if not shutil.which("wmctrl"):
            return []
        res = subprocess.run(["wmctrl", "-l"], capture_output=True, text=True, check=False)
        out = []
        for line in res.stdout.splitlines():
            parts = line.split(None, 3)
            if len(parts) == 4:
                out.append({"hwnd": parts[0], "title": parts[3]})
        return out

    def screenshot(self, region: tuple[int, int, int, int] | None = None) -> bytes:
        import mss
        import mss.tools

        with mss.mss() as sct:
            mon = (
                {"left": region[0], "top": region[1], "width": region[2], "height": region[3]}
                if region
                else (sct.monitors[1] if len(sct.monitors) > 1 else sct.monitors[0])
            )
            shot = sct.grab(mon)
            return mss.tools.to_png(shot.rgb, shot.size)

    def click(self, x: int, y: int, button: str = "left") -> tuple[bool, str]:
        try:
            import pyautogui

            pyautogui.click(x=x, y=y, button=button)
            return True, f"Clicked ({x}, {y})"
        except Exception as exc:
            return False, str(exc)

    def type_text(self, text: str) -> tuple[bool, str]:
        try:
            import pyautogui

            pyautogui.write(text, interval=0.01)
            return True, "Typed text"
        except Exception as exc:
            return False, str(exc)

    def hotkey(self, *keys: str) -> tuple[bool, str]:
        try:
            import pyautogui

            pyautogui.hotkey(*keys)
            return True, f"Hotkey {'+'.join(keys)}"
        except Exception as exc:
            return False, str(exc)

    def clipboard_get(self) -> str:
        import pyperclip

        return pyperclip.paste()

    def clipboard_set(self, text: str) -> bool:
        import pyperclip

        pyperclip.copy(text)
        return True

    def notify(self, title: str, message: str) -> tuple[bool, str]:
        if not shutil.which("notify-send"):
            return False, "notify-send not installed"
        res = subprocess.run(["notify-send", title, message], capture_output=True, text=True, check=False)
        return (res.returncode == 0, "Sent" if res.returncode == 0 else res.stderr.strip())

    def set_autostart(self, enabled: bool, app_path: str) -> tuple[bool, str]:
        desktop_file = Path.home() / ".config" / "autostart" / "jarvis.desktop"
        if enabled:
            desktop_file.parent.mkdir(parents=True, exist_ok=True)
            desktop_file.write_text(
                f"[Desktop Entry]\nType=Application\nName=JARVIS\nExec={app_path}\nX-GNOME-Autostart-enabled=true\n",
                encoding="utf-8",
            )
            return True, f"Autostart enabled ({desktop_file})"
        desktop_file.unlink(missing_ok=True)
        return True, "Autostart disabled"

    def kill_process(self, pid: int) -> bool:
        try:
            import psutil

            psutil.Process(pid).terminate()
            return True
        except Exception:
            return False
