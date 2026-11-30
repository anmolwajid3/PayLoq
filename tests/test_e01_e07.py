"""Unit coverage for ERROR_LOG E-01 … E-07. Figures come from presets, not a past run."""

from __future__ import annotations

from pathlib import Path

import pytest
from payloq_generator.engine import generate_pack, load_input
from payloq_generator.pipeline import run_generation
from payloq_llm.assume import apply_assumed_defaults
from payloq_schemas.constants import LOSS_SHAPE_COST_SUM_TARGET
from payloq_schemas.industry_defaults import draw_assumed_defaults
from payloq_schemas.run_summary import LEAVES_OUT_HEADING, build_run_summary
from payloq_validate.checks import validate_pack
from payloq_validate.error_items import (
    plain_language_problems,
    special_investment_problems,
    weekly_history_problems,
)

ROOT = Path(__file__).resolve().parents[1]
SCENARIOS = ROOT / "scenarios"


def _preset(name: str, seed: int = 1):
    return generate_pack(load_input(SCENARIOS / name / "input.json"), seed=seed)


def test_e01_weekly_history_follows_month_end_cash() -> None:
    for name in ("good", "weak", "cash_critical", "cash_turning_critical_later"):
        problems = weekly_history_problems(_preset(name, seed=3))
        assert not problems, (name, problems)


def test_e02_preset_investment_is_one_outflow() -> None:
    pack = _preset("cash_critical", seed=2)
    assert pack.input.parameters_from_language_model.special_investment_eur > 0
    assert not special_investment_problems(pack)


def test_e02_month_outside_the_reports_fails_with_a_clear_message(tmp_path: Path) -> None:
    inp = load_input(SCENARIOS / "weak" / "input.json")
    params = inp.parameters_from_language_model.model_copy(
        update={"special_investment_month": inp.options.months + 1}
    )
    inp = inp.model_copy(update={"parameters_from_language_model": params})
    outcome = run_generation(inp, tmp_path / "late", seed=1, write_xlsx=False)
    assert outcome.ok is False
    message = outcome.error_message or ""
    assert "exactly one outflow" in message
    assert "Special investment" in message
    assert str(inp.options.months + 1) in message


def test_e02_dropped_outflow_is_reported() -> None:
    pack = _preset("weak", seed=1)
    month_i = pack.input.parameters_from_language_model.special_investment_month
    months = list(pack.monthly_reports.months)
    target = months[month_i - 1].model_copy(update={"one_off_outflow_eur": 0.0})
    months[month_i - 1] = target
    broken = pack.model_copy(
        update={"monthly_reports": pack.monthly_reports.model_copy(update={"months": months})}
    )
    problems = special_investment_problems(broken)
    assert problems
    assert "exactly one outflow" in problems[0]


def test_e03_target_cash_is_reference_only() -> None:
    summary = build_run_summary(_preset("good"))
    labels = [item["label"] for item in summary["reference_only"]]
    assert any("reference only" in label.lower() for label in labels)
    assert "target_cash_at_end_eur" not in summary


def test_e04_shape_does_not_push_assumed_costs_to_a_loss() -> None:
    drawn = draw_assumed_defaults(industry="other", company_size="small", seed=7)
    filled, _changes = apply_assumed_defaults(
        {
            "monthly_revenue_start_eur": drawn["monthly_revenue_start_eur"],
            "scenario_shape": "cash_critical",
            "cost_shares_of_revenue": None,
        },
        industry="other",
        company_size="small",
        seed=7,
        scenario_shape="cash_critical",
    )
    shares = filled["cost_shares_of_revenue"]
    assert filled["field_sources"]["cost_shares_of_revenue"] == "assumed"
    assert filled["field_sources"]["monthly_revenue_growth"] == "assumed"
    assert filled["field_sources"]["days_sales_outstanding"] == "assumed"
    assert filled["field_sources"]["days_payables_outstanding"] == "assumed"
    total = sum(float(shares[k]) for k in ("materials", "services", "personnel", "other"))
    assert total < LOSS_SHAPE_COST_SUM_TARGET - 0.01
    summary = build_run_summary(
        _preset("cash_critical")
    )
    listed = {row["field"] for row in summary["assumed_values"]}
    for field, source in summary["cost_payment_growth_sources"].items():
        assert source in {"stated", "assumed"}
        if source == "assumed":
            assert field in listed


def test_e05_every_summary_names_what_the_forecast_leaves_out() -> None:
    summary = build_run_summary(_preset("invoices_out_of_balance", seed=99))
    assert summary["leaves_out_heading"] == LEAVES_OUT_HEADING
    assert summary["what_this_forecast_leaves_out"]


def test_e06_overdue_sales_are_a_separate_week_1_inflow() -> None:
    pack = _preset("cash_critical", seed=42)
    summary = build_run_summary(pack)
    overdue = summary["overdue_sales"]
    assert overdue["shown_separately"] is True
    assert overdue["source"] == "assumed"
    week1 = pack.cash_and_invoices.projection_from_open_invoices[0]
    assert week1.overdue_sales_inflow == pytest.approx(overdue["amount_eur"])
    assert week1.sales_inflow + 0.02 >= overdue["amount_eur"]
    assert overdue["amount_eur"] > 0


def test_e07_scale_warning_is_a_sentence() -> None:
    pack = _preset("cash_critical", seed=1)
    result = validate_pack(pack)
    scale = [issue for issue in result.issues if issue.code == "projection_history_scale"]
    assert scale, "expected a scale warning once history follows month-end cash"
    for issue in scale:
        assert issue.severity == "warning"
        assert not plain_language_problems(issue.message, code=issue.code)
        assert "VR-" not in issue.message
