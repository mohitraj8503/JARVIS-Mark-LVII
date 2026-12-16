"""core/skills/loader.py — Skill discovery, validation, permissions & registry."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

ALLOWED_PERMISSIONS = {
    "filesystem",
    "network",
    "shell",
    "screen_control",
    "input_control",
}


@dataclass
class SkillManifest:
    name: str
    description: str
    version: str
    author: str
    platforms: list[str]
    required_permissions: list[str]
    required_api_keys: list[str]
    entry_point: str
    triggers: list[str] = field(default_factory=list)
    enabled: bool = True
    commit_hash: str = ""
    path: Path = Path(".")


class SkillRegistry:
    """Discovers, validates, enables/disables, and queries skills/<name>/skill.yaml."""

    def __init__(self, skills_dir: str | Path = "skills", state_file: str | Path = "config/skills_state.json") -> None:
        self.skills_dir = Path(skills_dir)
        self.state_file = Path(state_file)
        self.skills: dict[str, SkillManifest] = {}
        self._state = self._load_state()
        self.discover()

    def _load_state(self) -> dict[str, Any]:
        if self.state_file.exists():
            try:
                return json.loads(self.state_file.read_text(encoding="utf-8"))
            except Exception:
                pass
        return {"disabled": [], "pinned_commits": {}}

    def _save_state(self) -> None:
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        self.state_file.write_text(json.dumps(self._state, indent=2), encoding="utf-8")

    def discover(self) -> dict[str, SkillManifest]:
        self.skills.clear()
        if not self.skills_dir.exists():
            return self.skills
        disabled = set(self._state.get("disabled", []))
        for folder in sorted(self.skills_dir.iterdir()):
            manifest_path = folder / "skill.yaml"
            if not folder.is_dir() or not manifest_path.exists():
                continue
            data = yaml.safe_load(manifest_path.read_text(encoding="utf-8")) or {}
            perms = [str(p) for p in data.get("required_permissions", [])]
            unknown = set(perms) - ALLOWED_PERMISSIONS
            if unknown:
                raise ValueError(f"Skill '{folder.name}' declares unknown permissions: {unknown}")
            name = str(data.get("name") or folder.name)
            self.skills[name] = SkillManifest(
                name=name,
                description=str(data.get("description") or ""),
                version=str(data.get("version") or "1.0.0"),
                author=str(data.get("author") or "JARVIS"),
                platforms=[str(p) for p in data.get("platforms", ["windows", "linux"])],
                required_permissions=perms,
                required_api_keys=[str(k) for k in data.get("required_api_keys", [])],
                entry_point=str(data.get("entry_point") or "handler.py:run"),
                triggers=[str(t) for t in data.get("triggers", [])],
                enabled=name not in disabled,
                commit_hash=self._state.get("pinned_commits", {}).get(name, ""),
                path=folder,
            )
        return self.skills

    def set_enabled(self, name: str, enabled: bool) -> bool:
        if name not in self.skills:
            return False
        self.skills[name].enabled = enabled
        disabled = set(self._state.get("disabled", []))
        if enabled:
            disabled.discard(name)
        else:
            disabled.add(name)
        self._state["disabled"] = sorted(disabled)
        self._save_state()
        return True

    def query(self, utterance: str) -> list[SkillManifest]:
        q = (utterance or "").lower()
        matches = []
        for sk in self.skills.values():
            if not sk.enabled:
                continue
            if sk.name.lower() in q or any(t.lower() in q for t in sk.triggers):
                matches.append(sk)
        return matches

    def check_permission(self, name: str, permission: str) -> bool:
        sk = self.skills.get(name)
        return bool(sk and sk.enabled and permission in sk.required_permissions)
