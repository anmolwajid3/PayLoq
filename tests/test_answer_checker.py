"""Answer-checker parsing for E-09, E-10, and E-11. Figures are synthetic."""

from __future__ import annotations

import json
from pathlib import Path

from payloq_llm.answer_checker import (
    check_answer,
    date_balance_problems,
    field_name_problems,
    lowest_balance_problems,
    numbers_outside_dates,
    ungrounded_number_problems,
    week_table_status,
)
from payloq_schemas.constants import ANSWER_ROUNDING_TOLERANCE

ROOT = Path(__file__).resolve().parents[1]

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
    assert week_table_status({"week_table": []}) == "incomplete"
    assert week_table_status({}) == "incomplete"

    problems = date_balance_problems(
        "On 2020-01-08 the balance was 20.00 EUR.",
        incomplete,
    )
    assert problems == ["The week table is incomplete."]

    missing = date_balance_problems(
        "On 2020-01-08 the balance was 20.00 EUR.",
        {"week_table": []},
    )
    assert missing == ["The week table is incomplete."]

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
    assert numbers_outside_dates("330,000") == [330_000.0]
    assert numbers_outside_dates("€330,000") == [330_000.0]
    assert numbers_outside_dates("-80,610") == [-80_610.0]
    assert numbers_outside_dates("330.50") == [330.50]
    assert numbers_outside_dates("330,50") == [330.50]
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
        {},
    )
    assert neither == ["The week table is incomplete."]
    assert week_table_status({}) == "incomplete"
    assert week_table_status({"balance_history": [], "projection_from_open_invoices": []}) == (
        "incomplete"
    )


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


def _cash_file(scenario: str) -> dict:
    path = ROOT / "scenarios" / scenario / "cash_and_invoices.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _cash_figures(scenario: str) -> dict:
    cash = _cash_file(scenario)
    return {
        "balance_history": cash["balance_history"],
        "projection_from_open_invoices": cash["projection_from_open_invoices"],
    }


def test_scenario_cash_files_match_the_required_balances() -> None:
    good = _cash_file("good")
    good_hist = min(good["balance_history"], key=lambda row: row["balance"])
    good_end = good["balance_history"][-1]
    assert good_hist == {"date": "2026-05-09", "balance": 287739}
    assert good_end == {"date": "2026-10-31", "balance": 330000}

    critical = _cash_file("cash_critical")
    critical_hist = min(critical["balance_history"], key=lambda row: row["balance"])
    critical_proj = min(
        critical["projection_from_open_invoices"],
        key=lambda row: row["projected_balance"],
    )
    assert critical_hist["date"] == "2026-10-31"
    assert critical_hist["balance"] == 45000
    assert critical_proj["week"] == 3
    assert critical_proj["week_end"] == "2026-11-21"
    assert critical_proj["projected_balance"] == -80610

    weak = _cash_file("weak")
    weak_hist = min(weak["balance_history"], key=lambda row: row["balance"])
    weak_proj = min(
        weak["projection_from_open_invoices"],
        key=lambda row: row["projected_balance"],
    )
    assert weak_hist["date"] == "2026-10-31"
    assert weak_hist["balance"] == 85000
    assert weak_proj["week"] == 2
    assert weak_proj["week_end"] == "2026-11-14"
    assert weak_proj["projected_balance"] == 99025


def test_good_fixture_answers_pass_and_a_wrong_balance_fails() -> None:
    figures = _cash_figures("good")
    cash_end = "Cash was €330,000 at the end of the period on 2026-10-31."
    lowest = "The lowest history balance was 287,739 EUR on 2026-05-09."
    on_date = "On 2026-05-09 the balance was 287,739 EUR."
    assert check_answer(cash_end, figures) == []
    assert check_answer(lowest, figures) == []
    assert check_answer(on_date, figures) == []
    wrong = check_answer("On 2026-05-09 the balance was €330,000.", figures)
    assert wrong
    assert any("2026-05-09" in item for item in wrong)


