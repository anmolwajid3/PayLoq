"""P1–P9 spot-check records. Figures here are synthetic."""

from __future__ import annotations

import json
import os
from pathlib import Path

_tmp = Path(__file__).resolve().parent / "_api_test_data"
_tmp.mkdir(exist_ok=True)
os.environ["PAYLOQ_DATABASE_URL"] = f"sqlite:///{(_tmp / 'test.db').as_posix()}"
os.environ["PAYLOQ_ARTIFACT_DIR"] = str(_tmp / "artifacts")
os.environ["PAYLOQ_JWT_SECRET"] = "test-secret"
os.environ["PAYLOQ_AUTH_USERNAME"] = "payloq"
os.environ["PAYLOQ_AUTH_PASSWORD"] = "payloq"

from payloq_api.config import get_settings

get_settings.cache_clear()

import pytest
from fastapi.testclient import TestClient
from payloq_api.main import app
from payloq_api.services.judge_toggle import reset_judge_toggle
from payloq_api.services.scorecards import board_path
from payloq_api.services.spotcheck import hidden_path, state_path
from payloq_benchmark.graders import grade_fi_quality, wrong_language_marker
from payloq_benchmark.scorecard import classify_wrong_language as scorecard_language
from payloq_benchmark.spotcheck_review import (
    MIN_INTERPRETATION_REVIEWS,
    agreement_for_rows,
    build_catalog,
    status_from_agreement,
)
from payloq_benchmark.spotcheck_review import (
    classify_wrong_language as spotcheck_language,
)

EN_ON_FI = "The cash and the revenue projection fell because the invoice balance was low."
ONE_FINNISH_WORD = "The cash and the revenue changed because kassa held."
PLAIN = "Noted."
JUDGE_MARK = 0.4142


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(autouse=True)
def _clean():
    reset_judge_toggle()
    settings = get_settings()
    for path in (
        state_path(settings.artifact_dir),
        hidden_path(settings.artifact_dir),
        board_path(settings.artifact_dir),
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


def _write_hidden(rows: dict) -> None:
    path = hidden_path(get_settings().artifact_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"rows": rows}), encoding="utf-8")


