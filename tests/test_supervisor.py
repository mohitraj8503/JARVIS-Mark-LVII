"""tests/test_supervisor.py — Tests for CircuitBreaker, retry_with_backoff, and SubagentSupervisor."""

from __future__ import annotations

import time
import unittest

from core.supervisor import CircuitBreaker, SubagentSupervisor, retry_with_backoff


class TestSupervisor(unittest.TestCase):
    def test_circuit_breaker_and_retry(self):
        cb = CircuitBreaker(failure_threshold=2, cooldown_s=60.0)
        attempts = {"n": 0}

        def _flaky():
            attempts["n"] += 1
            if attempts["n"] < 2:
                raise RuntimeError("transient")
            return "ok"

        self.assertEqual(retry_with_backoff(_flaky, retries=3, base_delay_s=0.01, breaker=cb), "ok")

    def test_subagent_supervisor_timeout_and_success(self):
        sup = SubagentSupervisor(max_workers=2)
        try:
            ok_res = sup.run_task("a1", lambda: "done", timeout_s=2.0)
            self.assertTrue(ok_res["ok"])
            self.assertEqual(ok_res["output"], "done")

            to_res = sup.run_task("a2", lambda: time.sleep(0.5), timeout_s=0.05)
            self.assertFalse(to_res["ok"])
            self.assertIn("Timed out", to_res["error"])
        finally:
            sup.shutdown()


if __name__ == "__main__":
    unittest.main()