def test_cash_critical_fixture_lowest_balances() -> None:
    figures = _cash_figures("cash_critical")
    history = "The lowest history balance was 45,000 EUR on 2026-10-31."
    projected = "The lowest projected balance was -80,610 EUR in week 3, ending 2026-11-21."
    assert check_answer(history, figures) == []
    assert check_answer(projected, figures) == []
    assert numbers_outside_dates("-80,610") == [-80610.0]
    swapped = lowest_balance_problems(
        "The lowest history balance was -80,610 EUR.",
        figures,
    )
    assert any("balance history, not the projection" in item for item in swapped)


def test_weak_fixture_lowest_balances() -> None:
    figures = _cash_figures("weak")
    history = "The lowest history balance was 85,000 EUR on 2026-10-31."
    projected = "The lowest projected balance was 99,025 EUR in week 2, ending 2026-11-14."
    assert check_answer(history, figures) == []
    assert check_answer(projected, figures) == []
    swapped = lowest_balance_problems(
        "The lowest projected balance was 85,000 EUR.",
        figures,
    )
    assert swapped == ["The lowest projection balance is 99025.00."]


def test_good_cash_change_accepts_the_history_diff() -> None:
    """330000 − 287739 = 42261. That derived change is allowed. A negation is not."""
    figures = _cash_figures("good")
    history = figures["balance_history"]
    assert history[-1]["balance"] - history[0]["balance"] == 42261
    assert numbers_outside_dates("42,261") == [42261.0]
    assert numbers_outside_dates("+42261") == [42261.0]
    assert numbers_outside_dates("-330000") == [-330000.0]
    assert numbers_outside_dates("39922") == [39922.0]
    assert check_answer("42,261", figures) == []
    assert check_answer("+42261", figures) == []
    assert check_answer("Cash changed by 42,261 EUR.", figures) == []
    assert check_answer("Cash changed by 42261.4 EUR.", figures) == []
    negative = check_answer("-330000", figures)
    assert negative
    assert any("-330000.00" in item for item in negative)
    wrong = check_answer("39922", figures)
    assert wrong
    assert any("39922.00" in item for item in wrong)
    assert check_answer("Cash changed by 42261.6 EUR.", figures)


def test_derived_sum_min_and_max_use_the_rounding_tolerance() -> None:
    figures = {
        "balance_history": [
            {"date": "2020-01-01", "balance": 10.0},
            {"date": "2020-01-08", "balance": 25.0},
        ]
    }
    assert check_answer("Cash changed by 15 EUR.", figures) == []
    assert check_answer("The balances sum to 35 EUR.", figures) == []
    assert check_answer("The lowest balance was 10.00 EUR.", figures) == []
    assert check_answer("The highest balance was 25.00 EUR.", figures) == []
    assert ungrounded_number_problems("Cash changed by -10 EUR.", figures)


def _good_figures_with_input() -> dict:
    return {
        "balance_history": [{"date": "2026-10-31", "balance": 330000}],
        "input": {
            "parameters_from_language_model": {
                "cost_shares_of_revenue": {
                    "materials": 0.36,
                    "services": 0.08,
                    "personnel": 0.33,
                    "other": 0.14,
                },
                "monthly_revenue_growth": 0.008,
            }
        },
        "monthly_reports": {"months": [{"month": "2026-10", "income_statement": {"revenue": 224033}}]},
    }


def test_shares_written_as_percent_are_grounded() -> None:
    figures = _good_figures_with_input()
    text = "Materiaalit 36 %, henkilöstö 33 % ja muut kulut 14 prosenttia; kasvu 0,8 %."
    assert ungrounded_number_problems(text, figures) == []
    assert ungrounded_number_problems("Materials were 36% of revenue.", figures) == []


def test_wrong_percent_is_still_rejected() -> None:
    figures = _good_figures_with_input()
    problems = ungrounded_number_problems("Materiaalit 45 % liikevaihdosta.", figures)
    assert problems == ["45.00 is not in the figures within the rounding tolerance."]


