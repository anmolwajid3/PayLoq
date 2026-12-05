"""T25: the race trigger writes the store Scorecards already reads.

Figures here are synthetic. They are not copied from a benchmark run.
"""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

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
from payloq_api.main import app, on_startup
from payloq_api.services.judge_toggle import (
    product_judge_enabled,
    reset_judge_toggle,
    set_live_judging,
)
from payloq_api.services.model_compare import _composite
from payloq_api.services.race import (
    execute_model,
    fingpt_record_path,
    idle_job,
    job_path,
    normalize_outcome,
    probe_models,
    selected_models,
)
from payloq_api.services.scorecards import board_path
from payloq_benchmark.ranking import FINGPT_TAG, build_scorecard_view
from payloq_benchmark.runner import BenchmarkResult
from payloq_llm.cloud_anthropic import CloudReferenceDisabled, build_product_cloud_adapter

FAKE_OR = "sk-or-v1-fake-OPENROUTER-not-real"
FAKE_ANT = "sk-ant-fake-TESTKEY-not-real"
REPO = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(autouse=True)
def _clean(monkeypatch: pytest.MonkeyPatch):
    reset_judge_toggle()
    monkeypatch.setenv("PAYLOQ_CLOUD_BENCH", "1")
    monkeypatch.setenv("OPENROUTER_API_KEY", FAKE_OR)
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_ANT)
    artifact = get_settings().artifact_dir
    for path in (board_path(artifact), job_path(artifact), fingpt_record_path(artifact)):
        if path.exists():
            path.unlink()
    yield
    reset_judge_toggle()
    for path in (board_path(artifact), job_path(artifact), fingpt_record_path(artifact)):
        if path.exists():
            path.unlink()


def _headers(client: TestClient) -> dict[str, str]:
    login = client.post("/api/auth/login", json={"username": "payloq", "password": "payloq"})
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _wait_job(client: TestClient, headers: dict[str, str]) -> dict:
    last = None
    deadline = time.time() + 5
    while time.time() < deadline:
        last = client.get("/api/scorecards/race", headers=headers).json()
        if last["status"] in {"done", "failed"}:
            return last
        time.sleep(0.02)
    raise AssertionError(last)


def _cards(body: dict) -> dict[str, dict]:
    return {row["model"]: row for row in [*body["top"], *body["others"]]}


def test_race_endpoints_require_a_signed_in_user(client: TestClient) -> None:
    assert client.get("/api/scorecards/race").status_code == 401
    assert client.post("/api/scorecards/race", json={}).status_code == 401
    assert client.post("/api/scorecards/judge", json={"enabled": True}).status_code == 401


def test_selected_models_keep_gemma2_9b_off() -> None:
    models = selected_models(include_optional=False)
    assert models == [
        "mistral:7b",
        "phi3:mini",
        "gemma2:2b",
        "llama3.1:8b",
        FINGPT_TAG,
    ]
    assert "gemma2:9b" not in models
    assert selected_models(include_optional=True)[-1] == "gemma2:9b"


def test_probe_marks_a_missing_tag_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "payloq_api.services.race.list_ollama_models",
        lambda host: {
            "available": True,
            "host": host,
            "models": [{"name": "mistral:7b"}, {"name": FINGPT_TAG}],
        },
    )
    found = probe_models(["mistral:7b", "phi3:mini", FINGPT_TAG], host="http://127.0.0.1:11434")
    assert found["mistral:7b"] is True
    assert found["phi3:mini"] is False
    assert found[FINGPT_TAG] is True


def test_probe_down_host_marks_every_tag_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "payloq_api.services.race.list_ollama_models",
        lambda host: {"available": False, "host": host, "models": []},
    )
    found = probe_models(["mistral:7b", FINGPT_TAG], host="http://127.0.0.1:11434")
    assert found == {"mistral:7b": False, FINGPT_TAG: False}


def test_timeout_and_unavailable_stay_out_of_the_ranked_set() -> None:
    view = build_scorecard_view(
        [
            {
                "model": "mistral:7b",
                "status": "ranked",
                "agreement": 1,
                "composite": 0.9,
                "latency_ms": 1,
                "timeout": True,
                "run_status": "timed_out",
                "excluded_from_ranking": True,
            },
            {"model": "phi3:mini", "unavailable": True},
        ]
    )
    assert view["top"] == []
    cards = _cards(view)
    assert cards["mistral:7b"]["status"] == "timed_out"
    assert cards["mistral:7b"]["exclusion_reason"] == "Timed out."
    assert cards["phi3:mini"]["status"] == "unavailable"
    assert cards["phi3:mini"]["exclusion_reason"] == "Unavailable."
    race = {row["model"]: row for row in view["race"]}
    assert race["phi3:mini"]["availability"] == "unavailable"
    assert race["mistral:7b"]["availability"] == "on"
    assert race["gemma2:9b"]["availability"] == "off"
    assert race[FINGPT_TAG]["availability"] == "unverified"


