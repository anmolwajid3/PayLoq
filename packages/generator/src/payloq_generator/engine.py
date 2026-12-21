"""Params → monthly reports, cash history, open invoices, projection."""

from __future__ import annotations

import json
import itertools
import math
import random
import re
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from payloq_schemas.constants import (
    CORPORATE_TAX_RATE,
    FIXED_DEPRECIATION_MONTHLY_EUR,
    INTEREST_ANNUAL_RATE,
    LOAN_ANCHOR_EUR,
    VAT_RATE_FI,
)
from payloq_schemas.models import (
    AppliedCashEvent,
    Assets,
    BalanceHistoryPoint,
    BalanceSheet,
    CashAndInvoices,
    EquityAndLiabilities,
    GeneratorInput,
    IncomeStatement,
    InvoiceDescriptiveTexts,
    MonthlyReport,
    MonthlyReports,
    OneOffCashEvent,
    OpenInvoice,
    ProjectionWeek,
    ScenarioMeta,
    ScenarioPack,
)

from payloq_generator.text_fi import (
    PURCHASE_COUNTERPARTIES_FI,
    PURCHASE_DESCRIPTIONS_FI,
    SALES_COUNTERPARTIES_FI,
    SALES_DESCRIPTIONS_FI,
    pick,
)
from payloq_generator.text_sanitize import sanitize_invoice_texts_for_pack


def _r(value: float) -> float:
    """Round money to cents (SRS DR-02)."""
    return float(round(value, 2))


def _vat_split(gross: float) -> tuple[float, float, float]:
    """Return (net, vat, gross) for a VAT-inclusive amount."""
    gross = _r(gross)
    net = _r(gross / (1.0 + VAT_RATE_FI))
    vat = _r(gross - net)
    return net, vat, gross


def _parse_month(yyyy_mm: str) -> date:
    y, m = map(int, yyyy_mm.split("-"))
    return date(y, m, 1)


def _add_months(d: date, n: int) -> date:
    y = d.year + (d.month - 1 + n) // 12
    m = (d.month - 1 + n) % 12 + 1
    return date(y, m, 1)


def _month_end(d: date) -> date:
    nxt = _add_months(d.replace(day=1), 1)
    return nxt - timedelta(days=1)


def _fmt_month(d: date) -> str:
    return f"{d.year:04d}-{d.month:02d}"


_PRESET_IDS = frozenset(
    {
        "good",
        "weak",
        "cash_critical",
        "cash_turning_critical_later",
        "invoices_out_of_balance",
        "test_only_broken",
    }
)


def _infer_profile(inp: GeneratorInput) -> str:
    """Behaviour profile used by the cash/invoice generators (not the pack filename)."""
    sid = (inp.options.scenario_id or inp.meta.scenario or "").strip().lower()
    if sid in _PRESET_IDS:
        return "invoices_out_of_balance" if sid == "test_only_broken" else sid
    # Prefer model scenario_shape (pilot fix §D).
    shape = (
        (getattr(inp.parameters_from_language_model, "scenario_shape", None) or "").strip().lower()
    )
    if shape:
        try:
            from payloq_schemas.scenario_shape_ranges import profile_for_shape

            mapped = profile_for_shape(shape)
            if mapped in _PRESET_IDS or mapped in {"good", "weak", "cash_critical", "custom"}:
                if mapped == "custom":
                    pass
                else:
                    return mapped
        except ImportError:  # pragma: no cover
            pass
    if shape == "unspecified":
        # No stated or assumed shape: custom pack, so no healthy/weak/critical rules
        # apply. Defaulting to "good" made the validator demand profit the cost
        # base never guaranteed.
        return "custom"
    g = inp.parameters_from_language_model.monthly_revenue_growth
    cash = inp.parameters_from_language_model.target_cash_at_end_eur
    if g < -0.005:
        return "weak"
    if cash <= 60_000:
        return "cash_critical"
    return "good"


def _slugify(text: str, *, fallback: str = "custom") -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", (text or "").lower()).strip("_")
    return slug[:48] or fallback


def _pack_label(inp: GeneratorInput, profile: str) -> str:
    """
    Filename / meta scenario label.

    Ready-made presets keep their ids. Custom --from-text packs use industry
    (or a short custom_* slug) so a boutique hotel is not mislabelled
    scenario_cash_critical.xlsx when behaviour is only cash-critical-like.
    """
    explicit = (inp.options.scenario_id or inp.meta.scenario or "").strip()
    if explicit:
        return _slugify(explicit, fallback=explicit.lower().replace(" ", "_"))
    industry = (inp.options.industry or "").strip()
    if industry:
        return _slugify(industry, fallback="custom")
    # Last resort: behaviour profile (documented in run_log as assigned_slug_source)
    return profile


PROJECTION_ASSUMPTIONS: dict[str, str] = {
    "sales_paid_on_due_date": "Sales invoices are assumed paid on their due date.",
    "overdue_sales_paid_week_1": "Overdue sales invoices are assumed paid in projection week 1.",
    "payroll_and_tax_excluded": (
        "Payroll, tax and other recurring payments are excluded from the open-invoice projection."
    ),
}


def _collect_one_off_events(params) -> list[OneOffCashEvent]:
    """Merge special_investment_* into the structured one_off_events list."""
    events = list(params.one_off_events or [])
    invest = float(params.special_investment_eur or 0.0)
    if invest > 0:
        month_i = int(getattr(params, "special_investment_month", None) or 2)
        already = any(
            e.direction == "outflow"
            and abs(e.amount_eur - invest) < 0.02
            and e.month_index == month_i
            for e in events
        )
        if not already:
            events.append(
                OneOffCashEvent(
                    type="capex",
                    amount_eur=invest,
                    month_index=month_i,
                    direction="outflow",
                    label="special_investment",
                )
            )
    return events


def _dso_for_month(params, i: int, n: int) -> float:
    """DSO for month ``i`` (0-based). Moves evenly to ``days_sales_outstanding_end`` if set."""
    start = float(params.days_sales_outstanding)
    end = getattr(params, "days_sales_outstanding_end", None)
    if end is None or n <= 1:
        return start
    return start + (float(end) - start) * i / (n - 1)


