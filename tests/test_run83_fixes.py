"""Run 83 follow-ups: seeds give their own months, forecast weeks stay in scale,
looping or withheld explanations score low, and "highest cash" is checked."""

from __future__ import annotations

from pathlib import Path

import pytest
from payloq_api.services import model_compare as mc
from payloq_benchmark.graders import grade_interpretation, repeated_share
from payloq_benchmark.pack_summary import build_pack_summary
from payloq_generator.engine import generate_pack, load_input
from payloq_llm.answer_checker import check_answer
from payloq_llm.chat_demo import build_chat_figures
from payloq_validate.checks import validate_pack

ROOT = Path(__file__).resolve().parents[1]
PRESETS = ["good", "weak", "cash_critical", "cash_turning_critical_later"]


def _input(name: str):
    return load_input(ROOT / "scenarios" / name / "input.json")


def test_different_seeds_give_different_monthly_histories() -> None:
    inp = _input("cash_critical")
    firsts = {
        generate_pack(inp, seed=s).monthly_reports.months[0].income_statement.revenue
        for s in range(1, 31)
    }
    # Before the fix only seed % 7 mattered, so at most 7 histories existed.
    assert len(firsts) > 20


@pytest.mark.parametrize("name", PRESETS)
def test_ready_made_presets_have_no_warnings_over_many_seeds(name: str) -> None:
    inp = _input(name)
    for seed in range(1, 41):
        issues = validate_pack(generate_pack(inp, seed=seed)).issues
        warnings = [i.code for i in issues if i.severity == "warning"]
        assert warnings == [], (name, seed, warnings)


def test_a_looping_answer_is_not_understandable() -> None:
    inp = _input("good")
    summary = build_pack_summary(generate_pack(inp, seed=3))
    loop = "Cash falls in week 3. The balance is negative. " * 6
    assert repeated_share(loop) > 0.5
    grade = grade_interpretation(loop, summary, language="en")
    assert grade.per_field["understandable"] == 0.0
    assert grade.score <= 0.4
    assert grade.notes == "repeats itself"


def test_a_withheld_answer_scores_low_on_the_explanation() -> None:
    from payloq_llm.adapters import StubLlmAdapter

    inp = _input("good")
    pack = generate_pack(inp, seed=3)
    summary = build_pack_summary(pack)

    class Wrong(StubLlmAdapter):
        def interpret_figures(self, question, figures):
            _ = (question, figures)
            return f"Cash ends at {summary['cash_end']:.2f} EUR, but falls to -54252.93 EUR."

    row = mc.score_model_on_pack(
        adapter=Wrong(preset=pack.input.parameters_from_language_model),
        model="wrong",
        description_fi=inp.scenario_description.fi,
        description_en=inp.scenario_description.en,
        options=inp.options.model_dump(),
        parameter_key=pack.input.parameters_from_language_model.model_dump(),
        pack_summary=summary,
        language="en",
    )
    assert row["answer_rejected"] is True
    assert row["interpretation_score"] <= mc.WITHHELD_INTERPRETATION_CAP


def test_highest_cash_must_be_the_real_highest_point() -> None:
    pack = generate_pack(_input("cash_critical"), seed=80)
    figures = build_chat_figures(pack)
    high = figures["highest_weekly_cash"]
    first = pack.cash_and_invoices.balance_history[0]
    assert high["balance"] >= first.balance
    good = f"Cash was at its best on {high['date']} with a balance of {high['balance']:,.2f} EUR."
    assert check_answer(good, figures) == []
    if abs(first.balance - high["balance"]) > 1:
        wrong = (
            f"The cash was in the best form on {first.date}, "
            f"with a balance of {first.balance:,.2f} euros."
        )
        assert any("highest cash" in p for p in check_answer(wrong, figures))
    # Other "best" figures are not cash claims.
    assert not any(
        "highest cash" in p for p in check_answer("The best month for sales was 2026-05.", figures)
    )
