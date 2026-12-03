"""T22 agreement status, T23 blind spot-check GET, T24 verdict audit.

Figures here are synthetic. They are not copied from a benchmark run.
"""

from __future__ import annotations

import json
import os
from datetime import datetime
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
from payloq_api.services.spotcheck import hidden_path, state_path
from payloq_benchmark.ranking import FINGPT_TAG, JUDGE_NAME
from payloq_benchmark.spotcheck_review import (
    FIXED_SEEDS,
    RANDOM_PER_MODEL,
    RANDOM_SAMPLE_SEED,
    agreement_ratio,
    build_catalog,
    ready_made_scenario_ids,
    spotcheck_models,
    status_from_agreement,
)

FAKE_OR = "sk-or-v1-fake-OPENROUTER-not-real"
FAKE_ANT = "sk-ant-fake-TESTKEY-not-real"
JUDGE_MARK = 0.4142
AUTO_MARK = 0.7171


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
    settings = get_settings()
    for path in (
        state_path(settings.artifact_dir),
        hidden_path(settings.artifact_dir),
        board_path(settings.artifact_dir),
        fingpt_record_path(settings.artifact_dir),
    ):
        if path.exists():
            path.unlink()
    yield
    reset_judge_toggle()


def _headers(client: TestClient) -> dict[str, str]:
    login = client.post("/api/auth/login", json={"username": "payloq", "password": "payloq"})
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _catalog() -> list[dict]:
    return build_catalog(get_settings().repo_root)


def _write_hidden(verdict_for) -> None:
    rows = {}
    for row in _catalog():
        rows[row["row_id"]] = {
            "judge_verdict": verdict_for(row),
            "judge_score": JUDGE_MARK,
            "auto_score": AUTO_MARK,
            "model_answer": "Stored answer for this row.",
            "api_key": FAKE_OR,
        }
    path = hidden_path(get_settings().artifact_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"rows": rows}), encoding="utf-8")


def _write_board() -> None:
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
                        "judge_score": 2,
                        "parameter_score": 5,
                        "reading_score": 5,
                        "mom_score": 5,
                        "interpretation_score": 5,
                        "resource_use": "cpu",
                    },
                    {
                        "model": "phi3:mini",
                        "status": "ranked",
                        "composite": 4,
                        "latency_ms": 10,
                        "judge_score": 2,
                        "resource_use": "cpu",
                    },
                    {
                        "model": "gemma2:2b",
                        "status": "ranked",
                        "composite": 9,
                        "latency_ms": 1,
                        "judge_score": 2,
                        "resource_use": "cpu",
                    },
                    {
                        "model": "llama3.1:8b",
                        "status": "ranked",
                        "composite": 3,
                        "latency_ms": 20,
                        "judge_score": 2,
                        "resource_use": "cpu",
                    },
                ]
            }
        ),
        encoding="utf-8",
    )


def _submit_body(verdict_for) -> dict:
    return {
        "reviewer": "reviewer-one",
        "verdicts": [{"row_id": row["row_id"], "verdict": verdict_for(row)} for row in _catalog()],
    }


def test_t22_agreement_80_ranked_79_below() -> None:
    assert status_from_agreement(0.80) == "ranked"
    assert status_from_agreement(0.79) == "below_threshold"
    eighty = [("agree", "pass")] * 80 + [("disagree", "pass")] * 20
    seventy_nine = [("agree", "pass")] * 79 + [("disagree", "pass")] * 21
    assert agreement_ratio(eighty) == 0.80
    assert agreement_ratio(seventy_nine) == 0.79
    assert status_from_agreement(agreement_ratio(eighty)) == "ranked"
    assert status_from_agreement(agreement_ratio(seventy_nine)) == "below_threshold"
    unsure = [("agree", "pass")] * 8 + [("unsure", "pass")] * 2
    assert agreement_ratio(unsure) == 0.80
    assert status_from_agreement(agreement_ratio(unsure)) == "ranked"
    assert status_from_agreement(0.80, decision="withhold") == "withheld"
    assert status_from_agreement(None) == "decision_pending"


