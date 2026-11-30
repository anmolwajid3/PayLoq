"""Run-summary fields shared by the generator, Excel export, and the API.

Result figures do not treat target cash as a forecast outcome. It is listed
under ``reference_only``. Every cost, payment term, and growth value is
labelled ``stated`` or ``assumed``, and every assumed value is listed.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from payloq_schemas.models import ScenarioPack

LEAVES_OUT_HEADING = "What this forecast leaves out"

LEAVES_OUT_LINES: tuple[str, ...] = (
    "Payroll, tax, and other recurring payments that are not already open invoices.",
    "Costs and receipts that are not in the monthly reports or the open invoices.",
    "Target cash is a reference figure, not a forecast result.",
)

REFERENCE_ONLY_LABEL = "Target cash (reference only)"
OVERDUE_SALES_LABEL = "Overdue sales (assumed week-1 inflow)"

_COST_KEYS: tuple[str, ...] = ("materials", "services", "personnel", "other")
_SCALAR_KEYS: tuple[str, ...] = (
    "monthly_revenue_growth",
    "days_sales_outstanding",
    "days_payables_outstanding",
    "partly_fixed_costs",
)


def _sources(pack: ScenarioPack) -> dict[str, str]:
    raw = getattr(pack.input.parameters_from_language_model, "field_sources", None) or {}
    return {str(k): str(v) for k, v in raw.items()}


def _label_source(sources: dict[str, str], *keys: str, present: bool) -> str:
    for key in keys:
        src = sources.get(key)
        if src in {"stated", "assumed"}:
            return src
    return "stated" if present else "assumed"


def cost_payment_growth_sources(pack: ScenarioPack) -> dict[str, str]:
    """Source label for every cost, payment-term, and growth value."""
    params = pack.input.parameters_from_language_model
    sources = _sources(pack)
    shares = params.cost_shares_of_revenue
    parent = sources.get("cost_shares_of_revenue")
    out: dict[str, str] = {}
    for key in _COST_KEYS:
        value = getattr(shares, key, None)
        src = sources.get(f"cost_shares_of_revenue.{key}") or parent
        if src not in {"stated", "assumed"}:
            src = "stated" if value is not None else "assumed"
        out[f"cost_shares_of_revenue.{key}"] = src
    for key in _SCALAR_KEYS:
        value = getattr(params, key, None)
        out[key] = _label_source(sources, key, present=value is not None)
    return out


def _assumed_rows(pack: ScenarioPack, provenance: dict[str, str]) -> list[dict[str, Any]]:
    params = pack.input.parameters_from_language_model
    sources = _sources(pack)
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()

    def add(field: str, value: Any) -> None:
        if field in seen:
            return
        seen.add(field)
        rows.append({"field": field, "value": value, "source": "assumed"})

    dump = params.model_dump()
    for key, src in sorted(sources.items()):
        if src != "assumed" or key == "field_sources":
            continue
        if key.startswith("cost_shares_of_revenue."):
            part = key.rsplit(".", 1)[-1]
            shares = dump.get("cost_shares_of_revenue") or {}
            add(key, shares.get(part) if isinstance(shares, dict) else None)
        else:
            add(key, dump.get(key))
    for field, src in provenance.items():
        if src != "assumed":
            continue
        if field.startswith("cost_shares_of_revenue."):
            part = field.rsplit(".", 1)[-1]
            add(field, getattr(params.cost_shares_of_revenue, part, None))
        else:
            add(field, getattr(params, field, None))
    rows.sort(key=lambda row: str(row["field"]))
    return rows


def overdue_sales_amount(pack: ScenarioPack) -> float:
    cash = pack.cash_and_invoices
    as_of = date.fromisoformat(cash.meta.as_of) if cash.meta.as_of else None
    total = 0.0
    for inv in cash.open_invoices:
        if inv.type != "sales":
            continue
        due = date.fromisoformat(inv.due_date)
        if inv.status == "overdue" or (as_of is not None and due <= as_of):
            total += float(inv.amount_incl_vat)
    return round(total, 2)


def build_run_summary(pack: ScenarioPack) -> dict[str, Any]:
    """Canonical run summary used by JSON, Excel, the API, and the PDF."""
    params = pack.input.parameters_from_language_model
    provenance = cost_payment_growth_sources(pack)
    overdue = overdue_sales_amount(pack)
    week1 = None
    projection = pack.cash_and_invoices.projection_from_open_invoices
    if projection:
        week1 = float(projection[0].overdue_sales_inflow)
    return {
        "leaves_out_heading": LEAVES_OUT_HEADING,
        "what_this_forecast_leaves_out": list(LEAVES_OUT_LINES),
        "assumed_values": _assumed_rows(pack, provenance),
        "cost_payment_growth_sources": provenance,
        "reference_only": [
            {
                "field": "target_cash_at_end_eur",
                "value": params.target_cash_at_end_eur,
                "label": REFERENCE_ONLY_LABEL,
            }
        ],
        "overdue_sales": {
            "label": OVERDUE_SALES_LABEL,
            "amount_eur": overdue,
            "week_1_inflow_eur": week1,
            "source": "assumed",
            "shown_separately": True,
        },
    }
