"""Scorecards read API. Signed-in users only. No live judge call."""

from __future__ import annotations

import json
import os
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
from payloq_api.main import app
from payloq_api.services.judge_toggle import reset_judge_toggle
from payloq_api.services.race import fingpt_record_path
from payloq_api.services.scorecards import board_path
from payloq_benchmark.ranking import FINGPT_TAG

FAKE_OR = "sk-or-v1-fake-OPENROUTER-not-real"
FAKE_ANT = "sk-ant-fake-TESTKEY-not-real"


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(autouse=True)
def _toggle_off(monkeypatch: pytest.MonkeyPatch):
    reset_judge_toggle()
    monkeypatch.setenv("PAYLOQ_CLOUD_BENCH", "1")
    monkeypatch.setenv("OPENROUTER_API_KEY", FAKE_OR)
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_ANT)
    artifact = get_settings().artifact_dir
    for path in (board_path(artifact), fingpt_record_path(artifact)):
        if path.exists():
            path.unlink()
    yield
    reset_judge_toggle()


def _headers(client: TestClient) -> dict[str, str]:
    login = client.post("/api/auth/login", json={"username": "payloq", "password": "payloq"})
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def test_scorecards_require_a_signed_in_user(client: TestClient) -> None:
    denied = client.get("/api/scorecards")
    assert denied.status_code == 401


def test_empty_scorecards_list_the_race_and_stay_off(client: TestClient) -> None:
    response = client.get("/api/scorecards", headers=_headers(client))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["judge"]["name"] == "claude-sonnet-5-5"
    assert body["judge"]["wire_model"] == "anthropic/claude-sonnet-5.5"
    assert body["judge"]["provider"] == "openrouter"
    assert body["judge"]["live"] is False
    assert body["judge_toggle"]["enabled"] is False
    assert body["judge_toggle"]["armed_by_shell"] is False
    assert body["top_count"] == 0
    assert body["why"]["en"] == ""
    assert body["recommendation_ready"] is False
    race = {row["model"]: row for row in body["race"]}
    assert race[FINGPT_TAG]["availability"] == "unverified"
    assert race[FINGPT_TAG]["included"] is False
    assert body["fingpt_warning"] == (
        "FinGPT is unverified. It stays out of the ranking "
        "until a Mac pull of this tag is verified."
    )
    assert body["cost_fields_note"] == "cost fields not counted: parser does not read them."
    assert race["gemma2:2b"]["availability"] == "on"
    assert race["gemma2:9b"]["availability"] == "off"
    assert race["gemma2:9b"]["optional"] is True
    assert body["fingpt"]["availability"] == "unverified"
    blob = response.text
    assert FAKE_OR not in blob
    assert FAKE_ANT not in blob
    assert "ANTHROPIC_API_KEY" not in blob
    assert "OPENROUTER_API_KEY" not in blob


