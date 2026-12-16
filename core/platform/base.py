"""core/platform/base.py — Unified Windows + Linux platform interface."""

from __future__ import annotations

import abc
from pathlib import Path
from typing import Any


class PlatformInterface(abc.ABC):
    os_name: str = "Unknown"

    @abc.abstractmethod
    def open_app(self, app_name: str) -> tuple[bool, str]: ...

    @abc.abstractmethod
    def focus_window(self, title_substr: str) -> tuple[bool, str]: ...

    @abc.abstractmethod
    def list_windows(self) -> list[dict[str, Any]]: ...

    @abc.abstractmethod
    def screenshot(self, region: tuple[int, int, int, int] | None = None) -> bytes: ...

    @abc.abstractmethod
    def click(self, x: int, y: int, button: str = "left") -> tuple[bool, str]: ...

    @abc.abstractmethod
    def type_text(self, text: str) -> tuple[bool, str]: ...

    @abc.abstractmethod
    def hotkey(self, *keys: str) -> tuple[bool, str]: ...

    @abc.abstractmethod
    def clipboard_get(self) -> str: ...

    @abc.abstractmethod
    def clipboard_set(self, text: str) -> bool: ...

    @abc.abstractmethod
    def notify(self, title: str, message: str) -> tuple[bool, str]: ...

    def get_user_directories(self) -> dict[str, Path]:
        home = Path.home()
        return {
            "home": home,
            "desktop": home / "Desktop",
            "downloads": home / "Downloads",
            "documents": home / "Documents",
            "pictures": home / "Pictures",
        }

    @abc.abstractmethod
    def set_autostart(self, enabled: bool, app_path: str) -> tuple[bool, str]: ...

    @abc.abstractmethod
    def kill_process(self, pid: int) -> bool: ...
