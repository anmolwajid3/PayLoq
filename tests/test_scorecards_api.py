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
    path = board_path(get_settings().artifact_dir)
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
    assert body["why"]["en"] == "No ranked models to show."
    race = {row["model"]: row for row in body["race"]}
    assert race[FINGPT_TAG]["availability"] == "on"
    assert race[FINGPT_TAG]["included"] is True
    assert race["gemma2:2b"]["availability"] == "on"
    assert race["gemma2:9b"]["availability"] == "off"
    assert race["gemma2:9b"]["optional"] is True
    assert body["fingpt"]["availability"] == "on"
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
    assert [row["model"] for row in body["top"]] == ["gemma2:2b", "mistral:7b", "phi3:mini"]
    assert body["top_count"] == 3
    assert body["ranking_advisory"] is True
    assert "Showing 3 ranked models" in body["why"]["en"]
    assert body["top"][0]["spot_check_status"] == "below_threshold"
    reasons = {row["model"]: row["exclusion_reason"] for row in body["others"]}
    assert "gemma2:2b" not in reasons
    assert FAKE_OR not in response.text
    assert "ANTHROPIC_API_KEY" not in response.text
