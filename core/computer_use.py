"""core/computer_use.py — Pluggable ComputerUseBackend & observe-plan-act-verify loop."""

from __future__ import annotations

import abc
import threading
from dataclasses import dataclass
from typing import Any, Callable

from core.platform import get_platform


@dataclass
class AgentStepResult:
    step: int
    action: str
    ok: bool
    detail: str


class ComputerUseBackend(abc.ABC):
    @abc.abstractmethod
    def plan_next(self, goal: str, screenshot_bytes: bytes, history: list[AgentStepResult]) -> dict[str, Any]: ...


class DesktopAgentLoop:
    """Executes observe -> plan -> act -> verify with stop hotkey & action budget."""

    def __init__(self, backend: ComputerUseBackend, max_steps: int = 12) -> None:
        self.backend = backend
        self.max_steps = max_steps
        self._stop_event = threading.Event()
        self.active = False

    def stop(self) -> None:
        self._stop_event.set()

    def run(
        self,
        goal: str,
        on_status: Callable[[str], None] | None = None,
    ) -> dict[str, Any]:
        self._stop_event.clear()
        self.active = True
        plat = get_platform()
        history: list[AgentStepResult] = []
        try:
            for step in range(1, self.max_steps + 1):
                if self._stop_event.is_set():
                    return {"ok": False, "stopped": True, "steps": len(history), "reason": "Stopped by user"}
                if on_status:
                    on_status(f"JARVIS is controlling your computer (step {step}/{self.max_steps})")
                shot = plat.screenshot()
                plan = self.backend.plan_next(goal, shot, history)
                act = str(plan.get("action") or "done")
                if act == "done":
                    return {"ok": True, "steps": len(history), "summary": plan.get("summary", "Completed")}
                if act == "click":
                    ok, detail = plat.click(int(plan["x"]), int(plan["y"]))
                elif act == "type":
                    ok, detail = plat.type_text(str(plan.get("text", "")))
                elif act == "hotkey":
                    ok, detail = plat.hotkey(*plan.get("keys", []))
                else:
                    ok, detail = False, f"Unknown action: {act}"
                history.append(AgentStepResult(step=step, action=act, ok=ok, detail=detail))
            return {"ok": False, "steps": len(history), "reason": "Max steps reached"}
        finally:
            self.active = False
