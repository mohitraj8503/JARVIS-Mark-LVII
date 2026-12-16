"""core/supervisor.py — Circuit breaker, exponential backoff, and supervised sub-agent spawner."""

from __future__ import annotations

import random
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeout
from typing import Any, Callable


class CircuitBreaker:
    def __init__(self, failure_threshold: int = 3, cooldown_s: float = 30.0) -> None:
        self.failure_threshold = failure_threshold
        self.cooldown_s = cooldown_s
        self.failures = 0
        self.opened_at: float | None = None

    def allow(self) -> bool:
        if self.opened_at is None:
            return True
        if time.monotonic() - self.opened_at >= self.cooldown_s:
            return True
        return False

    def record_success(self) -> None:
        self.failures = 0
        self.opened_at = None

    def record_failure(self) -> None:
        self.failures += 1
        if self.failures >= self.failure_threshold:
            self.opened_at = time.monotonic()


def retry_with_backoff(
    fn: Callable[[], Any],
    retries: int = 3,
    base_delay_s: float = 0.2,
    breaker: CircuitBreaker | None = None,
) -> Any:
    if breaker and not breaker.allow():
        raise RuntimeError("Circuit breaker is open; provider temporarily paused.")
    last_exc: Exception | None = None
    for attempt in range(retries):
        try:
            res = fn()
            if breaker:
                breaker.record_success()
            return res
        except Exception as exc:
            last_exc = exc
            if breaker:
                breaker.record_failure()
            if attempt < retries - 1:
                time.sleep(base_delay_s * (2**attempt) + random.uniform(0, 0.05))
    raise RuntimeError(f"Operation failed after {retries} attempts: {last_exc}")


class SubagentSupervisor:
    """Supervised sub-agent runner with concurrency limit, timeout, and structured results."""

    def __init__(self, max_workers: int = 4) -> None:
        self._pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="jarvis-agent")
        self.states: dict[str, str] = {}

    def run_task(
        self,
        agent_id: str,
        fn: Callable[[], Any],
        timeout_s: float = 30.0,
    ) -> dict[str, Any]:
        self.states[agent_id] = "running"
        fut = self._pool.submit(fn)
        try:
            out = fut.result(timeout=timeout_s)
            self.states[agent_id] = "completed"
            return {"ok": True, "agent_id": agent_id, "output": out, "evidence": "completed", "error": None}
        except FuturesTimeout:
            fut.cancel()
            self.states[agent_id] = "timeout"
            return {"ok": False, "agent_id": agent_id, "output": None, "evidence": None, "error": f"Timed out after {timeout_s}s"}
        except Exception as exc:
            self.states[agent_id] = "failed"
            return {"ok": False, "agent_id": agent_id, "output": None, "evidence": None, "error": str(exc)}

    def shutdown(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)