def _write_board(composite: float = 5, judge_score: float = 2) -> None:
    path = board_path(get_settings().artifact_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "rows": [
                    {
                        "model": "mistral:7b",
                        "composite": composite,
                        "judge_score": judge_score,
                        "latency_ms": 40,
                        "parameter_score": 5,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )


def _board_row() -> dict:
    stored = json.loads(board_path(get_settings().artifact_dir).read_text(encoding="utf-8"))
    return next(row for row in stored["rows"] if row["model"] == "mistral:7b")


def _mistral(question_id: str | None = None) -> list[dict]:
    rows = [row for row in _catalog() if row["model"] == "mistral:7b"]
    if question_id is None:
        return rows
    if question_id == "interpretation":
        return [row for row in rows if row["question_id"] == "interpretation"]
    return [row for row in rows if row["question_id"] != "interpretation"]


def test_p1_spotcheck_and_scorecard_share_wrong_language() -> None:
    assert MIN_INTERPRETATION_REVIEWS == 10
    spot = spotcheck_language(EN_ON_FI, expected_language="fi")
    card = scorecard_language(EN_ON_FI, expected_language="fi")
    assert spot == card == "en-only on FI prompt"
    assert wrong_language_marker(EN_ON_FI, expected_language="fi") == spot
    graded = grade_fi_quality(EN_ON_FI, expected_language="fi")
    assert graded.notes == spot
    assert graded.per_field["en_only"] == 1.0
    assert spotcheck_language(ONE_FINNISH_WORD, expected_language="fi") is None
    assert scorecard_language(ONE_FINNISH_WORD, expected_language="fi") is None
    assert grade_fi_quality(ONE_FINNISH_WORD, expected_language="fi").per_field["en_only"] == 0.0


def test_p1_automatic_failures_are_records_only(client: TestClient) -> None:
    interpretation = _mistral("interpretation")
    blank, timed, wrong, kept = interpretation[:4]
    _write_hidden(
        {
            timed["row_id"]: {"model_answer": PLAIN, "timeout": True},
            wrong["row_id"]: {"model_answer": EN_ON_FI},
            kept["row_id"]: {"model_answer": ONE_FINNISH_WORD},
        }
    )
    _write_board()
    response = client.get("/api/spotcheck", headers=_headers(client))
    assert response.status_code == 200, response.text
    body = response.json()
    review_ids = {row["row_id"] for row in body["rows"]}
    failures = {item["row_id"]: item for item in body["automatic_failures"]}
    assert blank["row_id"] not in review_ids
    assert body["empty_count"] >= 1
    assert blank["row_id"] not in failures
    assert timed["row_id"] not in review_ids
    assert failures[timed["row_id"]]["reason"] == "timed_out"
    assert wrong["row_id"] not in review_ids
    assert failures[wrong["row_id"]]["reason"] == "wrong_language"
    assert failures[wrong["row_id"]]["marker"] == "en-only on FI prompt"
    assert kept["row_id"] in review_ids
    assert kept["row_id"] not in failures
    stored = _board_row()
    assert stored["composite"] == 5
    assert stored["judge_score"] == 2


def test_p3_empty_answers_are_not_review_rows(client: TestClient) -> None:
    answered, blank = _mistral("interpretation")[:2]
    _write_hidden({answered["row_id"]: {"model_answer": PLAIN}})
    _write_board()
    headers = _headers(client)
    listed = client.get("/api/spotcheck", headers=headers)
    assert listed.status_code == 200, listed.text
    body = listed.json()
    assert [row["row_id"] for row in body["rows"]] == [answered["row_id"]]
    assert blank["row_id"] not in {row["row_id"] for row in body["rows"]}
    assert body["empty_count"] >= 1
    saved = client.post(
        "/api/spotcheck",
        headers=headers,
        json={
            "reviewer": "reviewer-one",
            "verdicts": [{"row_id": answered["row_id"], "verdict": "agree"}],
        },
    )
    assert saved.status_code == 200, saved.text
    rejected = client.post(
        "/api/spotcheck",
        headers=headers,
        json={
            "reviewer": "reviewer-one",
            "verdicts": [
                {"row_id": answered["row_id"], "verdict": "agree"},
                {"row_id": blank["row_id"], "verdict": "agree"},
            ],
        },
    )
    assert rejected.status_code == 400
    stored = _board_row()
    assert stored["composite"] == 5
    assert stored["judge_score"] == 2


def test_p6_figures_are_visible_and_the_judge_is_not(client: TestClient) -> None:
    row = _mistral("interpretation")[0]
    _write_hidden(
        {
            row["row_id"]: {
                "model_answer": PLAIN,
                "figures": {"cash_end": 1200, "allowed_facts": ["skip"], "scenario_id": "good"},
                "judge_score": JUDGE_MARK,
                "judge_verdict": "pass",
                "auto_score": 0.7171,
            }
        }
    )
    response = client.get("/api/spotcheck", headers=_headers(client))
    assert response.status_code == 200, response.text
    text = response.text
    assert "1200" in text
    assert "Cash at period end" in text
    assert "0.4142" not in text
    assert "judge_score" not in text
    assert "judge_verdict" not in text
    assert "cash_end" not in text
    shown = next(item for item in response.json()["rows"] if item["row_id"] == row["row_id"])
    assert shown["figures"][0]["label_en"] == "Cash at period end"
    assert shown["figures"][0]["value"] == 1200


def test_p7_field_name_flag_uses_e11(client: TestClient) -> None:
    flagged, clean = _mistral("interpretation")[:2]
    _write_hidden(
        {
            flagged["row_id"]: {"model_answer": "The cash_end is 10."},
            clean["row_id"]: {"model_answer": "Cash at the end is 10."},
        }
    )
    _write_board()
    response = client.get("/api/spotcheck", headers=_headers(client))
    assert response.status_code == 200, response.text
    by_id = {row["row_id"]: row for row in response.json()["rows"]}
    assert flagged["row_id"] in by_id
    assert by_id[flagged["row_id"]]["field_names"] == ["cash_end"]
    clean_names = by_id[clean["row_id"]].get("field_names")
    assert clean_names in (None, [])
    stored = _board_row()
    assert stored["composite"] == 5
    assert stored["judge_score"] == 2


def test_p8_agreement_is_interpretation_only_after_ten(client: TestClient) -> None:
    interpretation = _mistral("interpretation")
    factual = _mistral("factual")[:5]
    assert len(interpretation) >= 10
    first_nine = interpretation[:9]
    tenth = interpretation[9]
    hidden = {
        row["row_id"]: {"model_answer": PLAIN, "judge_verdict": "pass"}
        for row in [*first_nine, *factual]
    }
    _write_hidden(hidden)
    _write_board()
    headers = _headers(client)

    def verdicts_for(rows: list[dict], factual_verdict: str = "disagree") -> list[dict]:
        body = [{"row_id": row["row_id"], "verdict": "agree"} for row in rows]
        body.extend({"row_id": row["row_id"], "verdict": factual_verdict} for row in factual)
        return body

    early = client.post(
        "/api/spotcheck",
        headers=headers,
        json={"reviewer": "reviewer-one", "verdicts": verdicts_for(first_nine)},
    )
    assert early.status_code == 200, early.text
    early_model = next(item for item in early.json()["models"] if item["model"] == "mistral:7b")
    assert early_model["status"] == "decision_pending"
    assert "agreement" not in early_model
    assert _board_row()["composite"] == 5
    assert _board_row()["judge_score"] == 2
    assert "agreement" not in _board_row()

    hidden[tenth["row_id"]] = {"model_answer": PLAIN, "judge_verdict": "pass"}
    _write_hidden(hidden)
    ten = [*first_nine, tenth]
    ranked_verdicts = [
        {"row_id": row["row_id"], "verdict": "agree" if index < 8 else "disagree"}
        for index, row in enumerate(ten)
    ]
    ranked_verdicts.extend({"row_id": row["row_id"], "verdict": "disagree"} for row in factual)
    ranked = client.post(
        "/api/spotcheck",
        headers=headers,
        json={"reviewer": "reviewer-one", "verdicts": ranked_verdicts},
    )
    assert ranked.status_code == 200, ranked.text
    ranked_model = next(item for item in ranked.json()["models"] if item["model"] == "mistral:7b")
    assert ranked_model["agreement"] == 0.80
    assert ranked_model["status"] == "ranked"
    assert status_from_agreement(ranked_model["agreement"]) == "ranked"
    assert _board_row()["composite"] == 5
    assert _board_row()["judge_score"] == 2

    for row_id in list(hidden):
        hidden[row_id] = {"model_answer": PLAIN}
    _write_hidden(hidden)
    state_path(get_settings().artifact_dir).unlink()
    blind = client.post(
        "/api/spotcheck",
        headers=headers,
        json={"reviewer": "reviewer-one", "verdicts": verdicts_for([*first_nine, tenth])},
    )
    assert blind.status_code == 200, blind.text
    blind_model = next(item for item in blind.json()["models"] if item["model"] == "mistral:7b")
    assert blind_model["status"] == "decision_pending"
    assert "agreement" not in blind_model
    pairs = [("agree", "pass")] * 8 + [("disagree", "pass")] * 2
    factual_pairs = [("disagree", "pass")] * 5
    interpretation_rows = [
        {
            "question_id": "interpretation",
            "verdict": human,
            "judge_verdict": judge,
            "model_answer": PLAIN,
            "language": "fi",
        }
        for human, judge in pairs
    ]
    factual_rows = [
        {
            "question_id": "cash_end",
            "verdict": human,
            "judge_verdict": judge,
            "model_answer": PLAIN,
            "language": "fi",
        }
        for human, judge in factual_pairs
    ]
    assert agreement_for_rows(interpretation_rows + factual_rows) == 0.80


def test_p9_audit_has_one_line_per_row(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    rows = _mistral("interpretation")[:3]
    _write_hidden({row["row_id"]: {"model_answer": PLAIN} for row in rows})
    stamps = iter(
        [
            "2026-12-03T01:00:00+00:00",
            "2026-12-03T01:00:01+00:00",
            "2026-12-03T01:00:02+00:00",
        ]
    )
    monkeypatch.setattr("payloq_api.services.spotcheck._now", lambda: next(stamps))
    headers = _headers(client)
    body = {
        "reviewer": "reviewer-one",
        "verdicts": [{"row_id": row["row_id"], "verdict": "agree"} for row in rows],
    }
    first = client.post("/api/spotcheck", headers=headers, json=body)
    assert first.status_code == 200, first.text
    second = client.post("/api/spotcheck", headers=headers, json=body)
    assert second.status_code == 200, second.text
    assert len(second.json()["audit"]) == 3
    assert len({entry["row_id"] for entry in second.json()["audit"]}) == 3
    changed = {
        "reviewer": "reviewer-two",
        "verdicts": [
            {"row_id": rows[0]["row_id"], "verdict": "disagree"},
            {"row_id": rows[1]["row_id"], "verdict": "agree"},
            {"row_id": rows[2]["row_id"], "verdict": "agree"},
        ],
    }
    third = client.post("/api/spotcheck", headers=headers, json=changed)
    assert third.status_code == 200, third.text
    audit = third.json()["audit"]
    assert len(audit) == 3
    updated = next(entry for entry in audit if entry["row_id"] == rows[0]["row_id"])
    assert updated["verdict"] == "disagree"
    assert updated["reviewer"] == "reviewer-two"
    assert updated["date"] == "2026-12-03T01:00:02+00:00"
