"""Client data format (pilot): build the six JSON files the client asked for.

Files produced from a ScenarioPack:
  - financial_statement.json  (single reporting month, YTD sums)
  - accounts_receivable.json  (sales invoices, aging buckets)
  - accounts_payable.json     (purchase invoices, aging buckets)
  - cashflow_forecast.json    (daily balances)
  - creditor_report.json      (financial statement + both agings)
  - slump_warning.json        (only when a warning threshold is given)

Notes
  - Values are derived from the pack in code. Nothing is invented.
  - Daily forecast values are linear interpolation between the weekly
    projection points (the pack only has weekly points).
  - The warning threshold is not part of the pack. slump_warning.json is
    written only when the caller passes ``warning_threshold_eur``.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

AGING_LABELS = ["Ei erääntynyt", "1-30", "31-60", "61-90", "yli 90"]


def _d(s: str) -> dt.date:
    return dt.date.fromisoformat(s)


def _bucket(days_overdue: int) -> int:
    if days_overdue <= 0:
        return 0
    if days_overdue <= 30:
        return 1
    if days_overdue <= 60:
        return 2
    if days_overdue <= 90:
        return 3
    return 4


def aging_report(invoices: list[dict[str, Any]], as_of: dt.date) -> dict[str, Any]:
    counts = [0] * 5
    amounts = [0.0] * 5
    for inv in invoices:
        b = _bucket((as_of - _d(inv["due_date"])).days)
        counts[b] += 1
        amounts[b] += float(inv["amount_incl_vat"])
    total = sum(amounts)
    return {
        "openInvoiceCount": sum(counts),
        "totalOpenAmount": round(total, 2),
        "totalOverdueAmount": round(total - amounts[0], 2),
        "buckets": [
            {"label": AGING_LABELS[i], "invoiceCount": counts[i], "amount": round(amounts[i], 2)}
            for i in range(5)
        ],
    }


def daily_forecast(
    as_of: dt.date, latest_balance: float, weekly: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    points: list[tuple[dt.date, float]] = [(as_of, float(latest_balance))]
    for w in weekly:
        points.append((_d(w["week_end"]), float(w["projected_balance"])))
    rows: list[dict[str, Any]] = []
    for (d0, b0), (d1, b1) in zip(points, points[1:]):
        span = (d1 - d0).days
        if span <= 0:
            continue
        for k in range(1, span + 1):
            bal = b0 + (b1 - b0) * k / span
            rows.append({"date": (d0 + dt.timedelta(days=k)).isoformat(), "balance": round(bal, 2)})
    return rows


def slump_window(daily: list[dict[str, Any]], threshold: float) -> dict[str, Any]:
    """Days below the threshold, plus/minus one week, as in the client sample."""
    lo = min(daily, key=lambda r: r["balance"])
    below = [r for r in daily if r["balance"] < threshold]
    if not below:
        return {"lowestBalance": lo["balance"], "lowestBalanceDate": lo["date"],
                "slumpStart": None, "slumpEnd": None, "days": []}
    first, last = _d(below[0]["date"]), _d(below[-1]["date"])
    start, end = first - dt.timedelta(days=7), last + dt.timedelta(days=7)
    days = [r for r in daily if start <= _d(r["date"]) <= end]
    return {
        "lowestBalance": lo["balance"],
        "lowestBalanceDate": lo["date"],
        "slumpStart": first.isoformat(),
        "slumpEnd": last.isoformat(),
        "days": days,
    }


def build_client_files(
    pack: Any, *, warning_threshold_eur: float | None = None
) -> dict[str, Any]:
    """Return {file name: JSON-ready object} for the client format."""
    cash = pack.cash_and_invoices.model_dump()
    mon = pack.monthly_reports.model_dump()
    as_of = _d(cash["meta"]["as_of"])

    sales = [i for i in cash["open_invoices"] if i["type"] == "sales"]
    purch = [i for i in cash["open_invoices"] if i["type"] == "purchase"]
    ar = aging_report(sales, as_of)
    ap = aging_report(purch, as_of)

    daily = daily_forecast(as_of, cash["balance_history"][-1]["balance"], cash["projection_from_open_invoices"])

    months = mon["months"]
    last = months[-1]
    year = last["month"][:4]
    ytd = [m for m in months if m["month"].startswith(year)]
    last_end = (_d(last["month"] + "-01") + dt.timedelta(days=32)).replace(day=1) - dt.timedelta(days=1)
    bs = last["balance_sheet"]
    eq = bs["equity_and_liabilities"]
    fs = {
        "reportingMonthSource": "MONTHLY_REPORTS",
        "reportingMonthEnd": last_end.isoformat(),
        "fiscalYearStart": f"{year}-01-01",
        "comparisonPeriodEnd": None,
        "revenue": round(sum(m["income_statement"]["revenue"] for m in ytd), 2),
        "comparisonRevenue": None,
        "operatingResult": round(sum(m["income_statement"]["operating_profit"] for m in ytd), 2),
        "comparisonOperatingResult": None,
        "equity": float(eq["equity"]),
        "balanceSheetTotal": float(bs["assets"]["total_assets"]),
        "cash": float(bs["assets"]["cash"]),
        "shortTermLiabilities": round(float(eq["payables"]) + float(eq["other_current_liabilities"]), 2),
        "longTermLiabilities": float(eq["loans"]),
    }

    files: dict[str, Any] = {
        "financial_statement.json": fs,
        "accounts_receivable.json": ar,
        "accounts_payable.json": ap,
        "cashflow_forecast.json": daily,
        "creditor_report.json": {
            "status": "available",
            "financialStatement": fs,
            "purchaseInvoiceAging": ap,
            "salesInvoiceAging": ar,
        },
    }
    if warning_threshold_eur is not None:
        files["slump_warning.json"] = slump_window(daily, float(warning_threshold_eur))
    return files


def write_client_files(
    pack: Any, out_dir: Any, *, warning_threshold_eur: float | None = None
) -> dict[str, Any]:
    """Write the client files, read them back, and return the check result."""
    import json
    from pathlib import Path

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    files = build_client_files(pack, warning_threshold_eur=warning_threshold_eur)
    for name, obj in files.items():
        (out / name).write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return check_client_files(out)


def check_client_files(out_dir: Any) -> dict[str, Any]:
    """Read the written client files back and list consistency problems.

    These are warnings only. The client's real data can be unusual, so a
    problem here never blocks a run.
    """
    import json
    from pathlib import Path

    out = Path(out_dir)
    issues: list[dict[str, Any]] = []

    def load(name: str) -> Any:
        f = out / name
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None

    def add(file: str, check: str, detail: str) -> None:
        issues.append({"file": file, "check": check, "detail": detail})

    for name in ("accounts_receivable.json", "accounts_payable.json"):
        rep = load(name)
        if rep is None:
            continue
        counts = sum(b["invoiceCount"] for b in rep["buckets"])
        amounts = sum(b["amount"] for b in rep["buckets"])
        if counts != rep["openInvoiceCount"]:
            add(name, "aging_count_mismatch", f"buckets {counts} vs total {rep['openInvoiceCount']}")
        if abs(amounts - rep["totalOpenAmount"]) > 0.05:
            add(name, "aging_amount_mismatch", f"buckets {amounts:.2f} vs total {rep['totalOpenAmount']:.2f}")
        not_due = rep["buckets"][0]["amount"]
        if abs((rep["totalOpenAmount"] - not_due) - rep["totalOverdueAmount"]) > 0.05:
            add(name, "overdue_mismatch", "overdue is not total minus not-yet-due")

    fs = load("financial_statement.json")
    if fs is not None:
        gap = fs["balanceSheetTotal"] - fs["equity"] - fs["shortTermLiabilities"] - fs["longTermLiabilities"]
        if abs(gap) > 0.5:
            add("financial_statement.json", "balance_sheet_not_balanced",
                f"assets minus equity and liabilities is {gap:,.2f}")

    creditor = load("creditor_report.json")
    if creditor is not None and fs is not None and creditor["financialStatement"] != fs:
        add("creditor_report.json", "creditor_statement_differs", "embedded statement differs from financial_statement.json")

    fc = load("cashflow_forecast.json")
    if fc is not None:
        from datetime import date as _date
        dates = [_date.fromisoformat(r["date"]) for r in fc]
        if any((b - a).days != 1 for a, b in zip(dates, dates[1:])):
            add("cashflow_forecast.json", "forecast_dates_not_continuous", "gap or repeat in daily dates")

    slump = load("slump_warning.json")
    if slump is not None and slump["days"]:
        lowest = min(r["balance"] for r in slump["days"])
        if abs(lowest - slump["lowestBalance"]) > 0.01:
            add("slump_warning.json", "slump_lowest_mismatch", "lowestBalance is not the lowest listed day")

    return {"ok": not issues, "issues": issues, "files_checked": sorted(p.name for p in out.glob("*.json") if p.name in {
        "financial_statement.json", "accounts_receivable.json", "accounts_payable.json",
        "cashflow_forecast.json", "creditor_report.json", "slump_warning.json"})}