def test_normalize_timeout_is_excluded_and_has_no_invented_score() -> None:
    row = normalize_outcome("gemma2:2b", {"model": "gemma2:2b", "timeout": True, "timeout_count": 2})
    assert row["run_status"] == "timed_out"
    assert row["excluded_from_ranking"] is True
    assert row["timeout"] is True
    assert row["composite"] == 0
    assert row["flagged_answer_count"] == 1
    assert row["parameter_score"] == 0


def test_execute_model_wraps_one_bench_cell(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    captured: dict = {}

    def fake_run(config, *, scenarios_root=None):
        captured["config"] = config
        captured["root"] = scenarios_root
        tag = config.models[0].model
        if tag == "phi3:mini":
            return BenchmarkResult(
                batch_id="race-test",
                runs=[],
                summary={"by_model": [], "skipped_models": [{"model": tag, "reason": "not pulled"}]},
                out_dir=tmp_path,
            )
        if tag == "gemma2:2b":
            return BenchmarkResult(
                batch_id="race-test",
                runs=[],
                summary={
                    "by_model": [{"model": tag, "timeout": True, "timeout_count": 1}],
                    "skipped_models": [],
                },
                out_dir=tmp_path,
            )
        return BenchmarkResult(
            batch_id="race-test",
            runs=[],
            summary={
                "by_model": [
                    {
                        "model": tag,
                        "avg_parameter": 0.2,
                        "avg_reading": 0.4,
                        "avg_mom": 0.1,
                        "avg_interpretation": 0.3,
                        "avg_latency_ms": 15,
                        "timeout": False,
                        "timeout_count": 0,
                    }
                ],
                "skipped_models": [],
            },
            out_dir=tmp_path,
        )

    monkeypatch.setattr("payloq_benchmark.runner.run_benchmark", fake_run)
    source = Path(execute_model.__code__.co_filename).read_text(encoding="utf-8")
    assert "run_task_b_full_scorecard" not in source

    row = execute_model(
        "mistral:7b",
        judge=False,
        out_dir=tmp_path / "mistral",
        repo_root=REPO,
        host="http://127.0.0.1:11434",
    )
    spec = captured["config"].models[0]
    assert spec.model == "mistral:7b"
    assert spec.adapter == "ollama"
    assert spec.fallback_stub is False
    assert captured["config"].judge.enabled is False
    assert captured["config"].judge.product is False
    assert captured["root"] == REPO
    assert row["avg_latency_ms"] == 15

    execute_model(
        "mistral:7b",
        judge=True,
        out_dir=tmp_path / "judged",
        repo_root=REPO,
        host="http://127.0.0.1:11434",
    )
    assert captured["config"].judge.enabled is True
    assert captured["config"].judge.product is True
    assert captured["config"].judge.adapter == "cloud"
    assert captured["config"].judge.model == "claude-sonnet-5-5"

    missing = execute_model(
        "phi3:mini",
        judge=False,
        out_dir=tmp_path / "phi",
        repo_root=REPO,
        host="http://127.0.0.1:11434",
    )
    assert missing["unavailable"] is True
    timed = execute_model(
        "gemma2:2b",
        judge=False,
        out_dir=tmp_path / "gemma",
        repo_root=REPO,
        host="http://127.0.0.1:11434",
    )
    assert timed["timeout"] is True


def test_product_adapter_uses_only_the_openrouter_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PAYLOQ_CLOUD_BENCH", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    with pytest.raises(CloudReferenceDisabled) as caught:
        build_product_cloud_adapter()
    assert "ANTHROPIC_API_KEY" not in str(caught.value)
    assert FAKE_ANT not in str(caught.value)
    monkeypatch.setenv("OPENROUTER_API_KEY", FAKE_OR)
    adapter = build_product_cloud_adapter()
    assert adapter.model == "claude-sonnet-5-5"
    assert adapter._enabled is True
    assert FAKE_OR not in repr(adapter)


def test_t25_race_write_is_what_scorecards_reads(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[str, bool]] = []

    def probe(models, *, host):
        _ = host
        present = {"mistral:7b", "gemma2:2b", FINGPT_TAG}
        return {model: model in present for model in models}

    def execute(model, *, judge, out_dir, repo_root, host, artifact_dir=None):
        _ = (out_dir, repo_root, host, artifact_dir)
        calls.append((model, judge))
        if model == "gemma2:2b":
            raise TimeoutError("model timed out")
        return {
            "model": model,
            "parameter_score": 0.5,
            "reading_score": 0.5,
            "mom_score": 0.5,
            "interpretation_score": 0.5,
            "latency_ms": 11,
            "resource_use": {"note": "cpu"},
        }

    monkeypatch.setattr("payloq_api.services.race.probe_models", probe)
    monkeypatch.setattr("payloq_api.services.race.execute_model", execute)
    headers = _headers(client)
    started = client.post("/api/scorecards/race", headers=headers, json={})
    assert started.status_code == 202, started.text
    assert FAKE_OR not in started.text
    assert FAKE_ANT not in started.text
    assert "ANTHROPIC_API_KEY" not in started.text
    job = _wait_job(client, headers)
    assert job["status"] == "done"
    assert job["judge_enabled"] is False
    assert job["include_optional"] is False
    assert {item["model"] for item in job["models"]} == set(selected_models(include_optional=False))
    states = {item["model"]: item["state"] for item in job["models"]}
    assert states["mistral:7b"] == "done"
    assert states["phi3:mini"] == "unavailable"
    assert states["gemma2:2b"] == "timed_out"
    assert states["llama3.1:8b"] == "unavailable"
    assert states[FINGPT_TAG] == "done"
    assert [model for model, _judge in calls] == ["mistral:7b", "gemma2:2b", FINGPT_TAG]
    assert all(judge is False for _model, judge in calls)

    stored = json.loads(board_path(get_settings().artifact_dir).read_text(encoding="utf-8"))
    stored_latency = {
        row["model"]: row.get("latency_ms") for row in stored["rows"] if isinstance(row, dict)
    }
    response = client.get("/api/scorecards", headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    cards = _cards(body)
    assert cards["mistral:7b"]["latency_ms"] == stored_latency["mistral:7b"] == 11
    assert cards["mistral:7b"]["parameter_score"] == 0.5
    assert cards["mistral:7b"]["composite"] == _composite(
        {
            "parameter_score": 0.5,
            "reading_score": 0.5,
            "mom_score": 0.5,
            "interpretation_score": 0.5,
            "fi_quality_score": None,
        }
    )
    assert cards[FINGPT_TAG]["latency_ms"] == 11
    assert cards["phi3:mini"]["status"] == "unavailable"
    assert cards["phi3:mini"]["exclusion_reason"] == "Unavailable."
    assert cards["gemma2:2b"]["status"] == "timed_out"
    assert cards["gemma2:2b"]["exclusion_reason"] == "Timed out."
    assert cards["gemma2:2b"]["composite"] == 0
    assert cards["gemma2:2b"]["flagged_answer_count"] == 1
    assert "gemma2:2b" not in {row["model"] for row in body["top"]}
    assert "phi3:mini" not in {row["model"] for row in body["top"]}
    race = {row["model"]: row for row in body["race"]}
    assert race["phi3:mini"]["availability"] == "unavailable"
    assert race[FINGPT_TAG]["availability"] == "on"
    assert race["gemma2:9b"]["availability"] == "off"
    assert race["gemma2:9b"]["optional"] is True
    assert FAKE_OR not in response.text
    assert FAKE_ANT not in response.text
    assert "ANTHROPIC_API_KEY" not in response.text


def test_running_job_is_visible_after_reload(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    entered = threading.Event()
    release = threading.Event()

    def probe(models, *, host):
        _ = host
        return {model: model == "mistral:7b" for model in models}

    def execute(model, *, judge, out_dir, repo_root, host, artifact_dir=None):
        _ = (model, judge, out_dir, repo_root, host, artifact_dir)
        entered.set()
        assert release.wait(5)
        return {
            "model": model,
            "parameter_score": 0.25,
            "reading_score": 0.25,
            "mom_score": 0.25,
            "interpretation_score": 0.25,
            "latency_ms": 4,
        }

    monkeypatch.setattr("payloq_api.services.race.probe_models", probe)
    monkeypatch.setattr("payloq_api.services.race.execute_model", execute)
    headers = _headers(client)
    try:
        started = client.post("/api/scorecards/race", headers=headers, json={})
        assert started.status_code == 202, started.text
        assert entered.wait(5)
        progress = client.get("/api/scorecards/race", headers=headers)
        assert progress.status_code == 200
        assert progress.json()["status"] == "running"
        assert progress.json()["percent"] >= 2
        board = client.get("/api/scorecards", headers=headers)
        assert board.json()["race_job"]["status"] == "running"
        again = client.post("/api/scorecards/race", headers=headers, json={})
        assert again.status_code == 409
        assert "ANTHROPIC_API_KEY" not in again.text
    finally:
        release.set()
    job = _wait_job(client, headers)
    assert job["status"] == "done"
    assert job["started_by"] == "payloq"


def test_optional_model_runs_only_when_asked(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []

    def probe(models, *, host):
        _ = host
        return {model: False for model in models}

    def execute(model, *, judge, out_dir, repo_root, host, artifact_dir=None):
        _ = (judge, out_dir, repo_root, host, artifact_dir)
        calls.append(model)
        return {"model": model, "unavailable": True}

    monkeypatch.setattr("payloq_api.services.race.probe_models", probe)
    monkeypatch.setattr("payloq_api.services.race.execute_model", execute)
    headers = _headers(client)
    started = client.post(
        "/api/scorecards/race",
        headers=headers,
        json={"include_optional": True},
    )
    assert started.status_code == 202, started.text
    job = _wait_job(client, headers)
    assert job["include_optional"] is True
    assert job["models_total"] == 6
    assert "gemma2:9b" in {item["model"] for item in job["models"]}
    assert calls == []
    body = client.get("/api/scorecards", headers=headers).json()
    race = {row["model"]: row for row in body["race"]}
    assert race["gemma2:9b"]["availability"] == "unavailable"


def test_live_judging_toggle_is_logged_and_resets(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    headers = _headers(client)
    before = client.get("/api/scorecards", headers=headers)
    assert before.json()["judge_toggle"]["enabled"] is False
    assert before.json()["judge"]["live"] is False
    with caplog.at_level("INFO", logger="payloq.judge_toggle"):
        turned = client.post("/api/scorecards/judge", headers=headers, json={"enabled": True})
    assert turned.status_code == 200, turned.text
    body = turned.json()
    assert body["enabled"] is True
    assert body["updated_by"] == "payloq"
    assert body["updated_at"]
    assert body["armed_by_shell"] is False
    assert body["resets_on_restart"] is True
    assert "payloq" in caplog.text
    assert body["updated_at"] in caplog.text
    assert FAKE_OR not in turned.text
    assert "ANTHROPIC_API_KEY" not in turned.text
    seen = client.get("/api/scorecards", headers=headers).json()
    assert seen["judge"]["live"] is True
    assert seen["judge"]["name"] == "claude-sonnet-5-5"
    assert seen["judge"]["wire_model"] == "anthropic/claude-sonnet-5.5"

    path = job_path(get_settings().artifact_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    stale = idle_job()
    stale["status"] = "running"
    stale["percent"] = 30
    path.write_text(json.dumps(stale), encoding="utf-8")
    on_startup()
    assert product_judge_enabled() is False
    restarted = client.get("/api/scorecards", headers=headers).json()
    assert restarted["judge_toggle"]["enabled"] is False
    assert restarted["judge"]["live"] is False
    assert restarted["race_job"]["status"] == "failed"
    assert "restarted" in restarted["race_job"]["error"]
    assert "ANTHROPIC_API_KEY" not in json.dumps(restarted["race_job"])


def test_judge_flag_follows_the_toggle_and_the_openrouter_key(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    flags: list[bool] = []

    def probe(models, *, host):
        _ = host
        return {model: model == "mistral:7b" for model in models}

    def execute(model, *, judge, out_dir, repo_root, host, artifact_dir=None):
        _ = (out_dir, repo_root, host, artifact_dir)
        flags.append(judge)
        return {"model": model, "parameter_score": 0.2, "latency_ms": 2}

    monkeypatch.setattr("payloq_api.services.race.probe_models", probe)
    monkeypatch.setattr("payloq_api.services.race.execute_model", execute)
    headers = _headers(client)

    set_live_judging(True, username="payloq")
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    missing = client.post("/api/scorecards/race", headers=headers, json={})
    assert missing.status_code == 202, missing.text
    job = _wait_job(client, headers)
    assert job["judge_enabled"] is False
    assert job["judge_note"]
    assert "OpenRouter" in job["judge_note"]
    assert "ANTHROPIC_API_KEY" not in job["judge_note"]
    assert flags == [False]

    flags.clear()
    monkeypatch.setenv("OPENROUTER_API_KEY", FAKE_OR)
    set_live_judging(True, username="payloq")
    armed = client.post("/api/scorecards/race", headers=headers, json={})
    assert armed.status_code == 202, armed.text
    job = _wait_job(client, headers)
    assert job["status"] == "done"
    assert job["judge_enabled"] is True
    assert flags == [True]
    assert FAKE_OR not in armed.text
    assert "ANTHROPIC_API_KEY" not in json.dumps(job)


def test_judge_status_says_whether_the_key_is_set_without_showing_it(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = _headers(client)
    monkeypatch.setenv("OPENROUTER_API_KEY", FAKE_OR)
    got = client.get("/api/scorecards/judge-status", headers=headers)
    assert got.status_code == 200
    assert got.json()["key_set"] is True
    assert FAKE_OR not in got.text
    monkeypatch.setenv("OPENROUTER_API_KEY", "  ")
    assert client.get("/api/scorecards/judge-status", headers=headers).json()["key_set"] is False
