"""E-01, E-02, and plain-language checks for scale and behaviour warnings."""

from __future__ import annotations

import itertools
import re
from datetime import date, timedelta

from payloq_schemas.constants import (
    MONEY_TOLERANCE_EUR,
    WEEKLY_HISTORY_MOM_TOLERANCE_EUR,
)
from payloq_schemas.models import BalanceHistoryPoint, ScenarioPack

_PLAIN_WORD = re.compile(r"[A-Za-z]{3,}")

# Warnings whose text a reader sees. A code on its own is not enough (E-07).
SCALE_BEHAVIOUR_WARNING_CODES: frozenset[str] = frozenset(
    {
        "projection_history_scale",
        "projection_history_timing",
        "behaviour_cash_critical_timing",
        "behaviour_cash_critical_pnl",
        "behaviour_later_critical_timing",
        "profitable_with_negative_cash",
        "revenue_volatility",
        "cash_below_covenant",
        "behaviour_good_profit",
        "behaviour_good_cash",
        "behaviour_weak_loss",
        "behaviour_weak_cash",
        "behaviour_cash_critical",
        "behaviour_later_critical",
        "behaviour_later_critical_early_proj",
    }
)


def _near(a: float, b: float, tol: float = MONEY_TOLERANCE_EUR) -> bool:
    return abs(a - b) <= tol


def _month_end(yyyy_mm: str) -> date:
    year, month = (int(part) for part in yyyy_mm.split("-"))
    if month == 12:
        nxt = date(year + 1, 1, 1)
    else:
        nxt = date(year, month + 1, 1)
    return nxt - timedelta(days=1)


def history_from_month_cash(
    *,
    as_of: date,
    weeks: int,
    month_points: list[tuple[date, float]],
) -> list[tuple[str, float]]:
    """Same weekly series the generator builds from month-end cash."""
    pts = sorted(month_points, key=lambda item: item[0])

    def value_at(day: date) -> float:
        if day <= pts[0][0]:
            return float(pts[0][1])
        if day >= pts[-1][0]:
            return float(pts[-1][1])
        for (d0, v0), (d1, v1) in itertools.pairwise(pts):
            if d0 <= day <= d1:
                span = (d1 - d0).days or 1
                return float(v0) + (float(v1) - float(v0)) * (day - d0).days / span
        return float(pts[-1][1])

    out: list[tuple[str, float]] = []
    for week_idx in range(1, weeks + 1):
        day = as_of - timedelta(days=7 * (weeks - week_idx))
        out.append((day.isoformat(), round(value_at(day), 2)))
    return out


def weekly_history_problems(pack: ScenarioPack) -> list[str]:
    """E-01: history is the month-end cash path, and weekly moves stay inside it."""
    months = pack.monthly_reports.months
    hist = pack.cash_and_invoices.balance_history
    if len(months) < 1 or len(hist) < 2:
        return ["Weekly history must be built from month-end cash."]
    as_of_s = pack.cash_and_invoices.meta.as_of
    if not as_of_s:
        return ["Weekly history needs an as-of date so it can follow month-end cash."]
    as_of = date.fromisoformat(as_of_s)
    points = [(_month_end(m.month), m.balance_sheet.assets.cash) for m in months]
    expected = history_from_month_cash(as_of=as_of, weeks=len(hist), month_points=points)
    last_cash = months[-1].balance_sheet.assets.cash
    expected[-1] = (as_of.isoformat(), round(last_cash, 2))
    for got, (exp_date, exp_bal) in zip(hist, expected):
        if got.date != exp_date or not _near(got.balance, exp_bal):
            return [
                ("Weekly history must be built from month-end cash only. "
                f"Week {got.week} ({got.date}) is {got.balance:,.2f} EUR, "
                f"but the month-end cash path is {exp_bal:,.2f} EUR on {exp_date}.")
            ]
    mom = [
        abs(months[i].balance_sheet.assets.cash - months[i - 1].balance_sheet.assets.cash)
        for i in range(1, len(months))
    ]
    weekly = [abs(hist[i].balance - hist[i - 1].balance) for i in range(1, len(hist))]
    max_mom = max(mom) if mom else 0.0
    max_week = max(weekly) if weekly else 0.0
    limit = max_mom + WEEKLY_HISTORY_MOM_TOLERANCE_EUR
    if max_week > limit + 1e-9:
        return [
            ("The largest weekly cash change "
            f"({max_week:,.2f} EUR) is above the largest month-to-month cash change "
            f"({max_mom:,.2f} EUR) plus the {WEEKLY_HISTORY_MOM_TOLERANCE_EUR:.0f} EUR tolerance.")
        ]
    return []


def _expected_outflow_by_month(pack: ScenarioPack) -> dict[int, float]:
    """Special investment plus other outflows, with the investment counted once."""
    params = pack.input.parameters_from_language_model
    amount = float(params.special_investment_eur or 0.0)
    month_i = int(params.special_investment_month or 2)
    totals: dict[int, float] = {}
    special_placed = False
    for ev in params.one_off_events or []:
        if ev.direction != "outflow":
            continue
        totals[ev.month_index] = round(totals.get(ev.month_index, 0.0) + float(ev.amount_eur), 2)
        if (
            amount > 0
            and ev.month_index == month_i
            and abs(float(ev.amount_eur) - amount) <= MONEY_TOLERANCE_EUR
        ):
            special_placed = True
    if amount > MONEY_TOLERANCE_EUR and not special_placed:
        totals[month_i] = round(totals.get(month_i, 0.0) + amount, 2)
    return totals


