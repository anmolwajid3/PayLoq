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
from payloq_api.services.model_compare import _composite
from payloq_api.services.race import fingpt_record_path, job_path, selected_models
from payloq_api.services.scorecards import board_path, scorecard_payload
from payloq_api.services.spotcheck import hidden_path, spotcheck_payload, state_path
from payloq_benchmark.graders import DEFAULT_PROBES
from payloq_benchmark.runner import BenchmarkResult, ModelRunMetrics
from payloq_benchmark.spotcheck_review import (
    FIXED_SEEDS,
    answer_overlays_for_runs,
    build_catalog,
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


def test_finished_race_fills_spotcheck_answers(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[str, int, bool, bool]] = []

    def fake_run(config, *, scenarios_root=None):
        _ = scenarios_root
        spec = config.models[0]
        model = str(spec.model)
        seed = int(config.seed)
        calls.append((model, seed, bool(config.write_spotcheck), bool(config.judge.enabled)))
        runs = []
        for scenario_id in config.scenario_ids:
            probes = {
                probe.id: _answer(model, scenario_id, seed, probe.id) for probe in DEFAULT_PROBES
            }
            runs.append(
                ModelRunMetrics(
                    model=str(spec.id),
                    scenario_id=scenario_id,
                    adapter="ollama",
                    detail={
                        "interpretation_answer": _answer(
                            model, scenario_id, seed, "interpretation"
                        ),
                        "probe_answers": probes,
                        "interpretation_score": 0.25,
                        "judge_score": 0.9,
                    },
                )
            )
        return BenchmarkResult(
            batch_id="race-answers",
            runs=runs,
            summary={
                "by_model": [
                    {
                        "model": model,
                        "avg_parameter": 0.5,
                        "avg_reading": 0.25,
                        "avg_mom": 0.25,
                        "avg_interpretation": 0.25,
                        "avg_latency_ms": 12,
                        "timeout": False,
                        "timeout_count": 0,
                    }
                ],
                "skipped_models": [],
            },
            out_dir=config.out_dir,
        )

    monkeypatch.setattr("payloq_benchmark.runner.run_benchmark", fake_run)
    monkeypatch.setattr(
        "payloq_api.services.race.probe_models",
        lambda models, host: {model: True for model in models},
    )
    headers = _headers(client)
    started = client.post("/api/scorecards/race", headers=headers, json={})
    assert started.status_code == 202, started.text
    job = _wait_job(client, headers)
    assert job["status"] == "done", job
    assert job["judge_enabled"] is False
    assert "ANTHROPIC_API_KEY" not in json.dumps(job)

    models = selected_models(include_optional=False)
    assert {model for model, _seed, _flag, _judge in calls} == set(models)
    for model in models:
        seeds = {seed for name, seed, _flag, _judge in calls if name == model}
        assert seeds == set(FIXED_SEEDS)
    assert calls
    assert all(flag is False for _model, _seed, flag, _judge in calls)
    assert all(judge is False for _model, _seed, _flag, judge in calls)

    artifact = get_settings().artifact_dir
    work = artifact / "scorecards" / "race_work"
    if work.exists():
        shutil.rmtree(work)

    stored = json.loads(hidden_path(artifact).read_text(encoding="utf-8"))
    catalog = build_catalog(get_settings().repo_root)
    assert set(stored["rows"]) == {row["row_id"] for row in catalog}
    for extra in stored["rows"].values():
        assert set(extra) == {"model_answer"}
        assert "judge_score" not in extra
        assert extra["model_answer"].strip()

    response = client.get("/api/spotcheck", headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["submitted"] is False
    assert body["judge"]["live"] is False
    assert "ANTHROPIC_API_KEY" not in response.text
    fixed = [row for row in body["rows"] if row["set"] == "fixed"]
    random_rows = [row for row in body["rows"] if row["set"] == "random"]
    assert fixed
    assert len(random_rows) == 10 * len(models)
    for row in body["rows"]:
        assert row["model_answer"] == _answer(
            row["model"], row["scenario_id"], row["seed"], row["question_id"]
        )
        assert "No stored answer yet" not in row["model_answer"]
    assert {item["status"] for item in body["models"]} == {"decision_pending"}

    board = client.get("/api/scorecards", headers=headers)
    assert board.status_code == 200, board.text
    cards = _cards(board.json())
    expected = _composite(
        {
            "parameter_score": 0.5,
            "reading_score": 0.25,
            "mom_score": 0.25,
            "interpretation_score": 0.25,
            "fi_quality_score": None,
        }
    )
    for model in models:
        assert cards[model]["composite"] == expected
        assert cards[model]["parameter_score"] == 0.5
        assert cards[model]["status"] == "decision_pending"
    assert "ANTHROPIC_API_KEY" not in board.text