def test_year_at_sentence_end_and_month_labels_are_not_amounts() -> None:
    assert numbers_outside_dates("Tilanne lokakuussa 2026.") == []
    assert numbers_outside_dates("Kuukausi 2026-10 ja 10/2026 sekä 10.2026.") == []
    assert numbers_outside_dates("Revenue in 2026-10 was 224 033 EUR.") == [224033.0]
    figures = _good_figures_with_input()
    assert ungrounded_number_problems("Kassa oli 330 000 € lokakuussa 2026.", figures) == []


def test_tenfold_cash_is_still_rejected() -> None:
    figures = _good_figures_with_input()
    problems = ungrounded_number_problems("Kassa on 3 300 000 €.", figures)
    assert problems == ["3300000.00 is not in the figures within the rounding tolerance."]


def test_dates_with_month_names_are_not_amounts() -> None:
    assert numbers_outside_dates("On May 9, 2026 the balance was €287,739.") == [287739.0]
    assert numbers_outside_dates("Cash on 31 October 2026 and on Nov 7.") == []
    assert numbers_outside_dates("Kassa 9. toukokuuta 2026 oli 287 739 €.") == [287739.0]
    assert numbers_outside_dates("Kassa 31.10.2026 ja 7 marraskuuta.") == []
    assert numbers_outside_dates("May 9 items cost 12 EUR") == [12.0]


def _lowest_figures() -> dict:
    return {
        "balance_history": [
            {"date": "2026-05-09", "balance": 287739},
            {"date": "2026-10-31", "balance": 330000},
        ],
        "projection_from_open_invoices": [
            {"week": 1, "week_end": "2026-11-07", "projected_balance": 384908},
        ],
    }


def test_lowest_amount_may_follow_a_heading_or_the_date_sentence() -> None:
    figures = _lowest_figures()
    for text in (
        "The lowest cash balance was €287,739 on May 9, 2026.",
        "**Lowest cash balance:**\n- Amount: €287,739\n- Date: May 9, 2026",
        "The lowest cash balance occurred on May 9, 2026. The balance was €287,739.",
        "### Lowest Cash Balance\nThe lowest cash balance was **€287,739** on **May 9, 2026**.",
    ):
        assert check_answer(text, figures) == [], text


def test_lowest_without_the_right_amount_is_still_rejected() -> None:
    figures = _lowest_figures()
    assert lowest_balance_problems("The lowest cash balance was €330,000.", figures)
    assert lowest_balance_problems("**Lowest cash balance:**\n- Amount: €330,000", figures)


def test_list_bullets_and_line_breaks_are_not_minus_signs() -> None:
    assert numbers_outside_dates("- Amount: €287,739\n- Date: May 9, 2026") == [287739.0]
    assert numbers_outside_dates("- 287 739 €\n* 330 000 €") == [287739.0, 330000.0]
    assert numbers_outside_dates("Change: -11 678 €") == [-11678.0]
    assert numbers_outside_dates("Muutos 1 234,56- €") == [-1234.56]


def test_invoice_ids_are_not_amounts() -> None:
    assert numbers_outside_dates("Invoices P-2650 and S-2602 (50 207 €).") == [50207.0]


def test_hedged_round_numbers_near_a_figure_pass() -> None:
    figures = {"open_invoices": [{"amount_incl_vat": 20436}, {"amount_incl_vat": 20045}]}
    assert ungrounded_number_problems("Two invoices are over €20,000.", figures) == []
    assert ungrounded_number_problems("Kaksi laskua on yli 20 000 €.", figures) == []
    # Not hedged, not round, or not near any figure: still rejected.
    assert ungrounded_number_problems("One invoice is €20,000.", figures)
    assert ungrounded_number_problems("Two invoices are over €20,100.", figures)
    assert ungrounded_number_problems("Cash is about €900,000.", figures)