def _implied_capex(pack: ScenarioPack, month_index: int) -> float | None:
    """Capex implied by the cash identity. None when the later payable plug owns the month."""
    months = pack.monthly_reports.months
    if month_index < 2 or month_index > len(months):
        return None
    if month_index == len(months):
        # The cash-critical payable adjustment rewrites the last balance sheet
        # after cash is already fixed, so the identity is not a capex measure there.
        return None
    prev = months[month_index - 2]
    cur = months[month_index - 1]
    pb = prev.balance_sheet
    cb = cur.balance_sheet
    implied = (
        pb.assets.cash
        + cur.income_statement.net_result
        + cur.income_statement.depreciation
        - (cb.assets.receivables - pb.assets.receivables)
        - (cb.assets.inventory - pb.assets.inventory)
        + (cb.equity_and_liabilities.payables - pb.equity_and_liabilities.payables)
        + (cb.equity_and_liabilities.loans - pb.equity_and_liabilities.loans)
        - cb.assets.cash
    )
    return round(implied, 2)


def special_investment_problems(pack: ScenarioPack) -> list[str]:
    """E-02: one non-zero special investment, one outflow, in the stated month."""
    params = pack.input.parameters_from_language_model
    amount = float(params.special_investment_eur or 0.0)
    if amount <= MONEY_TOLERANCE_EUR:
        return []
    month_i = int(params.special_investment_month or 2)
    months = pack.monthly_reports.months
    n = len(months)
    label = f"Special investment of {amount:,.2f} EUR"
    if month_i < 1 or month_i > n:
        return [
            (f"{label} was not applied as exactly one outflow in month {month_i}. "
            f"That month is outside the {n} monthly reports, so the run cannot place it.")
        ]
    month_name = months[month_i - 1].month
    expected = _expected_outflow_by_month(pack).get(month_i, 0.0)
    got = float(months[month_i - 1].one_off_outflow_eur or 0.0)
    if not _near(got, expected):
        return [
            (f"{label} must be exactly one outflow in month {month_i} ({month_name}). "
            f"Monthly cash shows {got:,.2f} EUR of one-off outflow that month, "
            f"expected {expected:,.2f} EUR.")
        ]
    implied = _implied_capex(pack, month_i)
    if implied is not None and not _near(implied, got):
        return [
            (f"{label} must be exactly one outflow in month {month_i} ({month_name}). "
            f"The cash movement implies {implied:,.2f} EUR of investment outflow, "
            f"not {got:,.2f} EUR.")
        ]
    # A second copy in another month.
    for i, month in enumerate(months, start=1):
        if i == month_i:
            continue
        other = float(month.one_off_outflow_eur or 0.0)
        other_expected = _expected_outflow_by_month(pack).get(i, 0.0)
        if _near(other - other_expected, amount):
            return [
                (f"{label} also appears as an outflow in month {i} ({month.month}). "
                f"It must be exactly one outflow, in month {month_i} ({month_name}).")
            ]
    # History must not invent another full-size drop outside the stated month.
    for i in range(1, len(pack.cash_and_invoices.balance_history)):
        prev_p: BalanceHistoryPoint = pack.cash_and_invoices.balance_history[i - 1]
        cur_p: BalanceHistoryPoint = pack.cash_and_invoices.balance_history[i]
        drop = prev_p.balance - cur_p.balance
        if _near(drop, amount, tol=1.0) and cur_p.date[:7] != month_name:
            return [
                (f"{label} shows up again as a {drop:,.2f} EUR cash drop on {cur_p.date}, "
                f"outside month {month_i} ({month_name}). "
                "It must be exactly one outflow in that month.")
            ]
    proj_extra = 0.0
    for week in pack.cash_and_invoices.projection_from_open_invoices:
        proj_extra += float(getattr(week, "one_off_outflow_eur", 0.0) or 0.0)
    if proj_extra > MONEY_TOLERANCE_EUR:
        return [
            (f"{label} also appears in the open-invoice projection "
            f"({proj_extra:,.2f} EUR). It must be exactly one outflow, "
            f"in month {month_i} ({month_name}), not a second time in the projection.")
        ]
    return []


def plain_language_problems(message: str, *, code: str) -> list[str]:
    """E-07: a scale or behaviour warning needs a sentence, not only a code."""
    text = (message or "").strip()
    if not text or text == code or re.fullmatch(r"[A-Z]{1,6}-?\d+", text):
        return [
            f"Warning {code} is only a code. Say what happened in a full sentence."
        ]
    words = _PLAIN_WORD.findall(text)
    if len(words) < 8 or "." not in text:
        return [
            (f"Warning {code} must be a plain sentence a reader can follow without the code. "
            f"Got: {text}")
        ]
    return []
