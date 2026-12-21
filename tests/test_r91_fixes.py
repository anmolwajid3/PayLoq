"""Run 91 fixes: special investment wording, first negative day, prompt rules."""

from __future__ import annotations

from payloq_llm.answer_checker import special_investment_problems
from payloq_llm.chat_demo import client_format_figures
from payloq_llm.prompts import interpretation_prompt


def test_checker_rejects_special_investment_not_in_cash() -> None:
    figures = {"special_investment_eur": 80000}
    problems = special_investment_problems(
        "The special investment of 80 000 EUR is not shown in cash.", figures
    )
    assert problems


def test_checker_allows_special_investment_paid_out_of_cash() -> None:
    figures = {"special_investment_eur": 80000}
    answer = "The special investment of 80 000 EUR was paid out of cash in month 9, so cash fell that month."
    assert special_investment_problems(answer, figures) == []


def test_checker_ignores_when_no_special_investment() -> None:
    assert special_investment_problems("It is not shown in cash.", {}) == []


def test_daily_first_negative_date_is_the_first_day_below_zero() -> None:
    forecast = [
        {"date": "2026-11-16", "balance": 10894},
        {"date": "2026-11-17", "balance": -12177},
        {"date": "2026-11-18", "balance": -35249},
        {"date": "2026-11-21", "balance": -104463},
    ]
    block = client_format_figures({"cashflow_forecast.json": forecast})
    assert block["daily_forecast_first_negative"] == {"date": "2026-11-17", "balance": -12177}
    assert block["daily_forecast_lowest"] == {"date": "2026-11-21", "balance": -104463}


def test_prompt_has_first_negative_and_special_investment_rules() -> None:
    prompt = interpretation_prompt("q", {})
    assert "daily_forecast_first_negative" in prompt
    assert "12. When asked how the special investment" in prompt
    assert "Never say that it is not shown in cash." in prompt