def _final_dso(params) -> float:
    end = getattr(params, "days_sales_outstanding_end", None)
    return float(end) if end is not None else float(params.days_sales_outstanding)


def _events_for_month(
    events: list[OneOffCashEvent], month_index_1based: int
) -> list[OneOffCashEvent]:
    return [e for e in events if e.month_index == month_index_1based]


def _ending_month(inp: GeneratorInput) -> date:
    """Last reporting month (YYYY-MM-01). Default Oct 2026 to align with examples."""
    if inp.options.as_of:
        as_of = date.fromisoformat(inp.options.as_of)
        return as_of.replace(day=1)
    return date(2026, 10, 1)


def _as_of_date(inp: GeneratorInput, last_month: date) -> date:
    if inp.options.as_of:
        return date.fromisoformat(inp.options.as_of)
    return _month_end(last_month)


def generate_pack(
    inp: GeneratorInput, *, seed: int = 42, noise_seed: int | None = None
) -> ScenarioPack:
    """Generate a consistent scenario pack from structured parameters.

    ``seed`` is the run identity stamped on the pack. ``noise_seed`` redraws
    only generation noise (revenue wiggle, invoice split, history wave).
    It defaults to ``seed``.
    """
    noise = seed if noise_seed is None else noise_seed
    profile = _infer_profile(inp)
    params = inp.parameters_from_language_model
    n = inp.options.months
    last_month = _ending_month(inp)
    first_month = _add_months(last_month, -(n - 1))
    as_of = _as_of_date(inp, last_month)
    scenario_id = _pack_label(inp, profile)
    one_offs = _collect_one_off_events(params)

    # Cost behaviour follows the parameter. A scenario shape must not turn costs
    # partly fixed on its own (E-04).
    partly_fixed = bool(params.partly_fixed_costs)

    months, gen_meta = _generate_months(
        first_month=first_month,
        n=n,
        params=params,
        profile=profile,
        partly_fixed=partly_fixed,
        seed=noise,
        one_off_events=one_offs,
    )

    last_bs = months[-1].balance_sheet
    last_cash = last_bs.assets.cash
    receivables = last_bs.assets.receivables
    payables = last_bs.equity_and_liabilities.payables
    last_rev = abs(months[-1].income_statement.revenue)

    # cash_critical must stay profitable (VR-22) while still going cash-negative from
    # payment timing (VR-20). After a profitable path, ending cash can sit above a
    # modest payable cliff once week-1 sales land — bump open purchases so the
    # clustered week-3 cliff still breaches cash.
    if profile == "cash_critical":
        early_inflow_est = max(abs(receivables) * 0.30, last_rev * 0.15)
        need_payables = _r(last_cash + early_inflow_est + 12_000.0)
        if payables < need_payables:
            # The extra supplier invoices are goods bought on credit: stock goes up by
            # the same amount. Cash, equity and loans stay as the months left them, so
            # the balance sheet still balances without a jump in any other line.
            extra = _r(need_payables - payables)
            payables = need_payables
            last_m = months[-1]
            bs = last_m.balance_sheet
            inventory_b = _r(bs.assets.inventory + extra)
            total_assets = _r(bs.assets.total_assets + extra)
            total_el = _r(bs.equity_and_liabilities.total_equity_and_liabilities + extra)
            months[-1] = last_m.model_copy(
                update={
                    "balance_sheet": bs.model_copy(
                        update={
                            "assets": bs.assets.model_copy(
                                update={
                                    "inventory": inventory_b,
                                    "total_assets": total_assets,
                                }
                            ),
                            "equity_and_liabilities": bs.equity_and_liabilities.model_copy(
                                update={
                                    "payables": payables,
                                    "total_equity_and_liabilities": total_el,
                                }
                            ),
                        }
                    )
                }
            )
            gen_meta["cash_critical_payables_bump_eur"] = payables
            last_bs = months[-1].balance_sheet

    # E-01: weekly history comes only from month-end cash. No settlement wave.
    month_cash_points = [
        (_month_end(_add_months(first_month, i)), m.balance_sheet.assets.cash)
        for i, m in enumerate(months)
    ]
    output = inp.options.output
    history = _history_from_month_cash(
        as_of=as_of, weeks=output.history_weeks, month_points=month_cash_points
    )
    # Enforce exact link to last month cash (VR-07)
    history[-1] = BalanceHistoryPoint(
        week=len(history),
        date=as_of.isoformat(),
        balance=last_cash,
    )

    invoice_texts = inp.invoice_texts
    if invoice_texts is None:
        # Built-in FI invoice texts when no LLM / --from-text path supplied texts.
        invoice_texts = InvoiceDescriptiveTexts(
            sales_counterparties=list(SALES_COUNTERPARTIES_FI),
            purchase_counterparties=list(PURCHASE_COUNTERPARTIES_FI),
            sales_descriptions=list(SALES_DESCRIPTIONS_FI),
            purchase_descriptions=list(PURCHASE_DESCRIPTIONS_FI),
            language=inp.options.language,
            notes="built-in invoice texts",
            source="built_in",
        )
    # VR-13 / FR-A-32: never emit digits in free-text invoice fields (ids stay numeric).
    invoice_texts = sanitize_invoice_texts_for_pack(invoice_texts)

    invoices = _generate_invoices(
        as_of=as_of,
        receivables=receivables,
        payables=payables,
        dso=_final_dso(params),
        dpo=params.days_payables_outstanding,
        profile=profile,
        language=inp.options.language,
        seed=noise,
        texts=invoice_texts,
        invoice_count=output.invoice_count,
        horizon=output.projection_weeks,
        history_step=max(
            (
                abs(b.balance_sheet.assets.cash - a.balance_sheet.assets.cash)
                for a, b in itertools.pairwise(months)
            ),
            default=0.0,
        ),
    )

    projection = _project_from_invoices(
        as_of=as_of,
        opening_cash=last_cash,
        invoices=invoices,
        weeks=output.projection_weeks,
    )

    currency = inp.options.currency
    # Sorted keys so assumption text order never depends on dict insertion quirks.
    proj_note = f"Balance history is weekly for the past {output.history_weeks} weeks. " + " ".join(
        PROJECTION_ASSUMPTIONS[k] for k in sorted(PROJECTION_ASSUMPTIONS)
    )
    monthly = MonthlyReports(
        meta=ScenarioMeta(
            fictional=True,
            dataset="monthly_reports",
            currency=currency,
            scenario=scenario_id,
            seed=seed,
            note=(
                "Income statement items are VAT 0 %. "
                f"Receivables and payables include VAT ({VAT_RATE_FI * 100:.1f} %). "
                f"seed={seed}."
            ),
        ),
        months=months,
    )
    applied = [
        AppliedCashEvent(
            month_index=int(ev["month_index"]),
            month=str(ev["month"]),
            amount_eur=float(ev["amount_eur"]),
            direction=ev["direction"],
            label=ev.get("label"),
        )
        for ev in (gen_meta.get("one_off_events_applied") or [])
    ]
    cash = CashAndInvoices(
        meta=ScenarioMeta(
            fictional=True,
            dataset="cash_and_invoices",
            currency=currency,
            scenario=scenario_id,
            as_of=as_of.isoformat(),
            seed=seed,
            note=proj_note + f" seed={seed}.",
        ),
        balance_history=history,
        open_invoices=invoices,
        projection_from_open_invoices=projection,
        applied_cash_events=applied,
        opening_fixed_assets_eur=gen_meta.get("opening_fixed_assets_eur"),
    )
    gen_meta["projection_assumptions"] = {
        k: PROJECTION_ASSUMPTIONS[k] for k in sorted(PROJECTION_ASSUMPTIONS)
    }
    gen_meta["seed"] = seed

    # Stamp pack label on input meta for round-trips (behaviour profile kept in note).
    stamped = inp.model_copy(deep=True)
    stamped.meta.scenario = scenario_id
    stamped.meta.fictional = True
    note_bits = [stamped.meta.note or "", f"behavior_profile={profile}"]
    if gen_meta.get("ending_cash_note"):
        note_bits.append(str(gen_meta["ending_cash_note"]))
    stamped.meta.note = " | ".join(b for b in note_bits if b).strip(" |")
    if stamped.options.scenario_id is None:
        stamped.options.scenario_id = scenario_id
    stamped.invoice_texts = invoice_texts
    # Carry generator meta on a transient attribute for run_log enrichment
    pack = ScenarioPack(input=stamped, monthly_reports=monthly, cash_and_invoices=cash)
    setattr(pack, "_generator_meta", gen_meta)
    return pack


