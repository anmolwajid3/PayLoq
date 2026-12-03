"""Answer-checker parsing for E-09, E-10, and E-11. Figures are synthetic."""

from __future__ import annotations

from pathlib import Path

import pytest
from payloq_generator.engine import generate_pack, load_input
from payloq_llm.answer_checker import (
    check_answer,
    date_balance_problems,
    field_name_problems,
    lowest_balance_problems,
    numbers_outside_dates,
    ungrounded_number_problems,
    week_table_status,
    within_rounding,
)
from payloq_schemas.constants import ANSWER_ROUNDING_TOLERANCE

ROOT = Path(__file__).resolve().parents[1]
SCENARIOS = ("good", "cash_critical", "weak")

FIGURES = {
    "cash_end": 1_300_000.0,
    "currency": "EUR",
    "week_table": [
        {"date": "2020-01-01", "balance": 1234.56, "week": 1},
        {"date": "2020-01-08", "balance": 20.0, "week": 2},
    ],
}


def test_thousands_groups_are_one_value() -> None:
    assert numbers_outside_dates("€1,300,000") == [1_300_000.0]
    assert numbers_outside_dates("1.300.000") == [1_300_000.0]
    assert numbers_outside_dates("1 300 000") == [1_300_000.0]
    assert numbers_outside_dates("210.000") == [210_000.0]
    assert numbers_outside_dates("210,000") == [210_000.0]
    assert numbers_outside_dates("1\u00a0234,56") == [1234.56]
    parsed = numbers_outside_dates("€1,300,000 and 210.000")
    assert 1.3 not in parsed
    assert 1300.0 not in parsed
    assert 210.0 not in parsed
    assert parsed == [1_300_000.0, 210_000.0]


def test_decimal_comma_and_point_are_the_same_value() -> None:
    assert numbers_outside_dates("1,5") == numbers_outside_dates("1.5") == [1.5]
    assert numbers_outside_dates("12,50") == numbers_outside_dates("12.50") == [12.5]
    assert numbers_outside_dates("1.234,56") == numbers_outside_dates("1,234.56") == [1234.56]
    assert numbers_outside_dates("-582,74") == numbers_outside_dates("-582.74") == [-582.74]
    assert ungrounded_number_problems("Cash at period end is 1.300.000 EUR.", FIGURES) == []
    assert ungrounded_number_problems("Cash at period end is 1,300,000 EUR.", FIGURES) == []
    assert ungrounded_number_problems("The balance was 1.234,56 EUR.", FIGURES) == []
    assert ungrounded_number_problems("The balance was 1,234.56 EUR.", FIGURES) == []


def test_years_dates_and_weeks_are_not_checked_as_amounts() -> None:
    text = "In 2026, week 7, on 15.03.2026 the balance was 20.00 EUR."
    assert numbers_outside_dates(text) == [20.0]
    assert numbers_outside_dates("On 2020-01-08 the balance was 20.00 EUR.") == [20.0]
    assert numbers_outside_dates("Viikkolla 12 saldo oli 20,00 EUR.") == [20.0]
    assert ungrounded_number_problems(text, FIGURES) == []
    assert ungrounded_number_problems(
        "In 2026 the balance was 999.00 EUR on 15/03/2026.",
        FIGURES,
    )


def test_incomplete_week_table_status() -> None:
    incomplete = {
        "week_table": [
            {"date": "2020-01-01", "balance": 1234.56, "week": 1},
            {"date": "2020-01-08", "week": 2},
        ]
    }
    assert week_table_status(FIGURES) == "complete"
    assert week_table_status(incomplete) == "incomplete"
    assert week_table_status({"week_table": []}) == "missing"
    assert week_table_status({}) == "missing"

    problems = date_balance_problems(
        "On 2020-01-08 the balance was 20.00 EUR.",
        incomplete,
    )
    assert problems == ["The week table is incomplete."]

    missing = date_balance_problems(
        "On 2020-01-08 the balance was 20.00 EUR.",
        {"week_table": []},
    )
    assert missing == ["The answer gives a date and a balance, but there is no week table."]

    still_pairs = date_balance_problems(
        "On 2020-01-01 the balance was 99.00 EUR.",
        incomplete,
    )
    assert any("2020-01-01" in item for item in still_pairs)
    assert "The week table is incomplete." not in still_pairs


def test_grouped_balance_must_match_the_week_table() -> None:
    assert check_answer("On 2020-01-01 the balance was 1.234,56 EUR.", FIGURES) == []
    assert check_answer("On 2020-01-01 the balance was 1,234.56 EUR.", FIGURES) == []
    assert check_answer("On 2020-01-08 the balance was 20,00 EUR.", FIGURES) == []
    swapped = check_answer("On 2020-01-08 the balance was 1.234,56 EUR.", FIGURES)
    assert swapped
    assert any("2020-01-08" in item for item in swapped)


def test_ungrounded_amount_is_still_rejected() -> None:
    problems = ungrounded_number_problems("Cash at period end is 12.00 EUR.", FIGURES)
    assert problems
    assert any("12.00" in item for item in problems)


def test_field_names_are_still_rejected() -> None:
    assert field_name_problems("Cash at period end is 1.300.000 EUR.", FIGURES) == []
    found = field_name_problems("The cash_end is 1.300.000 EUR.", FIGURES)
    assert found
    assert any("cash_end" in item for item in found)


def test_rounding_tolerance_is_unchanged() -> None:
    assert ANSWER_ROUNDING_TOLERANCE == 0.5
    figures = {"cash_end": 10.2, "week_table": []}
    assert ungrounded_number_problems("Cash at period end is 10.7 EUR.", figures) == []
    assert ungrounded_number_problems("Cash at period end is 10.71 EUR.", figures)


