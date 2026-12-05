"""Scores follow the work order: code calculates, the model reads and explains."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from payloq_benchmark.graders import grade_biggest_line, grade_month_changes, grade_probes
from payloq_benchmark.pack_summary import build_pack_summary, month_changes
from payloq_benchmark.understanding import (
    NOTHING_TO_CHECK,
    grade_understanding,
    stated_annual_revenue_eur,
    stated_figures,
    stated_weeks_until_critical,
)
from payloq_generator.engine import generate_pack, load_input
from payloq_llm.adapters import StubLlmAdapter

ROOT = Path(__file__).resolve().parents[1]


def _preset(name: str = "cash_critical"):
    inp = load_input(ROOT / "scenarios" / name / "input.json")
    return inp, generate_pack(inp, seed=3)


def test_the_figures_carry_the_month_changes_worked_out_by_code() -> None:
    _inp, pack = _preset()
    summary = build_pack_summary(pack)
    rows = summary["monthly_series"]
    changes = summary["monthly_changes"]
    assert len(changes) == len(rows) - 1
    last = changes[-1]
    assert last["revenue"] == pytest.approx(rows[-1]["revenue"] - rows[-2]["revenue"], abs=0.01)
    assert last["month"] == rows[-1]["month"]


def test_month_change_questions_ask_for_directions_not_subtraction() -> None:
    _inp, pack = _preset()
    summary = build_pack_summary(pack)
    truth = month_changes(summary)["last"]
    right = json.dumps({k: ("up" if v > 0 else "down") for k, v in truth.items()})
    wrong = json.dumps({k: ("down" if v > 0 else "up") for k, v in truth.items()})
    assert grade_month_changes(right, summary).score == pytest.approx(1.0)
    moved = [k for k, v in truth.items() if abs(v) >= 1.0]
    assert grade_month_changes(wrong, summary).score == pytest.approx(1 - len(moved) / len(truth))


def test_biggest_line_is_read_from_the_change_table() -> None:
    _inp, pack = _preset()
    summary = build_pack_summary(pack)
    truth = month_changes(summary)["biggest_line"]
    assert grade_biggest_line(json.dumps({"value": truth}), summary).score == 1.0
    other = next(k for k in month_changes(summary)["last"] if k != truth)
    assert grade_biggest_line(json.dumps({"value": other}), summary).score == 0.0


def test_a_correct_stub_scores_full_marks_on_the_new_questions() -> None:
    _inp, pack = _preset()
    summary = build_pack_summary(pack)
    stub = StubLlmAdapter(preset=pack.input.parameters_from_language_model)
    from payloq_benchmark.graders import DEFAULT_PROBES

    answers = {
        p.id: stub.answer_numeric_probe(p.id, p.question_en, summary) for p in DEFAULT_PROBES
    }
    grade = grade_probes(answers, summary)
    assert grade.per_field["_mom"] == pytest.approx(1.0)
    assert grade.per_field["mom_biggest_line"] == pytest.approx(1.0)


def test_stated_figures_include_a_yearly_revenue_in_the_options() -> None:
    assert stated_annual_revenue_eur("small (revenue about 2.3 M EUR / year)") == pytest.approx(
        2_300_000
    )
    assert stated_annual_revenue_eur("liikevaihto 850 000 euroa vuodessa") == pytest.approx(850_000)
    found = stated_figures(
        "A café.", {"industry": "café", "company_size": "revenue 1.2 M EUR / year"}
    )
    assert found["monthly_revenue_start_eur"] == pytest.approx(100_000)


@pytest.mark.parametrize(
    ("text", "weeks"),
    [
        ("Cash turns critical in about three weeks, because bills fall due.", 3),
        ("Kassa muuttuu kriittiseksi noin kolmen viikon päästä.", 3),
        ("Cash goes negative within 5 weeks.", 5),
        ("Sales grow for three weeks in spring.", None),
    ],
)
def test_weeks_until_critical_are_read_from_the_description(text: str, weeks: int | None) -> None:
    assert stated_weeks_until_critical(text) == weeks


def test_understanding_rewards_the_right_situation_and_penalises_a_wrong_one() -> None:
    inp, _pack = _preset()
    params = inp.parameters_from_language_model.model_dump()
    params["field_sources"] = {}
    right = grade_understanding(
        {**params, "scenario_shape": "cash_critical"},
        description_fi=inp.scenario_description.fi,
        description_en=inp.scenario_description.en,
        options=inp.options.model_dump(),
        language="en",
    )
    wrong = grade_understanding(
        {**params, "scenario_shape": "healthy"},
        description_fi=inp.scenario_description.fi,
        description_en=inp.scenario_description.en,
        options=inp.options.model_dump(),
        language="en",
    )
    assert right.per_field["situation"] == 1.0
    assert wrong.per_field["situation"] == 0.0
    assert right.score > wrong.score


def test_made_up_figures_score_zero() -> None:
    inp, _pack = _preset()
    grade = grade_understanding(
        {},
        description_fi=inp.scenario_description.fi,
        description_en=inp.scenario_description.en,
        options=inp.options.model_dump(),
        extraction_error="covenant_min_cash_eur: value 150000.0 does not appear in the description",
    )
    assert grade.score == 0.0
    assert "made up" in grade.notes


def test_figures_called_stated_but_not_in_the_text_lose_points() -> None:
    inp, _pack = _preset()
    params = inp.parameters_from_language_model.model_dump()
    honest = {**params, "scenario_shape": "cash_critical", "field_sources": {}}
    claims = {
        **honest,
        "field_sources": {"starting_cash_eur": "stated", "days_sales_outstanding": "stated"},
    }
    kw = {
        "description_fi": inp.scenario_description.fi,
        "description_en": inp.scenario_description.en,
        "options": inp.options.model_dump(),
    }
    assert grade_understanding(honest, **kw).per_field["no_made_up_figures"] == 1.0
    assert grade_understanding(claims, **kw).per_field["no_made_up_figures"] == 0.0


def test_nothing_to_check_is_not_scored() -> None:
    grade = grade_understanding(
        {"monthly_revenue_start_eur": 1000.0},
        description_fi="Yritys.",
        description_en="A company.",
        options={"industry": "retail", "company_size": "small"},
    )
    assert grade.notes == NOTHING_TO_CHECK


def test_the_judge_rates_the_explanation_and_code_can_only_lower_it(monkeypatch) -> None:
    from payloq_api.services import model_compare as mc
    from payloq_benchmark.graders import GradeDetail

    inp, pack = _preset()
    summary = build_pack_summary(pack)

    def judge(_adapter, **_kw):
        return GradeDetail(score=0.55, notes="restates the symptom", per_field={"factual": 0.5})

    monkeypatch.setattr(mc, "run_llm_judge", judge)
    row = mc.score_model_on_pack(
        adapter=StubLlmAdapter(preset=pack.input.parameters_from_language_model),
        model="stub",
        description_fi=inp.scenario_description.fi,
        description_en=inp.scenario_description.en,
        options=inp.options.model_dump(),
        parameter_key={},
        pack_summary=summary,
        language="en",
        judge_adapter=StubLlmAdapter(),
        judge_model="claude-sonnet-5-5",
    )
    assert row["interpretation_code_score"] == pytest.approx(1.0)
    assert row["interpretation_score"] == pytest.approx(0.55)
    assert row["interpretation_source"] == "judge"