def test_fixed_and_random_sample_is_stable() -> None:
    root = get_settings().repo_root
    scenarios = ready_made_scenario_ids(root)
    assert scenarios
    first = build_catalog(root)
    second = build_catalog(root)
    assert [row["row_id"] for row in first] == [row["row_id"] for row in second]
    models = spotcheck_models()
    assert JUDGE_NAME not in models
    assert "gemma2:9b" not in models
    assert FINGPT_TAG in models
    expected_cases = {(scenario, seed) for scenario in scenarios for seed in FIXED_SEEDS}
    for model in models:
        fixed = [row for row in first if row["set"] == "fixed" and row["model"] == model]
        assert {(row["scenario_id"], row["seed"]) for row in fixed} == expected_cases
        random_rows = [row for row in first if row["set"] == "random" and row["model"] == model]
        assert len(random_rows) == RANDOM_PER_MODEL
    case_sets = []
    for model in models:
        case_sets.append(
            tuple(
                sorted(
                    (row["scenario_id"], row["seed"], row["question_id"])
                    for row in first
                    if row["set"] == "random" and row["model"] == model
                )
            )
        )
    assert len(set(case_sets)) == 1
    assert first[0]["model_answer"] == ""
    assert "judge_score" not in first[0]
    assert RANDOM_SAMPLE_SEED == 42


def test_spotcheck_requires_a_signed_in_user(client: TestClient) -> None:
    assert client.get("/api/spotcheck").status_code == 401
    denied = client.post("/api/spotcheck", json={"reviewer": "reviewer-one", "verdicts": []})
    assert denied.status_code == 401


def test_t23_get_before_submit_omits_judge_and_auto_score(client: TestClient) -> None:
    _write_hidden(lambda _row: "pass")
    response = client.get("/api/spotcheck", headers=_headers(client))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["submitted"] is False
    assert body["judge"]["live"] is False
    assert body["judge_toggle"]["enabled"] is False
    assert body["judge_toggle"]["armed_by_shell"] is False
    assert body["fixed_seeds"] == [1, 2, 3, 42, 99]
    assert body["random_per_model"] == 10
    assert body["rows"]
    blob = response.text
    assert str(JUDGE_MARK) not in blob
    assert str(AUTO_MARK) not in blob
    assert FAKE_OR not in blob
    assert FAKE_ANT not in blob
    assert "ANTHROPIC_API_KEY" not in blob
    assert "OPENROUTER_API_KEY" not in blob
    for row in body["rows"]:
        assert "judge_score" not in row
        assert "auto_score" not in row
        assert "judge_verdict" not in row
        assert "interpretation_score" not in row
        assert row["model_answer"] == "Stored answer for this row."
    assert "judge_score" not in blob
    assert "auto_score" not in blob
    assert "judge_verdict" not in blob


def test_reviewer_name_is_required(client: TestClient) -> None:
    headers = _headers(client)
    missing = client.post(
        "/api/spotcheck",
        headers=headers,
        json={"reviewer": "   ", "verdicts": []},
    )
    assert missing.status_code == 400
    assert missing.json()["detail"] == "Reviewer name is required."


