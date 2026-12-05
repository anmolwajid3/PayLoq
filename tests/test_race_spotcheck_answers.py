"""A finished race must leave answers the Spot-check tab can read.

The scorecard board and the answer store are separate files. A board can
hold composites while every spot-check answer is still empty. Figures here
are synthetic. They are not copied from a benchmark run.
"""

from __future__ import annotations

import json
import os
import shutil
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

_tmp = Path(__file__).resolve().parent / "_api_test_data"
_tmp.mkdir(exist_ok=True)
os.environ["PAYLOQ_DATABASE_URL"] = f"sqlite:///{(_tmp / 'test.db').as_posix()}"
os.environ["PAYLOQ_ARTIFACT_DIR"] = str(_tmp / "artifacts")
os.environ["PAYLOQ_JWT_SECRET"] = "test-secret"
os.environ["PAYLOQ_AUTH_USERNAME"] = "payloq"
os.environ["PAYLOQ_AUTH_PASSWORD"] = "payloq"

from payloq_api.config import get_settings

get_settings.cache_clear()

from fastapi.testclient import TestClient
from payloq_api.main import app
from payloq_api.services.judge_toggle import reset_judge_toggle
from payloq_api.services.race import fingpt_record_path, job_path
from payloq_api.services.scorecards import board_path, scorecard_payload
from payloq_api.services.spotcheck import hidden_path, spotcheck_payload, state_path
from payloq_benchmark.spotcheck_review import (
    answer_overlays_for_runs,
)

REPO = Path(__file__).resolve().parents[1]


def _answer(model: str, scenario_id: str, seed: int, question_id: str) -> str:
    return f"{model} / {scenario_id} / {seed} / {question_id}"


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(autouse=True)
def _clean(monkeypatch: pytest.MonkeyPatch):
    reset_judge_toggle()
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    artifact = get_settings().artifact_dir
    for path in (
        board_path(artifact),
        job_path(artifact),
        hidden_path(artifact),
        state_path(artifact),
        fingpt_record_path(artifact),
    ):
        if path.exists():
            path.unlink()
    work = artifact / "scorecards" / "race_work"
    if work.exists():
        shutil.rmtree(work)
    yield
    reset_judge_toggle()
    for path in (
        board_path(artifact),
        job_path(artifact),
        hidden_path(artifact),
        state_path(artifact),
        fingpt_record_path(artifact),
    ):
        if path.exists():
            path.unlink()
    if work.exists():
        shutil.rmtree(work)


def _headers(client: TestClient) -> dict[str, str]:
    login = client.post("/api/auth/login", json={"username": "payloq", "password": "payloq"})
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _wait_job(client: TestClient, headers: dict[str, str]) -> dict:
    last = None
    deadline = time.time() + 10
    while time.time() < deadline:
        last = client.get("/api/scorecards/race", headers=headers).json()
        if last["status"] in {"done", "failed"}:
            return last
        time.sleep(0.02)
    raise AssertionError(last)


def _cards(body: dict) -> dict[str, dict]:
    return {row["model"]: row for row in [*body["top"], *body["others"]]}


def test_answer_overlays_keep_text_and_drop_scores() -> None:
    run = SimpleNamespace(
        scenario_id="good",
        detail={
            "interpretation_answer": "  cash rose  ",
            "interpretation_score": 0.25,
            "judge_score": 0.9,
            "timeout": True,
            "language": "fi",
            "figures": {"cash_end": 100, "allowed_facts": ["skip me"], "scenario_id": "good"},
            "probe_answers": {"cash_end": "100", "revenue_last": "   "},
        },
    )
    overlays = answer_overlays_for_runs(model="mistral:7b", seed=2, runs=[run])
    assert set(overlays) == {
        "fixed|mistral:7b|good|2|interpretation",
        "random|mistral:7b|good|2|cash_end",
    }
    fixed = overlays["fixed|mistral:7b|good|2|interpretation"]
    assert fixed["model_answer"] == "cash rose"
    assert fixed["timeout"] is True
    assert fixed["language"] == "fi"
    assert fixed["figures"] == {"cash_end": 100}
    assert "interpretation_score" not in fixed
    assert "judge_score" not in fixed
    assert overlays["random|mistral:7b|good|2|cash_end"]["model_answer"] == "100"


def test_board_composite_can_exist_while_answers_are_empty(tmp_path: Path) -> None:
    path = board_path(tmp_path)
    path.parent.mkdir(parents=True)
    path.write_text(
        json.dumps(
            {
                "rows": [
                    {
                        "model": "mistral:7b",
                        "composite": 0.55,
                        "parameter_score": 0.55,
                        "reading_score": 0.55,
                        "mom_score": 0.55,
                        "interpretation_score": 0.55,
                        "latency_ms": 20,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    sheet = spotcheck_payload(tmp_path, REPO)
    assert sheet["rows"] == []
    assert sheet["empty_count"] > 0
    assert sheet["automatic_failures"] == []
    assert not hidden_path(tmp_path).exists()
    cards = _cards(scorecard_payload(tmp_path))
    assert cards["mistral:7b"]["composite"] == 0.55
