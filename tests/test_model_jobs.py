"""One model job at a time, and Stop takes effect between answers."""

import pytest

from payloq_api.services import model_jobs
from payloq_api.services.model_jobs import (
    JobCancelled,
    ModelJobBusy,
    check_stop,
    finish_job,
    list_jobs,
    request_stop,
    start_job,
)


@pytest.fixture(autouse=True)
def _clear_jobs():
    model_jobs._JOBS.clear()
    yield
    model_jobs._JOBS.clear()


def test_second_job_is_refused_until_the_first_finishes():
    first = start_job("comparison", "Model comparison", stoppable=True)
    with pytest.raises(ModelJobBusy):
        start_job("generation", "Generation from text", stoppable=False)
    finish_job(first)
    second = start_job("generation", "Generation from text", stoppable=False)
    finish_job(second)


def test_running_job_is_listed():
    job = start_job("comparison", "Model comparison", stoppable=True)
    listed = list_jobs()
    assert [item["id"] for item in listed] == [job]
    assert listed[0]["stoppable"] is True
    finish_job(job)
    assert list_jobs() == []


def test_stop_is_seen_at_the_next_check():
    job = start_job("comparison", "Model comparison", stoppable=True)
    check_stop(job)  # nothing requested yet
    assert request_stop(job) is True
    with pytest.raises(JobCancelled):
        check_stop(job)
    finish_job(job)


def test_generation_cannot_be_stopped_and_unknown_ids_are_refused():
    job = start_job("generation", "Generation from text", stoppable=False)
    assert request_stop(job) is False
    assert request_stop("no-such-job") is False
    finish_job(job)
