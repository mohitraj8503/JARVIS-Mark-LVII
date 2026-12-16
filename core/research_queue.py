"""core/research_queue.py — Re-entrant, isolated research job queue with query reformulation."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass
class ResearchJob:
    job_id: str
    topic: str
    status: str = "pending"
    findings: list[dict[str, str]] = field(default_factory=list)
    report_md: str = ""
    error_detail: str = ""


class ResearchQueue:
    """Runs independent, re-entrant research jobs without shared mutable state."""

    def __init__(self) -> None:
        self.history: list[ResearchJob] = []

    def run_job(
        self,
        topic: str,
        search_fn: Callable[[str], list[dict[str, str]]],
    ) -> ResearchJob:
        job = ResearchJob(job_id=str(uuid.uuid4())[:8], topic=topic.strip())
        queries = [topic.strip(), f"{topic.strip()} overview", f"{topic.strip()} documentation"]
        last_error = ""
        for q in queries:
            try:
                hits = search_fn(q) or []
                if hits:
                    job.findings = hits
                    job.status = "completed"
                    lines = [f"# Research: {topic}", ""]
                    for h in hits:
                        lines.append(f"- [{h.get('title', 'Source')}]({h.get('url', '')}): {h.get('snippet', '')}")
                    job.report_md = "\n".join(lines)
                    self.history.append(job)
                    return job
            except Exception as exc:
                last_error = f"Search step failed for '{q}': {exc}"

        job.status = "failed"
        job.error_detail = last_error or f"All {len(queries)} search queries returned 0 results."
        self.history.append(job)
        return job
