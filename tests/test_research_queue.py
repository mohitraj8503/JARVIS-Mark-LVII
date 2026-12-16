"""tests/test_research_queue.py — Tests for re-entrant ResearchQueue."""

from __future__ import annotations

import unittest

from core.research_queue import ResearchQueue


class TestResearchQueue(unittest.TestCase):
    def test_consecutive_jobs_and_query_reformulation(self):
        rq = ResearchQueue()
        j1 = rq.run_job("Python 3.13", lambda q: [{"title": "Py", "url": "https://python.org", "snippet": "ok"}] if "overview" in q else [])
        j2 = rq.run_job("Sarvam AI", lambda q: [{"title": "Sarvam", "url": "https://docs.sarvam.ai", "snippet": "105b"}])
        self.assertEqual(j1.status, "completed")
        self.assertEqual(j2.status, "completed")
        self.assertNotEqual(j1.job_id, j2.job_id)
        self.assertEqual(len(rq.history), 2)

    def test_explicit_failure_detail_never_silent(self):
        rq = ResearchQueue()
        j = rq.run_job("Missing", lambda q: (_ for _ in ()).throw(RuntimeError("429 rate limit")))
        self.assertEqual(j.status, "failed")
        self.assertIn("429 rate limit", j.error_detail)


if __name__ == "__main__":
    unittest.main()