def test_lowest_month_end_cash_from_monthly_reports_passes() -> None:
    figures = {
        "balance_history": [{"date": "2026-05-09", "balance": 287739}],
        "monthly_reports": {
            "months": [
                {"month": "2025-12", "balance_sheet": {"assets": {"cash": 267442}}},
                {"month": "2026-10", "balance_sheet": {"assets": {"cash": 330000}}},
            ]
        },
    }
    assert lowest_balance_problems("The lowest cash was €267,442 in December 2025.", figures) == []
    assert lowest_balance_problems("The lowest cash was €287,739 on May 9, 2026.", figures) == []
    assert lowest_balance_problems("The lowest cash was €330,000.", figures)


def test_a_sign_before_the_currency_belongs_to_the_amount() -> None:
    assert numbers_outside_dates("Operating profit was -€16,139.") == [-16139.0]
    assert numbers_outside_dates("Liiketulos oli -16 139 €.") == [-16139.0]
    assert numbers_outside_dates("Tulos −EUR 17 733") == [-17733.0]


def test_a_fall_in_words_matches_a_negative_figure() -> None:
    figures = {
        "key_figures": {"cash_change_over_history": {"change_eur": -140679}},
        "monthly_reports": {"months": [{"income_statement": {"operating_profit": -16139}}]},
        "balance_history": [{"date": "2026-10-31", "balance": 85000}],
    }
    assert ungrounded_number_problems("Cash fell by €140,679 over the 26 weeks.", figures) == []
    assert ungrounded_number_problems("Kassa laski 140 679 €.", figures) == []
    assert ungrounded_number_problems("October ended with a loss of €16,139.", figures) == []
    assert ungrounded_number_problems("Lokakuun liiketappio oli 16 139 €.", figures) == []
    # Without a fall word, or for a positive figure, the sign is still checked.
    assert ungrounded_number_problems("Operating profit was €16,139.", figures)
    assert ungrounded_number_problems("Cash fell to €-85,000.", figures)


def test_a_span_of_weeks_or_months_is_not_an_amount() -> None:
    assert numbers_outside_dates("Over the 26 weeks cash fell by 140 679 €.") == [140679.0]
    assert numbers_outside_dates("12 kuukauden aikana ja 8 viikkoa eteenpäin") == []
    assert numbers_outside_dates("26 invoices") == [26.0]


def test_a_projection_date_with_its_balance_passes_without_the_word_projected() -> None:
    figures = {
        "balance_history": [
            {"date": "2026-10-24", "balance": 46352},
            {"date": "2026-10-31", "balance": 45000},
        ],
        "projection_from_open_invoices": [
            {"week": 3, "week_end": "2026-11-21", "projected_balance": -80610},
            {"week": 4, "week_end": "2026-11-28", "projected_balance": -10271},
        ],
    }
    ok = "Cash goes negative in week 3, with a balance of -80,610 EUR on 2026-11-21."
    assert date_balance_problems(ok, figures) == []
    assert check_answer(ok, figures) == []
    # The wrong balance for that week, or a history date with a projection amount, still fails.
    assert date_balance_problems("The balance on 2026-11-21 is -10,271 EUR.", figures)
    assert date_balance_problems("The balance on 2026-10-31 was -80,610 EUR.", figures)
    assert date_balance_problems("The balance on 2026-12-05 is 29,568 EUR.", figures)


def test_an_unnamed_lowest_may_be_either_tables_low() -> None:
    figures = {
        "balance_history": [{"date": "2026-10-31", "balance": 45000}],
        "projection_from_open_invoices": [
            {"week": 3, "week_end": "2026-11-21", "projected_balance": -80610},
        ],
    }
    assert check_answer(
        "The lowest point is in week 3, with a balance of -80,610 EUR on 2026-11-21.", figures
    ) == []
    # Naming the table still demands that table's low.
    assert lowest_balance_problems("The lowest history balance was -80,610 EUR.", figures)
    assert lowest_balance_problems("The lowest projected balance is 45,000 EUR.", figures)
    # A low from neither table is still wrong.
    assert lowest_balance_problems("The lowest balance was 50,000 EUR.", figures)
    # The right low with another table's date fails on the date.
    assert check_answer("The lowest balance was -80,610 EUR on 2026-10-31.", figures)
