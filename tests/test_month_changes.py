"""Identifying changes between months: every monthly line, and the biggest revenue move."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from payloq_benchmark.graders import (
    DEFAULT_PROBES,
    grade_biggest_change,
    grade_month_changes,
    grade_probes,
)
from payloq_benchmark.pack_summary import SERIES_FIELDS, build_pack_summary, month_changes
from payloq_generator.engine import generate_pack, load_input
from payloq_llm.adapters import StubLlmAdapter

ROOT = Path(__file__).resolve().parents[1]


def _summary(scenario: str = "weak", seed: int = 3) -> dict:
    pack = generate_pack(load_input(ROOT / "scenarios" / scenario / "input.json"), seed=seed)
    return build_pack_summary(pack)


def test_the_summary_has_one_row_per_month_but_no_answers() -> None:
    summary = _summary()
    rows = summary["monthly_series"]
    assert len(rows) == summary["months"]
    assert set(rows[0]) == {"month", *SERIES_FIELDS}
    # The expected changes are worked out by the grader, never handed to the model.
    text = json.dumps(summary)
    assert "biggest_revenue_change" not in text


def test_changes_are_worked_out_from_the_rows() -> None:
    summary = {
        "monthly_series": [
            {
                "month": "2026-01",
                "revenue": 100.0,
                "costs": 80.0,
                "result": 20.0,
                "cash": 50.0,
                "receivables": 10.0,
            },
            {
                "month": "2026-02",
                "revenue": 160.0,
                "costs": 90.0,
                "result": 70.0,
                "cash": 40.0,
                "receivables": 30.0,
            },
            {
                "month": "2026-03",
                "revenue": 150.0,
                "costs": 95.0,
                "result": 55.0,
                "cash": 20.0,
                "receivables": 25.0,
            },
        ]
    }
    changes = month_changes(summary)
    assert changes["last"] == {
        "revenue": -10.0,
        "costs": 5.0,
        "result": -15.0,
        "cash": -20.0,
        "receivables": -5.0,
    }
    assert changes["biggest_revenue_change"] == {
        "month": "2026-02",
        "direction": "up",
        "change": 60.0,
    }


@pytest.mark.parametrize(
    "scenario", ["good", "weak", "cash_critical", "cash_turning_critical_later"]
)
def test_right_answers_score_full_and_wrong_ones_do_not(scenario: str) -> None:
    summary = _summary(scenario)
    truth = month_changes(summary)
    right = json.dumps(truth["last"])
    assert grade_month_changes(right, summary).score == pytest.approx(1.0)
    wrong_sign = json.dumps({k: -v for k, v in truth["last"].items()})
    assert grade_month_changes(wrong_sign, summary).score < 0.5
    best = truth["biggest_revenue_change"]
    good = json.dumps({"value": best["month"], "direction": best["direction"]})
    assert grade_biggest_change(good, summary).score == pytest.approx(1.0)
    other = "down" if best["direction"] == "up" else "up"
    half = json.dumps({"value": best["month"], "direction": other})
    assert grade_biggest_change(half, summary).score == pytest.approx(0.7)


def test_the_stub_model_answers_every_probe_correctly() -> None:
    summary = _summary("good", 42)
    adapter = StubLlmAdapter()
    answers = {
        probe.id: adapter.answer_numeric_probe(probe.id, probe.question_en, summary)
        for probe in DEFAULT_PROBES
    }
    grade = grade_probes(answers, summary)
    assert grade.per_field["mom_changes"] == pytest.approx(1.0)
    assert grade.per_field["mom_biggest_change"] == pytest.approx(1.0)
    assert grade.per_field["_mom"] == pytest.approx(1.0)


def test_figures_without_monthly_rows_skip_the_change_questions() -> None:
    summary = {"cash_end": 10.0, "revenue_last": 5.0, "mom_revenue_change": 1.0}
    answers = {
        "cash_end": '{"value": 10}',
        "revenue_last": '{"value": 5}',
        "mom_revenue_change": '{"value": 1}',
    }
    grade = grade_probes(answers, summary)
    assert "mom_changes" not in grade.per_field
    assert grade.per_field["_mom"] == pytest.approx(1.0)