def _generate_months(
    *,
    first_month: date,
    n: int,
    params,
    profile: str,
    partly_fixed: bool,
    seed: int,
    one_off_events: list[OneOffCashEvent] | None = None,
) -> tuple[list[MonthlyReport], dict[str, Any]]:
    shares = params.cost_shares_of_revenue
    start_rev = params.monthly_revenue_start_eur
    growth = params.monthly_revenue_growth
    vat = 1.0 + VAT_RATE_FI
    factors = list(params.monthly_revenue_factors) if params.monthly_revenue_factors else None
    events = list(one_off_events or [])

    # Opening balance sheet. Cash is the stated/assumed starting cash. Working
    # capital is calculated from the start revenue. Opening equity is the single
    # balancing item of the OPENING balance sheet only.
    fixed_assets0 = 300_000.0
    loans0 = LOAN_ANCHOR_EUR
    loan_floor = 100_000.0
    repay_per_month = 5_000.0
    if getattr(params, "starting_cash_eur", None) is not None:
        cash0 = float(params.starting_cash_eur)
    else:
        cash0 = {
            "good": 270_000.0,
            "weak": 265_000.0,
            "cash_critical": 110_000.0,
            "cash_turning_critical_later": 180_000.0,
            "invoices_out_of_balance": 200_000.0,
        }.get(profile, 200_000.0)

    base_personnel = start_rev * shares.personnel
    base_other = start_rev * shares.other
    dep_monthly = FIXED_DEPRECIATION_MONTHLY_EUR
    interest_annual_rate = INTEREST_ANNUAL_RATE

    recv_prev = _r(start_rev * (params.days_sales_outstanding / 30.0) * vat)
    pay_prev = _r(
        start_rev
        * (shares.materials + shares.services)
        * (params.days_payables_outstanding / 30.0)
        * vat
    )
    inv_prev = _r(start_rev * shares.materials * 0.40)
    fa_prev = fixed_assets0
    loans_prev = loans0
    cash_prev = _r(cash0)
    equity_prev = _r(fa_prev + inv_prev + recv_prev + cash_prev - loans_prev - pay_prev)

    months: list[MonthlyReport] = []
    gen_meta: dict[str, Any] = {
        "one_off_events_applied": [],
        "ending_cash_note": None,
        "target_cash_at_end_eur": params.target_cash_at_end_eur,
        "starting_cash_eur": cash0,
        "opening_equity_eur": equity_prev,
        "balance_imbalance_by_month_eur": [],
        "cash_method": "indirect_roll_forward",
        "opening_fixed_assets_eur": fixed_assets0,
    }

    season_phase = random.Random(f"season:{seed}").uniform(0.0, 2.0 * math.pi)
    for i in range(n):
        month_date = _add_months(first_month, i)
        month_index_1based = i + 1
        # Calendar-month seasonality (Jan=0 … Dec=11) when factors provided;
        # otherwise a mild sine wiggle for VR-21.
        if factors is not None:
            cal_factor = float(factors[month_date.month - 1])
            seasonal = cal_factor
            if i == max(2, n // 3) and abs(cal_factor - 1.0) < 0.02:
                seasonal *= 0.92
        else:
            from payloq_schemas.constants import REVENUE_NOISE_BAND_FRACTION

            # Every seed gets its own wiggle. (A phase taken from seed % 7 gave only
            # seven different monthly histories, so many seeds repeated the same months.)
            seasonal = 1.0 + REVENUE_NOISE_BAND_FRACTION * math.sin(i * 0.9 + season_phase)
            if i == max(2, n // 3):
                seasonal *= 0.92
        # revenue_monthly_start_eur ≡ month 1 revenue (i=0).
        revenue = _r(start_rev * ((1.0 + growth) ** i) * seasonal)

        materials = _r(revenue * shares.materials)
        services = _r(revenue * shares.services)
        if partly_fixed:
            personnel = _r(0.35 * revenue * shares.personnel + 0.65 * base_personnel)
            other = _r(0.35 * revenue * shares.other + 0.65 * base_other)
        else:
            personnel = _r(revenue * shares.personnel)
            other = _r(revenue * shares.other)

        materials_and_services = materials + services
        depreciation = _r(dep_monthly * (0.99**i))
        operating_profit = _r(revenue - materials_and_services - personnel - other - depreciation)
        interest_expense = _r(loans_prev * interest_annual_rate / 12.0)
        profit_before_tax = _r(operating_profit - interest_expense)
        income_tax = _r(max(0.0, profit_before_tax) * CORPORATE_TAX_RATE)
        net_result = _r(profit_before_tax - income_tax)

        # Working capital levels from DSO / DPO / inventory rule.
        receivables = _r(revenue * (_dso_for_month(params, i, n) / 30.0) * vat)
        payables = _r(materials_and_services * (params.days_payables_outstanding / 30.0) * vat)
        inventory = _r(materials * 0.40)

        # One-off events: outflow = capex (adds fixed assets), inflow = loan drawdown.
        month_events = _events_for_month(events, month_index_1based)
        capex = 0.0
        draws = 0.0
        for ev in month_events:
            if ev.direction == "outflow":
                capex += ev.amount_eur
            else:
                draws += ev.amount_eur
            gen_meta["one_off_events_applied"].append(
                {
                    "month_index": month_index_1based,
                    "month": _fmt_month(month_date),
                    "amount_eur": ev.amount_eur,
                    "direction": ev.direction,
                    "label": ev.label,
                }
            )
        capex = _r(capex)
        draws = _r(draws)

        # Balances from flows (no target steering, no plug).
        repay = min(repay_per_month, max(0.0, loans_prev - loan_floor))
        loans = _r(loans_prev - repay + draws)
        fa = _r(fa_prev + capex - depreciation)
        # Indirect cash flow: profit + non-cash depreciation − working-capital build
        # − capex + net borrowing = change in cash.
        cash = _r(
            cash_prev
            + net_result
            + depreciation
            - (receivables - recv_prev)
            - (inventory - inv_prev)
            + (payables - pay_prev)
            - capex
            + (loans - loans_prev)
        )
        # Equity roll-forward: profit retained (no dividends in the pilot).
        equity = _r(equity_prev + net_result)
        other_cl = 0.0

        total_assets = _r(fa + inventory + receivables + cash)
        total_el = _r(equity + loans + payables + other_cl)
        gen_meta["balance_imbalance_by_month_eur"].append(_r(total_assets - total_el))

        months.append(
            MonthlyReport(
                month=_fmt_month(month_date),
                one_off_outflow_eur=capex,
                one_off_inflow_eur=draws,
                income_statement=IncomeStatement(
                    revenue=revenue,
                    materials_and_services=materials_and_services,
                    personnel_costs=personnel,
                    other_operating_costs=other,
                    depreciation=depreciation,
                    operating_profit=operating_profit,
                    interest_expense=interest_expense,
                    profit_before_tax=profit_before_tax,
                    income_tax=income_tax,
                    net_result=net_result,
                ),
                balance_sheet=BalanceSheet(
                    assets=Assets(
                        fixed_assets=fa,
                        inventory=inventory,
                        receivables=receivables,
                        cash=cash,
                        total_assets=total_assets,
                    ),
                    equity_and_liabilities=EquityAndLiabilities(
                        equity=equity,
                        loans=loans,
                        payables=payables,
                        other_current_liabilities=other_cl,
                        total_equity_and_liabilities=total_el,
                    ),
                ),
            )
        )

        fa_prev, inv_prev, recv_prev, pay_prev = fa, inventory, receivables, payables
        loans_prev, cash_prev, equity_prev = loans, cash, equity

    final_cash = months[-1].balance_sheet.assets.cash if months else None
    if final_cash is not None:
        gen_meta["ending_cash_eur"] = final_cash
        sources = dict(getattr(params, "field_sources", {}) or {})
        if sources.get("target_cash_at_end_eur") == "stated":
            gap = _r(final_cash - params.target_cash_at_end_eur)
            gen_meta["ending_cash_vs_target_eur"] = gap
            gen_meta["ending_cash_note"] = (
                f"ending_cash_from_flows={final_cash}; reference-only target gap={gap}"
            )
        else:
            gen_meta["ending_cash_note"] = f"ending_cash_from_flows={final_cash}"

    return months, gen_meta


def _history_from_month_cash(
    *,
    as_of: date,
    weeks: int,
    month_points: list[tuple[date, float]],
) -> list[BalanceHistoryPoint]:
    """Weekly balance history interpolated from the month-end cash path.

    The weekly series is derived from the monthly cash (which comes from the
    flows), not from a separate shaped curve. Dates outside the month range are
    clamped to the nearest month-end value. The final point is the cash at as_of.
    """
    pts = sorted(month_points, key=lambda p: p[0])

    def value_at(d: date) -> float:
        if d <= pts[0][0]:
            return float(pts[0][1])
        if d >= pts[-1][0]:
            return float(pts[-1][1])
        for (d0, v0), (d1, v1) in itertools.pairwise(pts):
            if d0 <= d <= d1:
                span = (d1 - d0).days or 1
                return float(v0) + (float(v1) - float(v0)) * (d - d0).days / span
        return float(pts[-1][1])

    out: list[BalanceHistoryPoint] = []
    for week_idx in range(1, weeks + 1):
        d = as_of - timedelta(days=7 * (weeks - week_idx))
        out.append(
            BalanceHistoryPoint(
                week=week_idx,
                date=d.isoformat(),
                balance=_r(value_at(d)),
            )
        )
    return out


def _split_amounts(total: float, n: int, seed: int | str) -> list[float]:
    """Split total into n positive parts that sum exactly to total.

    Sizes are drawn from a seeded log-normal spread, so a few invoices are large
    and most are smaller, as in a real ledger. Same seed, same split.
    """
    rng = random.Random(f"split:{seed}")
    weights = [rng.lognormvariate(0.0, 0.6) for _ in range(n)]
    s = sum(weights)
    raw = [total * w / s for w in weights]
    rounded = [_r(x) for x in raw]
    drift = _r(total - sum(rounded))
    rounded[-1] = _r(rounded[-1] + drift)
    # Fix non-positive last slice
    if rounded[-1] <= 0:
        for i in range(n - 1):
            if rounded[i] > 2 + abs(rounded[-1]):
                rounded[i] = _r(rounded[i] + rounded[-1] - 1)
                rounded[-1] = 1.0
                break
    return rounded


def _due_in_projection_week(as_of: date, week: int, *, day_in_week: int = 3) -> date:
    """Return a calendar due date that maps to projection week ``week`` (1-based)."""
    week = max(1, int(week))
    day = min(6, max(1, int(day_in_week)))
    return as_of + timedelta(days=7 * (week - 1) + day)


def _spread_weeks(n: int, first: int, last: int) -> list[int]:
    """Evenly spread ``n`` items across inclusive week indices first..last."""
    first = max(1, int(first))
    last = max(first, int(last))
    span = last - first + 1
    if n <= 0:
        return []
    if n == 1:
        return [first]
    return [first + (i * (span - 1)) // (n - 1) for i in range(n)]


def _cap_parts(parts: list[float], cap: float) -> list[float]:
    """Lower parts above ``cap`` and spread the excess over the others; sum unchanged.

    When the parts cannot all fit under the cap, they are made as even as possible.
    """
    total = _r(sum(parts))
    n = len(parts)
    if n == 0 or cap <= 0:
        return list(parts)
    if cap * n <= total:
        even = [_r(total / n)] * n
        even[-1] = _r(even[-1] + total - sum(even))
        return even
    out = [float(x) for x in parts]
    for _ in range(n):
        over = [i for i, x in enumerate(out) if x > cap]
        if not over:
            break
        excess = sum(out[i] - cap for i in over)
        for i in over:
            out[i] = cap
        room = [i for i, x in enumerate(out) if x < cap]
        weight = sum(out[i] for i in room)
        for i in room:
            out[i] += excess * (out[i] / weight if weight else 1.0 / len(room))
    rounded = [_r(x) for x in out]
    # Put the rounding cent on the smallest part so no part crosses the cap.
    j = min(range(n), key=lambda i: rounded[i])
    rounded[j] = _r(rounded[j] + total - sum(rounded))
    return rounded


def _balanced_weeks(
    sales: list[float],
    purchases: list[float],
    *,
    sales_range: tuple[int, int],
    purchase_range: tuple[int, int],
    week1_load: float = 0.0,
) -> tuple[list[int], list[int]]:
    """Projection week for each open invoice, keeping every week's net move small.

    Largest invoices are placed first, each in the allowed week where the week's
    net cash move (sales in, purchases out) stays closest to zero. Same amounts,
    same weeks. Without this, a few large invoices could land in one week and make
    that week's move many times bigger than anything in the cash history.
    """
    load: dict[int, float] = {1: float(week1_load)}
    items = [(float(a), "s", i) for i, a in enumerate(sales)] + [
        (-float(a), "p", i) for i, a in enumerate(purchases)
    ]
    items.sort(key=lambda item: (-abs(item[0]), item[1], item[2]))
    sales_w = [sales_range[0]] * len(sales)
    purch_w = [purchase_range[0]] * len(purchases)
    for amount, kind, idx in items:
        first, last = sales_range if kind == "s" else purchase_range
        week = min(
            range(first, last + 1),
            key=lambda w: (abs(load.get(w, 0.0) + amount), w),
        )
        load[week] = load.get(week, 0.0) + amount
        if kind == "s":
            sales_w[idx] = week
        else:
            purch_w[idx] = week
    return sales_w, purch_w


def _generate_invoices(
    *,
    as_of: date,
    receivables: float,
    payables: float,
    dso: float,
    dpo: float,
    profile: str,
    language: str,
    seed: int,
    texts: InvoiceDescriptiveTexts,
    invoice_count: int | None = None,
    horizon: int = 8,
    history_step: float = 0.0,
) -> list[OpenInvoice]:
    # FR-A-23: 15–25 invoices total unless a count was chosen, split sales/purchases.
    # The draw depends on the seed and on the company's own figures, so two
    # scenarios do not share one ledger.
    from payloq_schemas.constants import INVOICE_COUNT_DRAW

    rng = random.Random(f"invoices:{seed}:{profile}:{round(receivables)}:{round(payables)}")
    drawn = rng.randint(*INVOICE_COUNT_DRAW)
    total_n = invoice_count if invoice_count else drawn
    n_sales = min(total_n - 5, max(7, round(total_n * rng.uniform(0.45, 0.6))))
    n_purch = total_n - n_sales
    sales_amts = _split_amounts(receivables, n_sales, f"{seed}:{profile}:sales")
    purch_amts = _split_amounts(payables, n_purch, f"{seed}:{profile}:purchases")
    if profile not in ("cash_critical", "weak") and history_step > 0:
        # One invoice should not move cash far more than the company's biggest
        # month-to-month cash change; larger shares are spread over the others.
        from payloq_schemas.constants import PROJECTION_HISTORY_SCALE_RATIO

        cap = 0.6 * PROJECTION_HISTORY_SCALE_RATIO * history_step
        sales_amts = _cap_parts(sales_amts, cap)
        purch_amts = _cap_parts(purch_amts, cap)
    # Slower payers leave more sales invoices overdue: one, plus one per 15 days of
    # DSO above 30 days, at most a quarter of the sales invoices.
    n_over = max(1, min(n_sales // 4, 1 + int(max(0.0, float(dso) - 30.0) // 15)))
    if profile not in ("cash_critical", "weak"):
        # Overdue invoices are all assumed to come in during week 1, so the
        # smallest ones are the overdue ones; that keeps week 1 in scale too.
        order = sorted(range(len(sales_amts)), key=lambda i: (sales_amts[i], i))
        overdue_first = order[:n_over] + sorted(order[n_over:])
        sales_amts = [sales_amts[i] for i in overdue_first]

    def _shuffled(items) -> list[str]:
        items = list(items)
        return rng.sample(items, len(items))

    def _paired(names, descriptions) -> tuple[list[str], list[str]]:
        # The lists are written in pairs (supplier i sells description i), so one
        # shuffle is applied to both and a supplier keeps its own description.
        names, descriptions = list(names), list(descriptions)
        order = rng.sample(range(len(names)), len(names)) if names else []
        return (
            [names[j] for j in order],
            [descriptions[j % len(descriptions)] for j in order] if descriptions else [],
        )

    sales_cp = _shuffled(texts.sales_counterparties or SALES_COUNTERPARTIES_FI)
    sales_desc = _shuffled(texts.sales_descriptions or SALES_DESCRIPTIONS_FI)
    purch_cp, purch_desc = _paired(
        texts.purchase_counterparties or PURCHASE_COUNTERPARTIES_FI,
        texts.purchase_descriptions or PURCHASE_DESCRIPTIONS_FI,
    )

    def _issued_by_as_of(issue: date, due: date, i: int) -> date:
        """An open invoice exists on the as-of date, so it was issued on or before it."""
        if issue <= as_of:
            return issue
        return min(as_of - timedelta(days=1 + i % 7), due)

    sales_id0 = 2600 + rng.randint(0, 40) * 10
    purch_id0 = sales_id0 + 500 + rng.randint(0, 40) * 10

    # Projection horizon for due staggering (keep weekly moves near history scale).
    # Start open (non-overdue) dues at week 2 so week-1 is not overdue+open piled up.
    # Dues stay inside the first 8 weeks (or the whole forecast when it is shorter);
    # a longer forecast shows the weeks after the known invoices as they are.
    due_weeks = min(8, int(horizon))
    sales_last_w = min(due_weeks, max(4, int(math.ceil(float(dso) / 7.0))))
    purch_last_w = min(due_weeks, max(4, int(math.ceil(float(dpo) / 7.0))))
    sales_weeks = _spread_weeks(max(0, n_sales - n_over), 2, sales_last_w)
    purch_weeks = _spread_weeks(n_purch, 2, purch_last_w)
    if profile not in ("cash_critical", "weak"):
        # Good / default and turning-critical-later: no week should jump far above
        # the history's scale. (cash_critical keeps its intended week-3 cliff.)
        purch_hi = (
            min(due_weeks - 1, purch_last_w)
            if profile == "cash_turning_critical_later"
            else purch_last_w
        )
        sales_weeks, purch_weeks = _balanced_weeks(
            sales_amts[n_over:],
            purch_amts,
            sales_range=(2, sales_last_w),
            purchase_range=(2, max(2, purch_hi)),
            week1_load=sum(sales_amts[:n_over]),
        )

    invoices: list[OpenInvoice] = []

    # Sales: mix of overdue + future dues
    for i, amt in enumerate(sales_amts):
        if profile == "cash_critical":
            if i == 0:
                # One overdue → week-1 inflow
                issue = as_of - timedelta(days=int(dso) + 10)
                due = as_of - timedelta(days=17)
                status = "overdue"
            elif i <= 2:
                # Due in week 4 (after the purchase cliff)
                issue = as_of - timedelta(days=5)
                due = as_of + timedelta(days=21 + i * 3)
                status = "open"
            else:
                # Remaining collections after the cliff, inside the due weeks (5–8)
                w = 5 + ((i - 3) % max(1, due_weeks - 4))
                due = _due_in_projection_week(as_of, w, day_in_week=2 + (i % 4))
                issue = due - timedelta(days=int(dso))
                status = "open"
        elif profile == "cash_turning_critical_later":
            # Near-term projection must stay solvent (crisis lives in history ~week 20).
            # Stagger collections across weeks 1–8 so purchases never cliff first.
            if i < n_over:
                late = rng.randint(2, 6 + int(max(0.0, float(dso) - 30.0)))
                issue = as_of - timedelta(days=int(dso) + late)
                due = as_of - timedelta(days=late)
                status = "overdue"
            else:
                k = i - n_over
                w = sales_weeks[k] if k < len(sales_weeks) else sales_last_w
                due = _due_in_projection_week(as_of, w, day_in_week=2 + (i % 4))
                issue = due - timedelta(days=max(14, int(dso) // 2))
                status = "open"
        elif profile == "weak":
            if i < n_over:
                late = rng.randint(3, 6 + int(max(0.0, float(dso) - 30.0)))
                issue = as_of - timedelta(days=int(dso) + late)
                due = as_of - timedelta(days=late)
                status = "overdue"
            else:
                k = i - n_over
                w = sales_weeks[k] if k < len(sales_weeks) else sales_last_w
                due = _due_in_projection_week(as_of, w, day_in_week=1 + (i % 5))
                issue = due - timedelta(days=int(dso))
                status = "open" if due >= as_of else "overdue"
        else:  # good / default — spread dues to avoid one 180k+ week
            if i < n_over:
                late = rng.randint(2, 6 + int(max(0.0, float(dso) - 30.0)))
                issue = as_of - timedelta(days=int(dso) + late)
                due = as_of - timedelta(days=late)
                status = "overdue"
            else:
                k = i - n_over
                w = sales_weeks[k] if k < len(sales_weeks) else sales_last_w
                due = _due_in_projection_week(as_of, w, day_in_week=2 + (i % 4))
                issue = due - timedelta(days=int(dso))
                if issue > as_of:
                    issue = as_of - timedelta(days=1 + (i % 5))
                status = "open" if due >= as_of else "overdue"

        issue = _issued_by_as_of(issue, due, i)
        net, vat, gross = _vat_split(amt)
        invoices.append(
            OpenInvoice(
                id=f"S-{sales_id0 + i}",
                type="sales",
                counterparty=pick(list(sales_cp), i),
                description=pick(list(sales_desc), i),
                issue_date=issue.isoformat(),
                due_date=due.isoformat(),
                amount_incl_vat=gross,
                amount_net_eur=net,
                vat_eur=vat,
                status=status,  # type: ignore[arg-type]
            )
        )

    # Purchases
    for i, amt in enumerate(purch_amts):
        if profile == "cash_critical":
            # Cluster large outflows in week 3 (days 15–21 after as_of)
            issue = as_of - timedelta(days=10 + (i % 5))
            due = as_of + timedelta(days=15 + (i % 6))  # ~Nov 15–21 if as_of Oct 31
            status = "open"
        elif profile == "cash_turning_critical_later":
            # Spread supplier dues across weeks 2–7 (no early cliff before sales).
            w = purch_weeks[i] if i < len(purch_weeks) else purch_last_w
            w = min(due_weeks - 1, max(2, w))
            due = _due_in_projection_week(as_of, w, day_in_week=1 + (i % 5))
            issue = due - timedelta(days=int(dpo))
            status = "open" if due >= as_of else "overdue"
        elif profile == "weak":
            w = purch_weeks[i] if i < len(purch_weeks) else purch_last_w
            due = _due_in_projection_week(as_of, w, day_in_week=2 + (i % 4))
            issue = as_of - timedelta(days=5 + (i % 6))
            status = "open" if due >= as_of else "overdue"
        else:
            # good / default — spread across DPO window
            w = purch_weeks[i] if i < len(purch_weeks) else purch_last_w
            due = _due_in_projection_week(as_of, w, day_in_week=1 + (i % 5))
            issue = due - timedelta(days=int(dpo))
            if issue > as_of:
                issue = as_of - timedelta(days=2 + (i % 4))
            status = "open" if due >= as_of else "overdue"

        issue = _issued_by_as_of(issue, due, i)
        net, vat, gross = _vat_split(amt)
        invoices.append(
            OpenInvoice(
                id=f"P-{purch_id0 + i}",
                type="purchase",
                counterparty=pick(list(purch_cp), i),
                description=pick(list(purch_desc), i),
                issue_date=issue.isoformat(),
                due_date=due.isoformat(),
                amount_incl_vat=gross,
                amount_net_eur=net,
                vat_eur=vat,
                status=status,  # type: ignore[arg-type]
            )
        )

    # Re-balance exact AR/AP sums after status logic (amounts already split)
    sales_sum = sum(x.amount_incl_vat for x in invoices if x.type == "sales")
    purch_sum = sum(x.amount_incl_vat for x in invoices if x.type == "purchase")
    if abs(sales_sum - receivables) > 0.02:
        for inv in reversed(invoices):
            if inv.type == "sales":
                new_gross = _r(inv.amount_incl_vat + (receivables - sales_sum))
                net, vat, gross = _vat_split(new_gross)
                inv.amount_incl_vat = gross
                inv.amount_net_eur = net
                inv.vat_eur = vat
                break
    if abs(purch_sum - payables) > 0.02:
        for inv in reversed(invoices):
            if inv.type == "purchase":
                new_gross = _r(inv.amount_incl_vat + (payables - purch_sum))
                net, vat, gross = _vat_split(new_gross)
                inv.amount_incl_vat = gross
                inv.amount_net_eur = net
                inv.vat_eur = vat
                break

    _ = language  # texts.language already selected by caller / LLM
    return invoices


def _week_index(as_of: date, due: date, weeks: int) -> int | None:
    """Map a due date to projection week 1..weeks. Overdue sales handled separately."""
    # Week 1 ends as_of + 7, week 2 ends as_of + 14, ...
    if due <= as_of:
        return None  # overdue — caller decides
    delta = (due - as_of).days
    w = math.ceil(delta / 7.0)
    if w < 1:
        w = 1
    if w > weeks:
        return None
    return w


def _project_from_invoices(
    *,
    as_of: date,
    opening_cash: float,
    invoices: list[OpenInvoice],
    weeks: int,
) -> list[ProjectionWeek]:
    sales = [0.0] * weeks
    purch = [0.0] * weeks
    overdue_sales = [0.0] * weeks

    for inv in invoices:
        due = date.fromisoformat(inv.due_date)
        if inv.type == "sales":
            if inv.status == "overdue" or due <= as_of:
                # E-06: overdue sales are an assumed week-1 inflow, kept separate.
                sales[0] += inv.amount_incl_vat
                overdue_sales[0] += inv.amount_incl_vat
            else:
                w = _week_index(as_of, due, weeks)
                if w is not None:
                    sales[w - 1] += inv.amount_incl_vat
        else:
            if due <= as_of:
                purch[0] += inv.amount_incl_vat
            else:
                w = _week_index(as_of, due, weeks)
                if w is not None:
                    purch[w - 1] += inv.amount_incl_vat

    bal = opening_cash
    out: list[ProjectionWeek] = []
    for i in range(weeks):
        week_end = as_of + timedelta(days=7 * (i + 1))
        si = _r(sales[i])
        po = _r(purch[i])
        bal = _r(bal + si - po)
        out.append(
            ProjectionWeek(
                week=i + 1,
                week_end=week_end.isoformat(),
                sales_inflow=si,
                purchase_outflow=po,
                projected_balance=bal,
                overdue_sales_inflow=_r(overdue_sales[i]),
                one_off_outflow_eur=0.0,
            )
        )
    return out


def write_pack(
    pack: ScenarioPack,
    out_dir: Path,
    *,
    write_xlsx: bool = True,
    seed: int = 42,
    software_version: str | None = None,
    raw_llm_output: str | None = None,
    llm_name: str | None = None,
    validation: dict | None = None,
    seed_attempts: list | None = None,
    number_of_retries: int = 0,
    param_clips: list | None = None,
    test_only_broken: bool = False,
    write_data_files: bool = True,
) -> Path:
    """Write SRS §6.6 folder (JSON + scenario.xlsx + answer_key + run_log)."""
    import json
    from datetime import datetime, timezone

    from payloq_generator.answer_key import build_answer_key
    from payloq_schemas.constants import SOFTWARE_VERSION

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # Never leave previous-run data files in place (VR-30 + repeatability):
    # a failed write must not keep stale input/monthly/cash JSON for hashing.
    _DATA_FILES = (
        "input.json",
        "monthly_reports.json",
        "cash_and_invoices.json",
        "answer_key.json",
        "accounting_entries.json",
        "financial_statement.json",
        "accounts_receivable.json",
        "accounts_payable.json",
        "cashflow_forecast.json",
        "creditor_report.json",
        "slump_warning.json",
    )
    from payloq_export_xlsx.csv_writer import CSV_FILES

    for name in (*_DATA_FILES, *CSV_FILES):
        stale = out_dir / name
        if stale.exists():
            stale.unlink()
    for stale in out_dir.glob("scenario*.xlsx"):
        stale.unlink()

    from payloq_schemas.run_summary import build_run_summary

    answer_key = build_answer_key(pack) if write_data_files else None
    run_summary = build_run_summary(pack)
    ver = software_version or SOFTWARE_VERSION
    gen_meta = getattr(pack, "_generator_meta", None) or {}
    run_log = {
        "software_version": ver,
        "seed": seed,
        "language_model_name": llm_name,
        "run_time": datetime.now(timezone.utc).isoformat(),
        "validation_result": (validation or {}).get("validation_result", "unknown"),
        "validation": validation,
        "number_of_retries": number_of_retries,
        "seed_attempts": seed_attempts or [{"seed": seed, "ok": (validation or {}).get("ok")}],
        "parameter_clips": param_clips or [],
        "parameters": pack.input.parameters_from_language_model.model_dump(),
        "options": pack.input.options.model_dump(),
        "pack_label": pack.input.options.scenario_id or pack.input.meta.scenario,
        "client_format_checks": None,
        "behavior_profile": (
            (pack.input.meta.note or "").split("behavior_profile=")[-1].split("|")[0].strip()
            if pack.input.meta.note and "behavior_profile=" in (pack.input.meta.note or "")
            else None
        ),
        "ending_cash": {
            "ending_cash_eur": gen_meta.get("ending_cash_eur"),
            "note": gen_meta.get("ending_cash_note")
            or "parameters drive ending cash via dynamics; not forced exact equality",
            "reference_only": {
                "field": "target_cash_at_end_eur",
                "value": gen_meta.get("target_cash_at_end_eur"),
                "label": "Target cash (reference only)",
            },
        },
        "one_off_events_applied": gen_meta.get("one_off_events_applied") or [],
        "run_summary": run_summary,
        "test_only_broken": test_only_broken or False,
        "python_version": __import__("sys").version.split()[0],
    }

    # Always write run_log (even on validation failure — VR-30 reason trail)
    (out_dir / "run_log.json").write_text(
        json.dumps(run_log, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    if raw_llm_output is not None:
        (out_dir / "raw_llm_output.txt").write_text(raw_llm_output, encoding="utf-8")

    if not write_data_files:
        return out_dir

    (out_dir / "input.json").write_text(
        pack.input.model_dump_json(indent=2) + "\n", encoding="utf-8"
    )
    (out_dir / "monthly_reports.json").write_text(
        pack.monthly_reports.model_dump_json(indent=2) + "\n", encoding="utf-8"
    )
    (out_dir / "cash_and_invoices.json").write_text(
        pack.cash_and_invoices.model_dump_json(indent=2) + "\n", encoding="utf-8"
    )
    # Client format (pilot): same data, in the six files the client asked for.
    from payloq_generator.client_format import write_client_files

    client_checks = write_client_files(
        pack, out_dir, warning_threshold_eur=pack.input.options.warning_threshold_eur
    )
    run_log["client_format_checks"] = client_checks
    (out_dir / "run_log.json").write_text(
        json.dumps(run_log, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    output = pack.input.options.output
    if output.accounting_entries:
        from payloq_schemas.accounting import build_journal

        (out_dir / "accounting_entries.json").write_text(
            json.dumps(build_journal(pack.monthly_reports.months), indent=2, ensure_ascii=False)
            + "\n",
            encoding="utf-8",
        )
    if answer_key is not None:
        (out_dir / "answer_key.json").write_text(
            json.dumps(answer_key, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )

    if output.csv:
        from payloq_export_xlsx.csv_writer import write_scenario_csv

        write_scenario_csv(pack, out_dir)

    if write_xlsx and output.excel:
        from payloq_export_xlsx.writer import write_scenario_xlsx

        scenario = pack.input.options.scenario_id or pack.input.meta.scenario or "scenario"
        write_scenario_xlsx(pack, out_dir / "scenario.xlsx")
        write_scenario_xlsx(pack, out_dir / f"scenario_{scenario}.xlsx")

    return out_dir


def break_receivables_mismatch(pack: ScenarioPack, *, delta_eur: float = 2_100.0) -> ScenarioPack:
    """Deliberately break VR-05 for TEST_ONLY_BROKEN (scenario 9.5)."""
    pack = pack.model_copy(deep=True)
    sales = [i for i in pack.cash_and_invoices.open_invoices if i.type == "sales"]
    if not sales:
        return pack
    # Shrink open sales totals without changing balance-sheet receivables
    remaining = delta_eur
    for inv in sales:
        if remaining <= 0:
            break
        cut = min(remaining, max(0.0, inv.amount_incl_vat - 1.0))
        new_gross = _r(inv.amount_incl_vat - cut)
        net, vat, gross = _vat_split(new_gross)
        inv.amount_incl_vat = gross
        inv.amount_net_eur = net
        inv.vat_eur = vat
        remaining = _r(remaining - cut)
    # Keep projection consistent with (broken) invoices so only VR-05 fails
    as_of_s = pack.cash_and_invoices.meta.as_of
    if as_of_s:
        from datetime import date as _date

        last_cash = pack.monthly_reports.months[-1].balance_sheet.assets.cash
        pack.cash_and_invoices.projection_from_open_invoices = _project_from_invoices(
            as_of=_date.fromisoformat(as_of_s),
            opening_cash=last_cash,
            invoices=pack.cash_and_invoices.open_invoices,
            weeks=pack.input.options.output.projection_weeks,
        )
    note = pack.input.meta.note or ""
    pack.input.meta.note = (
        note + " Test case: open sales invoices do not add up to receivables."
    ).strip()
    pack.input.meta.scenario = "invoices_out_of_balance"
    if pack.input.options.scenario_id:
        pack.input.options.scenario_id = "invoices_out_of_balance"
    return pack


def load_input(path: Path) -> GeneratorInput:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return GeneratorInput.model_validate(data)
