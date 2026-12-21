"""One model job at a time, and a way to stop the comparison.

Comparisons and generation runs both use the same Ollama server, so running
two at once makes both slower. This registry lets only one run, lists the
running job, and lets a comparison be stopped between answers.
"""

from __future__ import annotations

import threading
import uuid
from datetime import UTC, datetime
from typing import Any

_LOCK = threading.Lock()
_JOBS: dict[str, dict[str, Any]] = {}
_BOUND = threading.local()


class ModelJobBusy(RuntimeError):
    """Another model job is running."""


class JobCancelled(RuntimeError):
    """Raised inside a job when someone pressed Stop."""


def _now() -> str:
    return datetime.now(UTC).isoformat()


def start_job(kind: str, label: str, *, stoppable: bool) -> str:
    """Reserve the server for one job. Raises ModelJobBusy when another is running."""
    with _LOCK:
        if _JOBS:
            current = next(iter(_JOBS.values()))
            raise ModelJobBusy(
                f"Another job is running ({current['label']}). Stop it first."
            )
        job_id = uuid.uuid4().hex
        _JOBS[job_id] = {
            "id": job_id,
            "kind": kind,
            "label": label,
            "stoppable": stoppable,
            "started_at": _now(),
            "stop_requested": False,
        }
        return job_id


def finish_job(job_id: str | None) -> None:
    if not job_id:
        return
    with _LOCK:
        _JOBS.pop(job_id, None)


def check_stop(job_id: str | None) -> None:
    """Call between model answers. Raises JobCancelled when Stop was pressed."""
    if not job_id:
        return
    with _LOCK:
        job = _JOBS.get(job_id)
        stop = bool(job and job["stop_requested"])
    if stop:
        raise JobCancelled("Stopped by user.")


def request_stop(job_id: str) -> bool:
    with _LOCK:
        job = _JOBS.get(job_id)
        if not job or not job["stoppable"]:
            return False
        job["stop_requested"] = True
        return True


def list_jobs() -> list[dict[str, Any]]:
    with _LOCK:
        return [dict(job) for job in _JOBS.values()]


def bind_job(job_id: str | None) -> None:
    """Tie this thread to a job, so code deep inside a run can check for Stop."""
    _BOUND.job_id = job_id


def check_stop_current() -> None:
    """Check Stop for the job bound to this thread. Call between generation steps."""
    check_stop(getattr(_BOUND, "job_id", None))
