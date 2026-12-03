"""Unit coverage for ERROR_LOG E-01 … E-07. Figures come from presets, not a past run."""

from __future__ import annotations

from pathlib import Path

import pytest
from payloq_generator.engine import generate_pack, load_input
from payloq_generator.pipeline import run_generation
from payloq_llm.assume import apply_assumed_defaults
from payloq_schemas.constants import COST_SHARE_SUM_MIN, LOSS_SHAPE_COST_SUM_TARGET
from payloq_schemas.industry_defaults import draw_assumed_defaults, healthy_variable_cost_sum
from payloq_schemas.models import (
    GeneratorInput,
    Options,
    ParametersFromLanguageModel,
    ScenarioDescription,
    ScenarioMeta,
)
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
    assert filled["partly_fixed_costs"] is False
    assert filled["field_sources"]["partly_fixed_costs"] == "assumed"


def test_e04_cash_critical_does_not_assume_partly_fixed_costs() -> None:
    """Shape must not turn personnel and other costs partly fixed."""
    critical, _ = apply_assumed_defaults(
        {"scenario_shape": "cash_critical", "cost_shares_of_revenue": None},
        industry="other",
        company_size="small",
        seed=11,
        scenario_shape="cash_critical",
    )
    assert critical["partly_fixed_costs"] is False
    assert critical["field_sources"]["partly_fixed_costs"] == "assumed"

    stated, _ = apply_assumed_defaults(
        {
            "scenario_shape": "cash_critical",
            "partly_fixed_costs": True,
            "cost_shares_of_revenue": None,
        },
        industry="other",
        company_size="small",
        seed=11,
        scenario_shape="cash_critical",
    )
    assert stated["partly_fixed_costs"] is True
    assert stated["field_sources"]["partly_fixed_costs"] == "stated"

    weak, _ = apply_assumed_defaults(
        {"scenario_shape": "weak", "cost_shares_of_revenue": None},
        industry="other",
        company_size="small",
        seed=11,
        scenario_shape="weak",
    )
    assert weak["partly_fixed_costs"] is True
    assert weak["field_sources"]["partly_fixed_costs"] == "assumed"


def test_e04_assumed_cash_critical_stays_profitable_inside_the_cost_band() -> None:
    """When the 0.9 cost-share floor still leaves a margin, the year is a profit."""
    checked = 0
    for seed in range(1, 41):
        filled, _ = apply_assumed_defaults(
            {"scenario_shape": "cash_critical", "cost_shares_of_revenue": None},
            industry="metal workshop",
            company_size="small",
            seed=seed,
            scenario_shape="cash_critical",
            description="A small machine shop. Cash is critical within three weeks.",
        )
        revenue = float(filled["monthly_revenue_start_eur"])
        if healthy_variable_cost_sum(revenue) <= COST_SHARE_SUM_MIN + 1e-9:
            continue
        checked += 1
        assert filled["partly_fixed_costs"] is False
        params = ParametersFromLanguageModel.model_validate(filled)
        pack = generate_pack(
            GeneratorInput(
                meta=ScenarioMeta(scenario="cash_critical", fictional=True, currency="EUR"),
                options=Options(
                    industry="metal workshop",
                    company_size="small",
                    scenario_id="cash_critical",
                    months=12,
                    language="en",
                    as_of="2026-10-31",
                ),
                scenario_description=ScenarioDescription(
                    en="Cash is critical within three weeks.",
                    fi="",
                ),
                parameters_from_language_model=params,
            ),
            seed=seed,
        )
        nets = [month.income_statement.net_result for month in pack.monthly_reports.months]
        assert sum(nets) > 0, seed
    assert checked > 0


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
    # A forecast week ten times larger than any history step triggers the warning.
    hist = pack.cash_and_invoices.balance_history
    cash = [m.balance_sheet.assets.cash for m in pack.monthly_reports.months]
    step = max(
        [abs(hist[i].balance - hist[i - 1].balance) for i in range(1, len(hist))]
        + [abs(cash[i] - cash[i - 1]) for i in range(1, len(cash))]
    )
    proj = pack.cash_and_invoices.projection_from_open_invoices
    proj[1].purchase_outflow = round(proj[1].purchase_outflow + 10 * step, 2)
    for week in proj[1:]:
        week.projected_balance = round(week.projected_balance - 10 * step, 2)
    result = validate_pack(pack)
    scale = [issue for issue in result.issues if issue.code == "projection_history_scale"]
    assert scale, "expected a scale warning for a forecast week far larger than the history"
    for issue in scale:
        assert issue.severity == "warning"
        assert not plain_language_problems(issue.message, code=issue.code)
        assert "VR-" not in issue.message
