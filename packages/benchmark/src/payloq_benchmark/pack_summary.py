"""Build compact figure packs for reading / MoM / interpretation probes."""

from __future__ import annotations

import itertools
from typing import Any

from payloq_schemas.models import ScenarioPack


def build_pack_summary(pack: ScenarioPack) -> dict[str, Any]:
    """
    Compact, code-owned figures for probes and interpretation.

    Models must read these numbers — they must not invent causes beyond what
    the figures support.
    """
    months = pack.monthly_reports.months
    last = months[-1]
    prev = months[-2] if len(months) >= 2 else None
    is_ = last.income_statement
    cash = pack.cash_and_invoices

    revenue_last = is_.revenue
    revenue_prev = prev.income_statement.revenue if prev else None
    mom_revenue_change = None
    mom_revenue_pct = None
    if revenue_prev is not None:
        mom_revenue_change = round(revenue_last - revenue_prev, 2)
        if abs(revenue_prev) > 1e-9:
            mom_revenue_pct = round(mom_revenue_change / revenue_prev, 6)

    cash_end = last.balance_sheet.assets.cash
    first_neg = None
    for w in cash.projection_from_open_invoices:
        if w.projected_balance < 0:
            first_neg = w.week
            break

    open_sales = sum(i.amount_incl_vat for i in cash.open_invoices if i.type == "sales")
    open_purch = sum(i.amount_incl_vat for i in cash.open_invoices if i.type == "purchase")

    return {
        "scenario_id": pack.input.options.scenario_id or pack.input.meta.scenario,
        "months": len(months),
        "last_month": last.month,
        "prev_month": prev.month if prev else None,
        "revenue_last": revenue_last,
        "revenue_prev": revenue_prev,
        "mom_revenue_change": mom_revenue_change,
        "mom_revenue_pct": mom_revenue_pct,
        "net_result_last": is_.net_result,
        "cash_end": cash_end,
        "receivables": last.balance_sheet.assets.receivables,
        "payables": last.balance_sheet.equity_and_liabilities.payables,
        "open_sales_sum": round(open_sales, 2),
        "open_purchase_sum": round(open_purch, 2),
        "first_negative_projection_week": first_neg,
        "projection_week_1_balance": cash.projection_from_open_invoices[0].projected_balance
        if cash.projection_from_open_invoices
        else None,
        "projection_week_3_balance": next(
            (w.projected_balance for w in cash.projection_from_open_invoices if w.week == 3),
            None,
        ),
        "balance_history_last": cash.balance_history[-1].balance if cash.balance_history else None,
        "monthly_series": monthly_series(pack),
        # Code works out each month's change from the month before. A model only has to
        # spot and explain the changes (work order: code calculates, the model interprets).
        "monthly_changes": monthly_change_rows(monthly_series(pack)),
        "allowed_facts": [
            "All figures above are produced by code from parameters.",
            "Projection excludes payroll/tax/recurring costs; overdue sales assumed paid in week 1.",
            "Do not invent external causes (customers leaving, bank freezes, fraud, etc.).",
        ],
    }


# Monthly lines a model is asked to compare, with plain labels (en, fi).
SERIES_FIELDS: dict[str, tuple[str, str]] = {
    "revenue": ("Revenue", "Liikevaihto"),
    "costs": ("Operating costs", "Liiketoiminnan kulut"),
    "result": ("Net result", "Nettotulos"),
    "cash": ("Cash", "Kassa"),
    "receivables": ("Receivables", "Myyntisaamiset"),
}


def monthly_change_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each month's change from the month before, per line (euros, a fall is negative)."""
    out: list[dict[str, Any]] = []
    for before, after in itertools.pairwise(rows):
        change: dict[str, Any] = {"month": after.get("month")}
        for key in SERIES_FIELDS:
            change[key] = round(float(after.get(key) or 0.0) - float(before.get(key) or 0.0), 2)
        out.append(change)
    return out


def monthly_series(pack: ScenarioPack) -> list[dict[str, Any]]:
    """One row per month with the lines a model is asked to compare."""
    rows: list[dict[str, Any]] = []
    for month in pack.monthly_reports.months:
        inc = month.income_statement
        costs = (
            inc.materials_and_services
            + inc.personnel_costs
            + inc.other_operating_costs
            + inc.depreciation
        )
        rows.append(
            {
                "month": month.month,
                "revenue": round(inc.revenue, 2),
                "costs": round(costs, 2),
                "result": round(inc.net_result, 2),
                "cash": round(month.balance_sheet.assets.cash, 2),
                "receivables": round(month.balance_sheet.assets.receivables, 2),
            }
        )
    return rows


def month_changes(summary: dict[str, Any]) -> dict[str, Any]:
    """Answer key for the change questions, worked out from ``monthly_series``.

    ``last``: each line's change from the month before the last month to the last.
    ``biggest_revenue_change``: the month whose revenue moved most from the month
    before (by euros), and whether it went up or down. Empty when there are fewer
    than two months.
    """
    rows = [row for row in summary.get("monthly_series") or [] if isinstance(row, dict)]
    if len(rows) < 2:
        return {}
    last, prev = rows[-1], rows[-2]
    changes = {
        key: round(float(last.get(key) or 0.0) - float(prev.get(key) or 0.0), 2)
        for key in SERIES_FIELDS
    }
    best: tuple[float, str, str] | None = None
    for before, after in itertools.pairwise(rows):
        delta = float(after.get("revenue") or 0.0) - float(before.get("revenue") or 0.0)
        if best is None or abs(delta) > abs(best[0]):
            best = (delta, str(after.get("month")), "up" if delta >= 0 else "down")
    biggest_line = max(changes, key=lambda key: abs(changes[key])) if changes else None
    return {
        "last": changes,
        "biggest_line": biggest_line,
        "biggest_revenue_change": {
            "month": best[1],
            "direction": best[2],
            "change": round(best[0], 2),
        }
        if best
        else None,
    }


def numeric_figures(summary: dict[str, Any]) -> dict[str, Any]:
    """Numbers from a pack summary. Prose and ids stay out. Scores are not here."""
    skip = {"allowed_facts", "scenario_id", "last_month", "prev_month"}
    figures: dict[str, Any] = {}
    for key, value in summary.items():
        if key in skip or isinstance(value, bool):
            continue
        if isinstance(value, (int, float)) or value is None:
            figures[str(key)] = value
    return figures
