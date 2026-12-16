"""core/platform/__init__.py — Runtime platform factory."""

from __future__ import annotations

import platform as _platform

from core.platform.base import PlatformInterface
from core.platform.linux import LinuxPlatform
from core.platform.windows import WindowsPlatform


def get_platform(system_name: str | None = None) -> PlatformInterface:
    sys_name = (system_name or _platform.system()).strip()
    if sys_name == "Windows":
        return WindowsPlatform()
    return LinuxPlatform()
