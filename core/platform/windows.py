"""core/platform/windows.py — Windows implementation of PlatformInterface."""

from __future__ import annotations

import ctypes
import io
import os
import subprocess
from pathlib import Path
from typing import Any

from core.platform.base import PlatformInterface


def ensure_dpi_awareness() -> bool:
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # Per-monitor DPI aware v1/v2
        return True
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
            return True
        except Exception:
            return False


class WindowsPlatform(PlatformInterface):
    os_name = "Windows"

    def open_app(self, app_name: str) -> tuple[bool, str]:
        try:
            subprocess.Popen(["cmd", "/c", "start", "", app_name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True, f"Launched {app_name}"
        except Exception as exc:
            return False, str(exc)

    def focus_window(self, title_substr: str) -> tuple[bool, str]:
        try:
            import win32gui  # type: ignore[import-not-found]
            import win32con  # type: ignore[import-not-found]

            target = title_substr.lower()
            found: list[int] = []

            def _cb(hwnd, _):
                if win32gui.IsWindowVisible(hwnd) and target in (win32gui.GetWindowText(hwnd) or "").lower():
                    found.append(hwnd)

            win32gui.EnumWindows(_cb, None)
            if not found:
                return False, f"No window matching '{title_substr}'"
            hwnd = found[0]
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
            win32gui.SetForegroundWindow(hwnd)
            return True, f"Focused {win32gui.GetWindowText(hwnd)}"
        except Exception as exc:
            return False, str(exc)

    def list_windows(self) -> list[dict[str, Any]]:
        try:
            import win32gui  # type: ignore[import-not-found]

            wins: list[dict[str, Any]] = []

            def _cb(hwnd, _):
                if win32gui.IsWindowVisible(hwnd):
                    title = win32gui.GetWindowText(hwnd)
                    if title:
                        wins.append({"hwnd": hwnd, "title": title})

            win32gui.EnumWindows(_cb, None)
            return wins
        except Exception:
            return []

    def screenshot(self, region: tuple[int, int, int, int] | None = None) -> bytes:
        ensure_dpi_awareness()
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
        return True, f"Notification queued: {title}"

    def set_autostart(self, enabled: bool, app_path: str) -> tuple[bool, str]:
        try:
            import winreg  # type: ignore[import-not-found]

            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Run",
                0,
                winreg.KEY_SET_VALUE,
            ) as key:
                if enabled:
                    winreg.SetValueEx(key, "JARVIS", 0, winreg.REG_SZ, app_path)
                else:
                    try:
                        winreg.DeleteValue(key, "JARVIS")
                    except FileNotFoundError:
                        pass
            return True, f"Autostart {'enabled' if enabled else 'disabled'}"
        except Exception as exc:
            return False, str(exc)

    def kill_process(self, pid: int) -> bool:
        try:
            import psutil

            psutil.Process(pid).terminate()
            return True
        except Exception:
            return False