def test_spaces_and_minus_signs() -> None:
    assert numbers_outside_dates("1 234,56") == [1234.56]
    assert numbers_outside_dates("1\u202f234.56") == [1234.56]
    assert numbers_outside_dates("−1 234,56") == [-1234.56]
    assert numbers_outside_dates("- 1 234.56") == [-1234.56]
    assert numbers_outside_dates("1 234,56-") == [-1234.56]
    assert numbers_outside_dates("−582,74") == [-582.74]
    assert numbers_outside_dates("10 and -20") == [10.0, -20.0]


def test_balance_history_is_the_week_table() -> None:
    figures = {
        "balance_history": [
            {"week": 1, "date": "2024-03-02", "balance": 1500.0},
            {"week": 2, "date": "2024-03-09", "balance": 900.5},
        ],
        "projection_from_open_invoices": [
            {"week": 1, "week_end": "2024-03-16", "projected_balance": -40.0},
        ],
    }
    answer = "On 2024-03-09 the balance was 900,50 EUR."
    assert week_table_status(figures) == "complete"
    assert date_balance_problems(answer, figures) == []
    assert check_answer(answer, figures) == []
    assert not any("no week table" in item for item in check_answer(answer, figures))

    projected = "On 2024-03-16 the projected balance was -40.00 EUR."
    assert check_answer(projected, figures) == []


def test_incomplete_only_when_neither_list_is_present() -> None:
    history = {
        "balance_history": [
            {"week": 1, "date": "2024-03-02", "balance": 1500.0},
            {"week": 2, "date": "2024-03-09"},
        ]
    }
    assert week_table_status(history) == "complete"
    paired = date_balance_problems("On 2024-03-02 the balance was 1 500,00 EUR.", history)
    assert paired == []
    missing_balance = date_balance_problems(
        "On 2024-03-09 the balance was 10.00 EUR.",
        history,
    )
    assert "The week table is incomplete." not in missing_balance
    assert not any("no week table" in item for item in missing_balance)

    neither = date_balance_problems(
        "On 2020-01-08 the balance was 20.00 EUR.",
        {"week_table": []},
    )
    assert neither == ["The answer gives a date and a balance, but there is no week table."]
    assert week_table_status({}) == "missing"
    assert week_table_status({"projection_from_open_invoices": []}) == "missing"


def test_lowest_history_balance_ignores_the_projection() -> None:
    figures = {
        "balance_history": [
            {"week": 1, "date": "2024-03-02", "balance": 1500.0},
            {"week": 2, "date": "2024-03-09", "balance": 900.5},
        ],
        "projection_from_open_invoices": [
            {"week": 1, "week_end": "2024-03-16", "projected_balance": -40.0},
        ],
    }
    assert lowest_balance_problems(
        "The lowest history balance was 900,50 EUR.",
        figures,
    ) == []
    wrong = lowest_balance_problems(
        "The lowest history balance was -40.00 EUR.",
        figures,
    )
    assert wrong == [
        (
            "The lowest history balance is 900.50. "
            "It comes from balance history, not the projection."
        )
    ]
    assert check_answer("The lowest history balance was 900.50 EUR.", figures) == []


def test_lowest_projection_balance_uses_its_own_list() -> None:
    figures = {
        "balance_history": [
            {"week": 1, "date": "2024-03-02", "balance": 10.0},
            {"week": 2, "date": "2024-03-09", "balance": 900.5},
        ],
        "projection_from_open_invoices": [
            {"week": 1, "week_end": "2024-03-16", "projected_balance": 400.0},
            {"week": 2, "week_end": "2024-03-23", "projected_balance": -40.0},
        ],
    }
    assert lowest_balance_problems(
        "The lowest projected balance was -40.00 EUR.",
        figures,
    ) == []
    wrong = lowest_balance_problems(
        "The lowest projected balance was 10.00 EUR.",
        figures,
    )
    assert wrong == ["The lowest projection balance is -40.00."]


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_scenario_file_lowest_balances(scenario: str) -> None:
    pack = generate_pack(load_input(ROOT / "scenarios" / scenario / "input.json"), seed=1)
    cash = pack.cash_and_invoices
    figures = {
        "balance_history": [
            {"week": point.week, "date": point.date, "balance": point.balance}
            for point in cash.balance_history
        ],
        "projection_from_open_invoices": [
            {
                "week": week.week,
                "week_end": week.week_end,
                "projected_balance": week.projected_balance,
            }
            for week in cash.projection_from_open_invoices
        ],
    }
    history_min = min(point.balance for point in cash.balance_history)
    projection_min = min(week.projected_balance for week in cash.projection_from_open_invoices)
    history_row = min(cash.balance_history, key=lambda point: point.balance)
    cited = f"On {history_row.date} the balance was {history_row.balance:.2f} EUR."
    assert check_answer(cited, figures) == []
    assert not any("no week table" in item for item in check_answer(cited, figures))
    assert check_answer(
        f"The lowest history balance was {history_min:.2f} EUR.",
        figures,
    ) == []
    assert check_answer(
        f"The lowest projected balance was {projection_min:.2f} EUR.",
        figures,
    ) == []
    if not within_rounding(history_min, projection_min):
        history_wrong = check_answer(
            f"The lowest history balance was {projection_min:.2f} EUR.",
            figures,
        )
        assert any("balance history, not the projection" in item for item in history_wrong)
        projection_wrong = check_answer(
            f"The lowest projected balance was {history_min:.2f} EUR.",
            figures,
        )
        assert any("lowest projection balance" in item for item in projection_wrong)