def test_t22_submit_recalculates_status_and_keeps_scores(client: TestClient) -> None:
    catalog = _catalog()
    per_model: dict[str, list[dict]] = {}
    for row in catalog:
        per_model.setdefault(row["model"], []).append(row)
    plan: dict[str, str] = {}
    for model, rows in per_model.items():
        interpretation = [row for row in rows if row["question_id"] == "interpretation"]
        factual = [row for row in rows if row["question_id"] != "interpretation"]
        count = len(interpretation)
        passing = next(k for k in range(count + 1) if k / count >= 0.80)
        if model == "phi3:mini":
            keep = passing
            assert status_from_agreement(keep / count) == "ranked"
        elif model in {"gemma2:2b", "llama3.1:8b"}:
            keep = passing - 1
            assert status_from_agreement(keep / count) == "below_threshold"
        else:
            keep = count
        for index, row in enumerate(interpretation):
            plan[row["row_id"]] = "agree" if index < keep else "disagree"
        for row in factual:
            plan[row["row_id"]] = "disagree"

    _write_hidden(lambda _row: "pass")
    _write_board()
    before = json.loads(board_path(get_settings().artifact_dir).read_text(encoding="utf-8"))
    response = client.post(
        "/api/spotcheck",
        headers=_headers(client),
        json=_submit_body(lambda row: plan[row["row_id"]]),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    by_model = {item["model"]: item for item in body["models"]}
    assert by_model["mistral:7b"]["status"] == "ranked"
    assert by_model["mistral:7b"]["agreement"] == 1.0
    assert by_model["mistral:7b"]["decision_pending"] is False
    assert by_model["phi3:mini"]["agreement"] == 0.80
    assert by_model["phi3:mini"]["status"] == "ranked"
    assert by_model["gemma2:2b"]["status"] == "below_threshold"
    assert by_model["gemma2:2b"]["agreement"] < 0.80
    assert by_model["gemma2:2b"]["decision_pending"] is True
    assert by_model["llama3.1:8b"]["status"] == "below_threshold"
    assert by_model["llama3.1:8b"]["decision_pending"] is True
    assert str(JUDGE_MARK) in response.text
    for row in body["rows"]:
        assert row["judge_score"] == JUDGE_MARK
        assert row["auto_score"] == AUTO_MARK
        assert row["judge_verdict"] == "pass"

    stored = json.loads(board_path(get_settings().artifact_dir).read_text(encoding="utf-8"))
    previous = {row["model"]: row for row in before["rows"]}
    current = {row["model"]: row for row in stored["rows"]}
    for model, old in previous.items():
        for key in ("composite", "latency_ms", "judge_score", "resource_use", "parameter_score"):
            assert current[model].get(key) == old.get(key)
    assert current["gemma2:2b"]["status"] == "below_threshold"
    assert current["gemma2:2b"]["composite"] == 9
    assert current["mistral:7b"]["judge_score"] == 2
    assert current["mistral:7b"]["agreement"] == 1.0
    assert current["phi3:mini"]["agreement"] == 0.80

    board = client.get("/api/scorecards", headers=_headers(client))
    assert board.status_code == 200, board.text
    top = [row["model"] for row in board.json()["top"]]
    assert top == ["mistral:7b", "phi3:mini"] or set(top) == {"mistral:7b", "phi3:mini"}
    assert "gemma2:2b" not in top
    assert "llama3.1:8b" not in top
    others = {row["model"]: row for row in board.json()["others"]}
    assert others["gemma2:2b"]["composite"] == 9
    assert others["gemma2:2b"]["judge_score"] == 2
    assert others["llama3.1:8b"]["composite"] == 3
    assert others["gemma2:2b"]["exclusion_reason"] == "Agreement is below the ranking threshold."
    assert others["llama3.1:8b"]["exclusion_reason"] == "Agreement is below the ranking threshold."
    assert FAKE_OR not in response.text
    assert "ANTHROPIC_API_KEY" not in response.text


def test_t24_audit_logs_reviewer_date_row_id_and_verdict(client: TestClient) -> None:
    _write_hidden(lambda _row: "pass")
    response = client.post(
        "/api/spotcheck",
        headers=_headers(client),
        json=_submit_body(lambda _row: "agree"),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    catalog = _catalog()
    submitted = _submit_body(lambda _row: "agree")
    assert len(body["audit"]) == len(submitted["verdicts"])
    assert len({entry["row_id"] for entry in body["audit"]}) == len(body["audit"])
    seen = {row["row_id"] for row in catalog}
    for entry in body["audit"]:
        assert entry["reviewer"] == "reviewer-one"
        assert entry["verdict"] == "agree"
        assert entry["row_id"] in seen
        parsed = datetime.fromisoformat(entry["date"])
        assert parsed.tzinfo is not None
    listed = client.get("/api/spotcheck", headers=_headers(client))
    assert listed.status_code == 200
    again = listed.json()["audit"]
    assert again[0]["reviewer"] == "reviewer-one"
    assert again[0]["row_id"]
    assert again[0]["verdict"] == "agree"
    assert again[0]["date"]


def test_t24_below_threshold_decision_is_logged_and_shown(client: TestClient) -> None:
    catalog = _catalog()
    per_model: dict[str, list[dict]] = {}
    for row in catalog:
        per_model.setdefault(row["model"], []).append(row)
    plan: dict[str, str] = {}
    for model, rows in per_model.items():
        interpretation = [row for row in rows if row["question_id"] == "interpretation"]
        factual = [row for row in rows if row["question_id"] != "interpretation"]
        keep = len(interpretation) if model != "gemma2:2b" else int(len(interpretation) * 0.80) - 1
        for index, row in enumerate(interpretation):
            plan[row["row_id"]] = "agree" if index < keep else "disagree"
        for row in factual:
            plan[row["row_id"]] = "disagree"
    _write_hidden(lambda _row: "fail")
    _write_board()
    headers = _headers(client)
    # Disagree matches a failing judge, so the kept rows agree with the judge
    # only when the human says disagree. Flip the plan into real verdicts.
    flipped = {
        row_id: ("disagree" if verdict == "agree" else "agree") for row_id, verdict in plan.items()
    }
    submitted = client.post(
        "/api/spotcheck",
        headers=headers,
        json=_submit_body(lambda row: flipped[row["row_id"]]),
    )
    assert submitted.status_code == 200, submitted.text
    pending = {item["model"]: item for item in submitted.json()["models"]}
    assert pending["gemma2:2b"]["status"] == "below_threshold"
    assert pending["gemma2:2b"]["decision_pending"] is True
    assert pending["mistral:7b"]["status"] == "ranked"

    nameless = client.post(
        "/api/spotcheck/decisions",
        headers=headers,
        json={"reviewer": " ", "model": "gemma2:2b", "choice": "withhold"},
    )
    assert nameless.status_code == 400

    withheld = client.post(
        "/api/spotcheck/decisions",
        headers=headers,
        json={"reviewer": "reviewer-one", "model": "gemma2:2b", "choice": "withhold"},
    )
    assert withheld.status_code == 200, withheld.text
    body = withheld.json()
    model = next(item for item in body["models"] if item["model"] == "gemma2:2b")
    assert model["status"] == "withheld"
    assert model["decision_pending"] is False
    assert model["decision"]["choice"] == "withhold"
    assert model["decision"]["reviewer"] == "reviewer-one"
    assert model["decision"]["date"]
    logged = body["decisions"][0]
    assert logged["choice"] == "withhold"
    assert logged["reviewer"] == "reviewer-one"
    assert logged["date"] == model["decision"]["date"]
    assert logged["model"] == "gemma2:2b"
    stored = json.loads(board_path(get_settings().artifact_dir).read_text(encoding="utf-8"))
    gemma = next(row for row in stored["rows"] if row["model"] == "gemma2:2b")
    assert gemma["status"] == "withheld"
    assert gemma["composite"] == 9
    assert gemma["judge_score"] == 2

    # A second below-threshold model is not in this submit. Change-judge is
    # covered by marking phi below as well through a fresh state in the next
    # assertion: phi was ranked, so the action is rejected.
    rejected = client.post(
        "/api/spotcheck/decisions",
        headers=headers,
        json={"reviewer": "reviewer-one", "model": "phi3:mini", "choice": "change_judge"},
    )
    assert rejected.status_code == 400


def test_change_judge_is_logged_and_does_not_change_scores(client: TestClient) -> None:
    catalog = _catalog()
    plan: dict[str, str] = {}
    grouped: dict[str, list[dict]] = {}
    for row in catalog:
        grouped.setdefault(row["model"], []).append(row)
    for model, rows in grouped.items():
        interpretation = [row for row in rows if row["question_id"] == "interpretation"]
        factual = [row for row in rows if row["question_id"] != "interpretation"]
        keep = len(interpretation)
        if model == "llama3.1:8b":
            keep = int(len(interpretation) * 0.80) - 1
        for index, row in enumerate(interpretation):
            plan[row["row_id"]] = "disagree" if index < keep else "agree"
        for row in factual:
            plan[row["row_id"]] = "agree"
    _write_hidden(lambda _row: "fail")
    _write_board()
    headers = _headers(client)
    submitted = client.post(
        "/api/spotcheck",
        headers=headers,
        json=_submit_body(lambda row: plan[row["row_id"]]),
    )
    assert submitted.status_code == 200, submitted.text
    changed = client.post(
        "/api/spotcheck/decisions",
        headers=headers,
        json={"reviewer": "reviewer-two", "model": "llama3.1:8b", "choice": "change_judge"},
    )
    assert changed.status_code == 200, changed.text
    body = changed.json()
    model = next(item for item in body["models"] if item["model"] == "llama3.1:8b")
    assert model["status"] == "below_threshold"
    assert model["decision_pending"] is False
    assert model["decision"]["choice"] == "change_judge"
    assert model["decision"]["reviewer"] == "reviewer-two"
    assert model["decision"]["date"]
    stored = json.loads(board_path(get_settings().artifact_dir).read_text(encoding="utf-8"))
    llama = next(row for row in stored["rows"] if row["model"] == "llama3.1:8b")
    assert llama["composite"] == 3
    assert llama["judge_score"] == 2
    assert llama["latency_ms"] == 20
    assert llama["status"] == "below_threshold"
    assert "ANTHROPIC" not in json.dumps(model["decision"])
