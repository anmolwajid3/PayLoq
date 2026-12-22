"""Runs left running or pending when the API restarts are marked interrupted."""

import pytest
from sqlmodel import Session, SQLModel, create_engine, select

from payloq_api.models import GenerationRun
from payloq_api.services.generate import mark_interrupted_runs
from payloq_api.services.model_jobs import (
    JobCancelled,
    bind_job,
    check_stop_current,
    finish_job,
    request_stop,
    start_job,
)


def test_restart_marks_running_and_pending_runs_interrupted():
    engine = create_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        for status in ["running", "pending", "ok"]:
            session.add(GenerationRun(source="from_text", status=status))
        session.commit()
        assert mark_interrupted_runs(session) == 2
        statuses = sorted(r.status for r in session.exec(select(GenerationRun)).all())
        assert statuses == ["interrupted", "interrupted", "ok"]


def test_stop_is_seen_by_the_bound_generation_job():
    job = start_job("generation", "Generation from text", stoppable=True)
    bind_job(job)
    try:
        check_stop_current()  # nothing requested yet
        assert request_stop(job) is True
        with pytest.raises(JobCancelled):
            check_stop_current()
    finally:
        bind_job(None)
        finish_job(job)
