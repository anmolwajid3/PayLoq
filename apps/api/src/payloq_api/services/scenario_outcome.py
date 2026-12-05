"""What a scenario's parameters produce: a dry run of the generator, nothing written.

The Scenarios page shows this next to the description, so a reader can see how
the scenario behaves (cash path, ending cash against the target, when cash goes
below zero) before generating a data pack. Figures come from the same code path
as ``run_generation``; the language model is not involved.
"""

from __future__ import annotations

from typing import Any

from payloq_validate.plain_text import plain_title
from payloq_generator.answer_key import build_answer_key
from payloq_generator.consistency import require_consistent
from payloq_generator.engine import _infer_profile, break_receivables_mismatch, generate_pack
from payloq_generator.params_clamp import clamp_parameters
from payloq_schemas.behaviour_expectations import expectation_lines
from payloq_schemas.cash_runway import months_of_cash_left
from payloq_schemas.constants import BROKEN_ON_PURPOSE_IDS
from payloq_schemas.field_map import build_field_summary_rows
from payloq_schemas.models import GeneratorInput
from payloq_validate.checks import validate_pack



def _expectation_rows(profile: str, issues: list[Any], broken: bool) -> list[dict[str, Any]]:
    """Each behaviour sentence, and whether the generated data meets it."""
    rows: list[dict[str, Any]] = []
    for en, fi in zip(expectation_lines(profile, "en"), expectation_lines(profile, "fi")):
        if broken:
            met = any((i.rule_id or i.code) == "VR-05" for i in issues)
        else:
            key = en.rstrip(".")
            met = not any(key in i.message for i in issues if i.rule_id == "VR-20")
        rows.append({"en": en.rstrip(".") + ".", "fi": fi.rstrip(".") + ".", "met": met})
    return rows


def scenario_outcome(input_json: dict[str, Any], *, seed: int = 42) -> dict[str, Any]:
    """Generate the pack in memory and summarise how it behaves."""
    inp = GeneratorInput.model_validate(input_json)
    working = inp.model_copy(deep=True)
    working.parameters_from_language_model, _clips = clamp_parameters(
        working.parameters_from_language_model
    )
    require_consistent(working.parameters_from_language_model)
    sid = (working.options.scenario_id or working.meta.scenario or "").lower()
    broken = sid in BROKEN_ON_PURPOSE_IDS or working.meta.broken_on_purpose
    profile = _infer_profile(working)

    pack = generate_pack(working, seed=seed)
    if broken:
        pack = break_receivables_mismatch(pack)
    result = validate_pack(
        pack,
        answer_key=None if broken else build_answer_key(pack),
        check_fidelity=not broken,
    )

    params = working.parameters_from_language_model
    months = pack.monthly_reports.months
    cash = pack.cash_and_invoices
    month_cash = [m.balance_sheet.assets.cash for m in months]
    lowest_month = min(months, key=lambda m: m.balance_sheet.assets.cash)
    projection = cash.projection_from_open_invoices
    negative_weeks = [w for w in projection if w.projected_balance < 0]
    lowest_week = min(projection, key=lambda w: w.projected_balance) if projection else None
    sales = [i for i in cash.open_invoices if i.type == "sales"]
    purchases = [i for i in cash.open_invoices if i.type != "sales"]
    overdue = [i for i in sales if i.status == "overdue"]
    ending = month_cash[-1]
    target = params.target_cash_at_end_eur
    params_dict = params.model_dump()
    options = working.options.model_dump()

    return {
        "seed": seed,
        "profile": profile,
        "as_of": cash.meta.as_of,
        "checks_ok": bool(result.ok)
        if not broken
        else any((i.rule_id or i.code) == "VR-05" for i in result.issues),
        "deliberately_broken": broken,
        "problems": [i.message for i in result.issues if i.severity == "error"],
        # The same problems in plain language, for people (the messages are technical).
        "problem_titles": [
            dict(zip(("en", "fi"), plain_title(i.code), strict=True))
            for i in result.issues
            if i.severity == "error"
        ],
        "expectations": _expectation_rows(profile, result.issues, broken),
        "months": [
            {
                "month": m.month,
                "revenue": m.income_statement.revenue,
                "net_result": m.income_statement.net_result,
                "cash": m.balance_sheet.assets.cash,
            }
            for m in months
        ],
        "balance_history": [
            {"week": p.week, "date": p.date, "balance": p.balance} for p in cash.balance_history
        ],
        "projection": [
            {"week": w.week, "week_end": w.week_end, "projected_balance": w.projected_balance}
            for w in projection
        ],
        "starting_cash_eur": params.starting_cash_eur,
        "ending_cash_eur": ending,
        "target_cash_at_end_eur": target,
        "ending_vs_target_eur": round(ending - target, 2),
        "net_result_total_eur": round(sum(m.income_statement.net_result for m in months), 2),
        "lowest_month": {
            "month": lowest_month.month,
            "cash": lowest_month.balance_sheet.assets.cash,
        },
        "lowest_projection": (
            {
                "week": lowest_week.week,
                "week_end": lowest_week.week_end,
                "balance": lowest_week.projected_balance,
            }
            if lowest_week
            else None
        ),
        "first_negative_projection": (
            {
                "week": negative_weeks[0].week,
                "week_end": negative_weeks[0].week_end,
                "balance": negative_weeks[0].projected_balance,
            }
            if negative_weeks
            else None
        ),
        "months_of_cash_left": months_of_cash_left(
            month_cash, one_off_outflows=[m.one_off_outflow_eur or 0.0 for m in months]
        ),
        "dso_start_days": params.days_sales_outstanding,
        "dso_end_days": params.days_sales_outstanding_end,
        "invoices": {
            "sales_count": len(sales),
            "purchase_count": len(purchases),
            "overdue_count": len(overdue),
            "overdue_eur": round(sum(i.amount_incl_vat for i in overdue), 2),
            "sales_eur": round(sum(i.amount_incl_vat for i in sales), 2),
            "purchases_eur": round(sum(i.amount_incl_vat for i in purchases), 2),
        },
        "field_summary": build_field_summary_rows(params=params_dict, options=options),
    }
