"""Answer-checker parsing for E-09, E-10, and E-11. Figures are synthetic."""

from __future__ import annotations

from payloq_llm.answer_checker import (
    check_answer,
    date_balance_problems,
    field_name_problems,
    numbers_outside_dates,
    ungrounded_number_problems,
    week_table_status,
)
from payloq_schemas.constants import ANSWER_ROUNDING_TOLERANCE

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
