"""Periods and ranges are not amounts; reference figures are not balances."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from payloq_generator.engine import generate_pack
from payloq_llm.answer_checker import (
    AnswerRejected,
    check_answer,
    figures_for_answer,
    numbers_outside_dates,
    require_displayable_answer,
)
from payloq_llm.chat_demo import build_chat_figures
from payloq_schemas.models import GeneratorInput

ROOT = Path(__file__).resolve().parents[1]
PRESETS = sorted(p.parent.name for p in (ROOT / "scenarios").glob("*/input.json"))


def _figures(slug: str, question: str, seed: int = 42):
    data = json.loads((ROOT / "scenarios" / slug / "input.json").read_text(encoding="utf-8"))
    pack = generate_pack(GeneratorInput.model_validate(data), seed=seed)
    return figures_for_answer(build_chat_figures(pack), question)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("The 8-week forecast stays above zero.", []),
        ("Over weeks 1-8 the balance stays positive.", []),
        ("Viikot 1–8 pysyvät plussalla.", []),
        ("8-viikkoinen ennuste ja 12-kuukauden historia.", []),
        ("A 12-month view: -4 313 EUR.", [-4313.0]),
        ("Week 3: -94,528 EUR.", [-94528.0]),
        ("It moved 3-17 699 EUR.", [3.0, -17699.0]),
        ("Cash changed by -8 EUR in week 5.", [-8.0]),
    ],
)
def test_periods_and_ranges_are_not_amounts(text: str, expected: list[float]):
    assert numbers_outside_dates(text) == expected


@pytest.mark.parametrize("slug", PRESETS)
def test_forecast_answer_with_a_period_is_not_withheld(slug: str):
    figures = _figures(slug, "Does the 8-week forecast go below zero?")
    low = min(w["projected_balance"] for w in figures["projection_weeks"])
    answer = (
        f"Over weeks 1-8 of the 8-week forecast the lowest projected balance is {low:.2f} EUR."
    )
    assert check_answer(answer, figures) == []


@pytest.mark.parametrize("slug", PRESETS)
def test_covenant_and_recent_pace_are_in_the_figures(slug: str):
    figures = _figures(slug, "When does cash reach the covenant?")
    data = json.loads((ROOT / "scenarios" / slug / "input.json").read_text(encoding="utf-8"))
    covenant = data["parameters_from_language_model"].get("covenant_min_cash_eur")
    assert figures["covenant_min_cash_eur"] == covenant
    assert "months_of_cash_left_at_recent_pace" in figures
    assert "months_until_covenant_at_recent_pace" in figures
    if figures["months_until_covenant_at_recent_pace"] is not None:
        expected = (figures["cash_end"] - covenant) / figures["average_monthly_cash_fall_recent"]
        assert figures["months_until_covenant_at_recent_pace"] == pytest.approx(expected, abs=0.06)


def test_reference_amounts_next_to_a_dated_balance_are_allowed():
    question = "When does cash fall below the 20 000 EUR bank covenant?"
    figures = _figures("cash_turning_critical_later", question)
    row = figures["history_week_table"][-1]
    covenant = figures["covenant_min_cash_eur"]
    ok = (
        f"The balance on {row['date']} is {row['balance']:.2f} EUR, above the "
        f"{covenant:.0f} EUR covenant."
    )
    assert check_answer(ok, figures) == []
    # A threshold put forward as that date's balance is still caught.
    wrong = f"The balance on {row['date']} is {covenant:.0f} EUR."
    assert check_answer(wrong, figures)


def test_numbers_from_the_question_are_not_invented():
    question = "Would cash stay above 12 345 EUR?"
    figures = _figures("good", question)
    assert figures["numbers_in_question"] == [12345.0]
    assert check_answer("Yes, it stays above 12 345 EUR.", figures) == []


def test_a_withheld_answer_keeps_its_draft():
    figures = _figures("good", "What is the ending cash?")
    with pytest.raises(AnswerRejected) as caught:
        require_displayable_answer("Ending cash is 987 654 321 EUR.", figures)
    assert caught.value.answer == "Ending cash is 987 654 321 EUR."
    assert caught.value.problems
