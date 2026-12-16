"""core/computer_use/logger.py — Six-clocks JSONL timing logger."""

from __future__ import annotations

import json
import os
import platform
from pathlib import Path
from typing import Any


def default_log_dir() -> Path:
    if platform.system() == "Windows":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    d = base / "Jarvis" / "logs"
    d.mkdir(parents=True, exist_ok=True)
    return d


class ActionTimingLogger:
    def __init__(self, log_file: str | Path | None = None) -> None:
        self.log_file = Path(log_file) if log_file else (default_log_dir() / "computer_use.jsonl")
        self.log_file.parent.mkdir(parents=True, exist_ok=True)

    def log(self, event: dict[str, Any]) -> None:
        with self.log_file.open("a", encoding="utf-8") as f:
            f.write(json.dumps(event) + "\n")
