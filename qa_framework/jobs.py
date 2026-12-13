"""Background jobs for the dashboard (Promptfoo evaluations, regression runs).

Each job runs a real framework function in a daemon thread. The registry lives
in this module, so it survives Streamlit reruns within one server process. Job
state reflects what actually happened: the evaluation run id is captured when
the runner creates its database row, and errors are recorded verbatim.
"""

from __future__ import annotations

import threading
import time
import traceback
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable

_lock = threading.Lock()
_jobs: dict[str, "Job"] = {}


@dataclass
class Job:
    job_id: str
    kind: str
    description: str
    started: float = field(default_factory=time.time)
    finished: float | None = None
    status: str = "running"  # running | completed | failed
    eval_run_ids: list[str] = field(default_factory=list)
    result: Any = None
    error: str | None = None
    thread: threading.Thread | None = None

    @property
    def running(self) -> bool:
        return self.status == "running"

    @property
    def elapsed_s(self) -> float:
        return (self.finished or time.time()) - self.started


def start(kind: str, description: str, fn: Callable[..., Any], /, **kwargs: Any) -> Job:
    """Run ``fn(**kwargs, on_start=...)`` in the background.

    ``fn`` must accept an ``on_start`` callback that receives each evaluation
    run id as soon as it exists (all runner entry points do).
    """
    job = Job(job_id=f"JOB-{uuid.uuid4().hex[:8]}", kind=kind, description=description)

    def on_start(eval_run_id: str) -> None:
        job.eval_run_ids.append(eval_run_id)

    def target() -> None:
        try:
            job.result = fn(on_start=on_start, **kwargs)
            failures = _failures(job.result)
            job.status = "failed" if failures else "completed"
            if failures:
                job.error = "\n".join(failures)
        except Exception as exc:
            job.error = f"{type(exc).__name__}: {exc}\n{traceback.format_exc(limit=4)}"
            job.status = "failed"
        finally:
            job.finished = time.time()

    job.thread = threading.Thread(target=target, name=job.job_id, daemon=True)
    with _lock:
        _jobs[job.job_id] = job
    job.thread.start()
    return job


def _failures(result: Any) -> list[str]:
    """Runner entry points report a failed Promptfoo run as ``{"status": "failed", "error": ...}`` instead of raising."""
    items = result if isinstance(result, list) else [result]
    out = []
    for r in items:
        if isinstance(r, dict) and r.get("status") == "failed":
            who = r.get("eval_run_id") or r.get("agent_id") or "run"
            out.append(f"{who}: {r.get('error') or 'failed'}")
    return out


def get(job_id: str | None) -> Job | None:
    return _jobs.get(job_id) if job_id else None


def all_jobs(kind: str | None = None) -> list[Job]:
    with _lock:
        jobs = list(_jobs.values())
    if kind:
        jobs = [j for j in jobs if j.kind == kind]
    return sorted(jobs, key=lambda j: j.started, reverse=True)


def any_running(kind: str | None = None) -> bool:
    return any(j.running for j in all_jobs(kind))