def test_stored_board_is_what_scorecards_reads(client: TestClient) -> None:
    path = board_path(get_settings().artifact_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "rows": [
                    {
                        "model": "mistral:7b",
                        "status": "ranked",
                        "composite": 5,
                        "latency_ms": 40,
                        "judge_score": 5,
                        "resource_use": "cpu",
                        "api_key": FAKE_OR,
                    },
                    {
                        "model": "phi3:mini",
                        "status": "ranked",
                        "composite": 4,
                        "latency_ms": 10,
                        "judge_score": 4,
                        "resource_use": "cpu",
                    },
                    {
                        "model": "gemma2:2b",
                        "status": "below_threshold",
                        "composite": 9,
                        "latency_ms": 1,
                        "agreement": 0.79,
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    response = client.get("/api/scorecards", headers=_headers(client))
    assert response.status_code == 200, response.text
    body = response.json()
    assert [row["model"] for row in body["top"]] == ["mistral:7b", "phi3:mini"]
    assert body["top_count"] == 2
    assert body["ranking_advisory"] is True
    assert body["recommendation_ready"] is True
    assert "Ranked by composite score then latency" in body["why"]["en"]
    assert "Showing 3" not in body["why"]["en"]
    reasons = {row["model"]: row for row in body["others"]}
    assert reasons["gemma2:2b"]["composite"] == 9
    assert reasons["gemma2:2b"]["exclusion_reason"] == "Agreement is below the ranking threshold."
    assert FAKE_OR not in response.text
    assert "ANTHROPIC_API_KEY" not in response.text


def test_fingpt_probe_from_the_app_clears_the_warning(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def present(models, *, host):
        _ = host
        return {model: model == FINGPT_TAG for model in models}

    monkeypatch.setattr("payloq_api.services.race.probe_models", present)
    before = client.get("/api/scorecards", headers=_headers(client))
    assert before.json()["fingpt"]["availability"] == "unverified"
    assert before.json()["fingpt_warning"]
    probed = client.post("/api/scorecards/fingpt-probe", headers=_headers(client))
    assert probed.status_code == 200, probed.text
    body = probed.json()
    assert body["fingpt"]["availability"] == "on"
    assert body["fingpt_warning"] is None
    assert body["fingpt_warning_fi"] is None
    assert body["judge"]["name"] == "claude-sonnet-5-5"
    assert body["judge"]["wire_model"] == "anthropic/claude-sonnet-5.5"
    assert body["judge"]["live"] is False
    assert body["judge_toggle"]["enabled"] is False
    again = client.get("/api/scorecards", headers=_headers(client))
    assert again.json()["fingpt_warning"] is None

    def missing(models, *, host):
        _ = host
        return {model: False for model in models}

    monkeypatch.setattr("payloq_api.services.race.probe_models", missing)
    denied = client.post("/api/scorecards/fingpt-probe", headers=_headers(client))
    assert denied.status_code == 200, denied.text
    assert denied.json()["fingpt"]["availability"] == "unverified"
    assert denied.json()["fingpt_warning"] == (
        "FinGPT is unverified. It stays out of the ranking "
        "until a Mac pull of this tag is verified."
    )


def test_scorecard_costs_follow_the_saved_settings(client: TestClient) -> None:
    from payloq_benchmark.costs import settings_path

    headers = _headers(client)
    artifact = get_settings().artifact_dir
    if settings_path(artifact).exists():
        settings_path(artifact).unlink()
    board = board_path(artifact)
    board.parent.mkdir(parents=True, exist_ok=True)
    board.write_text(
        json.dumps(
            {
                "rows": [
                    {
                        "model": "mistral:7b",
                        "composite": 0.6,
                        "parameter_score": 0.6,
                        "reading_score": 0.6,
                        "mom_score": 0.6,
                        "interpretation_score": 0.6,
                        "latency_ms": 20_000,
                        "tokens_total": 9000,
                        "runs": 3,
                    }
                ]
            }
        )
    )
    payload = client.get("/api/scorecards", headers=headers).json()
    rows = payload["top"] + payload["others"] + payload.get("provisional", [])
    row = next(r for r in rows if r["model"] == "mistral:7b")
    assert row["cost"]["cost_per_run_eur"] > 0
    assert payload["cost_settings"]["runs_per_year"] > 0

    saved = client.post(
        "/api/scorecards/cost-settings",
        headers=headers,
        json={"licence_eur_per_year": {"mistral:7b": 1000}},
    )
    assert saved.status_code == 200, saved.text
    rows = saved.json()["top"] + saved.json()["others"] + saved.json().get("provisional", [])
    paid = next(r for r in rows if r["model"] == "mistral:7b")
    assert paid["cost"]["paid_licence"] is True
    assert paid["cost"]["cost_per_run_eur"] > row["cost"]["cost_per_run_eur"]

    refused = client.post(
        "/api/scorecards/cost-settings", headers=headers, json={"runs_per_year": 0}
    )
    assert refused.status_code == 422
    settings_path(artifact).unlink()
