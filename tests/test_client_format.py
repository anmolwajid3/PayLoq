"""Client data format (pilot): structure and arithmetic of the six generated files.

The expected structure below is written from the client's sample layout
(key names and value types only). No client values are stored in the repo.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pytest

from payloq_generator.client_format import build_client_files, write_client_files
from payloq_generator.engine import generate_pack, load_input

ROOT = Path(__file__).resolve().parents[1]
SCENARIOS = ROOT / "scenarios"

AGING_LABELS = ["Ei erääntynyt", "1-30", "31-60", "61-90", "yli 90"]
AGING_KEYS = {"openInvoiceCount", "totalOpenAmount", "totalOverdueAmount", "buckets"}
FS_KEYS = {
    "reportingMonthSource", "reportingMonthEnd", "fiscalYearStart", "comparisonPeriodEnd",
    "revenue", "comparisonRevenue", "operatingResult", "comparisonOperatingResult",
    "equity", "balanceSheetTotal", "cash", "shortTermLiabilities", "longTermLiabilities",
}


@pytest.fixture(scope="module")
def pack():
    inp = load_input(SCENARIOS / "good" / "input.json")
    return generate_pack(inp, seed=42)


def test_six_files_without_threshold(pack) -> None:
    files = build_client_files(pack)
    assert set(files) == {
        "financial_statement.json",
        "accounts_receivable.json",
        "accounts_payable.json",
        "cashflow_forecast.json",
        "creditor_report.json",
    }


def test_slump_file_only_with_threshold(pack) -> None:
    files = build_client_files(pack, warning_threshold_eur=300_000.0)
    assert "slump_warning.json" in files
    slump = files["slump_warning.json"]
    assert set(slump) == {"lowestBalance", "lowestBalanceDate", "slumpStart", "slumpEnd", "days"}
    assert all(set(day) == {"date", "balance"} for day in slump["days"])


def test_aging_structure_and_arithmetic(pack) -> None:
    files = build_client_files(pack)
    for name in ("accounts_receivable.json", "accounts_payable.json"):
        rep = files[name]
        assert set(rep) == AGING_KEYS
        assert [b["label"] for b in rep["buckets"]] == AGING_LABELS
        assert sum(b["invoiceCount"] for b in rep["buckets"]) == rep["openInvoiceCount"]
        assert round(sum(b["amount"] for b in rep["buckets"]), 2) == rep["totalOpenAmount"]
        not_due = rep["buckets"][0]["amount"]
        assert round(rep["totalOpenAmount"] - not_due, 2) == rep["totalOverdueAmount"]


def test_aging_totals_match_open_invoices(pack) -> None:
    files = build_client_files(pack)
    invoices = pack.cash_and_invoices.open_invoices
    sales = sum(i.amount_incl_vat for i in invoices if i.type == "sales")
    purchases = sum(i.amount_incl_vat for i in invoices if i.type == "purchase")
    assert round(files["accounts_receivable.json"]["totalOpenAmount"], 2) == round(sales, 2)
    assert round(files["accounts_payable.json"]["totalOpenAmount"], 2) == round(purchases, 2)


def test_financial_statement_structure_and_balance(pack) -> None:
    fs = build_client_files(pack)["financial_statement.json"]
    assert set(fs) == FS_KEYS
    assert all(isinstance(fs[k], float) for k in ("revenue", "operatingResult", "equity",
                                                  "balanceSheetTotal", "cash",
                                                  "shortTermLiabilities", "longTermLiabilities"))
    # Equity in the generated pack includes the year's profit, so the sheet balances.
    assert abs(fs["balanceSheetTotal"] - fs["equity"] - fs["shortTermLiabilities"]
               - fs["longTermLiabilities"]) < 0.5


def test_revenue_is_year_to_date_sum(pack) -> None:
    fs = build_client_files(pack)["financial_statement.json"]
    year = fs["fiscalYearStart"][:4]
    expected = sum(m.income_statement.revenue for m in pack.monthly_reports.months
                   if m.month.startswith(year))
    assert abs(fs["revenue"] - round(expected, 2)) < 0.01


def test_daily_forecast_is_continuous_from_as_of(pack) -> None:
    rows = build_client_files(pack)["cashflow_forecast.json"]
    as_of = dt.date.fromisoformat(pack.cash_and_invoices.meta.as_of)
    dates = [dt.date.fromisoformat(r["date"]) for r in rows]
    assert dates[0] == as_of + dt.timedelta(days=1)
    assert all((b - a).days == 1 for a, b in zip(dates, dates[1:]))
    last_week_end = dt.date.fromisoformat(pack.cash_and_invoices.projection_from_open_invoices[-1].week_end)
    assert dates[-1] == last_week_end


def test_write_client_files_writes_expected_names(pack, tmp_path: Path) -> None:
    result = write_client_files(pack, tmp_path)
    assert "creditor_report.json" in result["files_checked"]
    for name in result["files_checked"]:
        json.loads((tmp_path / name).read_text(encoding="utf-8"))
