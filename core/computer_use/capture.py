"""core/computer_use/capture.py — Changed-frame detection & DPI coordinate mapping."""

from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass


def pixel_to_screen(px: int, py: int, dpi_scale: float = 1.0, monitor_left: int = 0, monitor_top: int = 0) -> tuple[int, int]:
    """Convert screenshot pixel coordinates to logical OS screen coordinates."""
    scale = dpi_scale if dpi_scale > 0 else 1.0
    return int(round(monitor_left + px / scale)), int(round(monitor_top + py / scale))


@dataclass
class FramePacket:
    image_bytes: bytes
    timestamp: float
    digest: str
    changed: bool


class FrameTracker:
    """Emits only changed frames with timestamps."""

    def __init__(self) -> None:
        self._last_digest: str = ""

    def process(self, image_bytes: bytes) -> FramePacket:
        digest = hashlib.blake2b(image_bytes, digest_size=16).hexdigest()
        changed = digest != self._last_digest
        self._last_digest = digest
        return FramePacket(image_bytes=image_bytes, timestamp=time.time(), digest=digest, changed=changed)
