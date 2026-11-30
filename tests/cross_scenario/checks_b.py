"""Hard asserts for E-01 … E-07. E-08 … E-12 are registered in checks_c."""

from __future__ import annotations

from functools import cache

from harness.adapter import FixtureAdapter
from harness.scenarios import build_case
from payloq_generator.engine import generate_pack, load_input
from payloq_llm.adapters import default_options_from_text, input_from_text
from payloq_schemas.run_summary import LEAVES_OUT_HEADING, build_run_summary
from payloq_validate.checks import validate_pack
from payloq_validate.error_items import (
    SCALE_BEHAVIOUR_WARNING_CODES,
    plain_language_problems,
    special_investment_problems,
    weekly_history_problems,
)

from cross_scenario.suite import Case, repo_root


@cache
def _pack(kind: str, scenario: str, seed: int):
    root = repo_root()
    if kind == "preset":
        return generate_pack(load_input(root / "scenarios" / scenario / "input.json"), seed=seed)
    case = build_case(scenario, seed)
    adapter = FixtureAdapter()
    adapter.bind(case.extraction)
    options = default_options_from_text(
        industry=case.industry,
        company_size=case.company_size,
        months=case.months,
        language=case.language,
        scenario_id=case.scenario_id,
        as_of="2026-10-31",
    )
    options["seed"] = seed
    generated = input_from_text(
        text=case.text,
        adapter=adapter,
        language=case.language,
        options=options,
        with_invoice_texts=True,
    )
    return generate_pack(generated, seed=seed)


def _require_pack(case: Case):
    kind, scenario, seed = case
    try:
        return _pack(kind, scenario, seed)
    except Exception as exc:
        raise AssertionError(f"{kind}:{scenario}:{seed} did not generate: {exc}") from exc


def check_e01(case: Case, check_id: str) -> None:
    _ = check_id
    problems = weekly_history_problems(_require_pack(case))
    assert not problems, "; ".join(problems)


def check_e02(case: Case, check_id: str) -> None:
    _ = check_id
    problems = special_investment_problems(_require_pack(case))
    assert not problems, "; ".join(problems)


def check_e03(case: Case, check_id: str) -> None:
    _ = check_id
    summary = build_run_summary(_require_pack(case))
    labelled = [
        item
        for item in summary["reference_only"]
        if item["field"] == "target_cash_at_end_eur" and "reference only" in str(item["label"]).lower()
    ]
    assert labelled, "target cash must be labelled reference-only on the run summary"
    assert "target_cash_at_end_eur" not in summary or summary.get("target_cash_at_end_eur") is None


def check_e04(case: Case, check_id: str) -> None:
    _ = check_id
    summary = build_run_summary(_require_pack(case))
    sources = summary["cost_payment_growth_sources"]
    assert sources, "cost, payment, and growth sources are missing"
    bad = {key: value for key, value in sources.items() if value not in {"stated", "assumed"}}
    assert not bad, bad
    listed = {row["field"] for row in summary["assumed_values"]}
    missing = [key for key, value in sources.items() if value == "assumed" and key not in listed]
    assert not missing, f"assumed values not listed: {missing}"
    assert all(row["source"] == "assumed" for row in summary["assumed_values"])


def check_e05(case: Case, check_id: str) -> None:
    _ = check_id
    summary = build_run_summary(_require_pack(case))
    assert summary["leaves_out_heading"] == LEAVES_OUT_HEADING
    assert summary["what_this_forecast_leaves_out"]


def check_e06(case: Case, check_id: str) -> None:
    _ = check_id
    pack = _require_pack(case)
    summary = build_run_summary(pack)
    overdue = summary["overdue_sales"]
    assert overdue["shown_separately"] is True
    assert overdue["source"] == "assumed"
    assert "week-1" in str(overdue["label"]).lower() or "week 1" in str(overdue["label"]).lower()
    assert overdue["week_1_inflow_eur"] == overdue["amount_eur"]
    projection = pack.cash_and_invoices.projection_from_open_invoices
    assert projection
    assert projection[0].sales_inflow + 0.02 >= overdue["amount_eur"]
    assert abs(projection[0].overdue_sales_inflow - overdue["amount_eur"]) <= 0.02


def check_e07(case: Case, check_id: str) -> None:
    _ = check_id
    result = validate_pack(_require_pack(case))
    problems: list[str] = []
    for issue in result.issues:
        if issue.severity != "warning":
            continue
        if issue.code not in SCALE_BEHAVIOUR_WARNING_CODES and not issue.code.startswith("behaviour"):
            continue
        problems.extend(plain_language_problems(issue.message, code=issue.code))
    assert not problems, "; ".join(problems)


CHECKS_E01_E07 = {
    "E-01": check_e01,
    "E-02": check_e02,
    "E-03": check_e03,
    "E-04": check_e04,
    "E-05": check_e05,
    "E-06": check_e06,
    "E-07": check_e07,
}

from cross_scenario import suite as _suite

_suite.CHECKS.update(CHECKS_E01_E07)
