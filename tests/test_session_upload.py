"""PL-56 session-only company upload helpers + API smoke."""

from __future__ import annotations

import io
import json

from openpyxl import Workbook

from payloq_api.services import session_upload as su


def test_parse_csv_and_clear():
    su.clear_session("tester")
    csv_bytes = b"week,balance\n1,1000\n2,900\n"
    sess = su.upsert_uploads(
        "tester",
        [("cash.csv", csv_bytes)],
        ttl_s=60,
    )
    assert sess.filenames == ["cash.csv"]
    assert "cash.csv" in sess.figures["tables"]
    pub = su.session_public(sess)
    assert pub["ttl_remaining_s"] > 0
    assert su.clear_session("tester") is True
    assert su.get_session("tester") is None


def test_parse_xlsx_and_json_pack_like():
    su.clear_session("xlsx-user")
    wb = Workbook()
    ws = wb.active
    ws.title = "History"
    ws.append(["date", "balance"])
    ws.append(["2024-01-01", 50000])
    buf = io.BytesIO()
    wb.save(buf)
    xlsx = buf.getvalue()

    cash = {
        "open_invoices": [{"id": 1}, {"id": 2}],
        "balance_history": [{"week": 1}, {"week": 2}, {"week": 3}],
    }
    sess = su.upsert_uploads(
        "xlsx-user",
        [
            ("scenario.xlsx", xlsx),
            ("cash_and_invoices.json", json.dumps(cash).encode()),
        ],
        ttl_s=120,
    )
    assert "scenario.xlsx" in sess.filenames
    assert sess.figures["summary"]["open_invoice_count"] == 2
    assert "open_invoices" not in sess.figures["summary"]
    assert sess.figures["summary"]["balance_history_points"] == 3
    su.clear_session("xlsx-user")


def test_key_figures_give_totals_and_the_projection_shape() -> None:
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    cash = json.loads((root / "scenarios" / "good" / "cash_and_invoices.json").read_text())
    key = su.key_cash_figures(cash)
    sales = [i["amount_incl_vat"] for i in cash["open_invoices"] if i["type"] == "sales"]
    buys = [i["amount_incl_vat"] for i in cash["open_invoices"] if i["type"] == "purchase"]
    assert key["open_sales_invoices_total_eur"] == sum(sales)
    assert key["open_purchase_invoices_total_eur"] == sum(buys)
    assert key["open_sales_invoices_count"] == len(sales)
    lowest = min(cash["balance_history"], key=lambda r: r["balance"])
    assert key["cash_balance_lowest"] == {"date": lowest["date"], "eur": lowest["balance"]}
    assert key["projection_goes_negative"] is False
    assert su.key_cash_figures(None) == {}


def test_pack_files_are_recognised_by_contents_as_well_as_name() -> None:
    cash = {"balance_history": [{"date": "2026-01-03", "balance": 10}], "open_invoices": []}
    assert su.pack_part_for("cash_and_invoices.json", cash) == "cash_and_invoices"
    assert su.pack_part_for("30b948c5-cash_and_invoices.json", cash) == "cash_and_invoices"
    assert su.pack_part_for("good_cash.json", cash) == "cash_and_invoices"
    assert su.pack_part_for("x.json", {"meta": {"dataset": "monthly_reports"}}) == "monthly_reports"
    assert su.pack_part_for("report.json", {"months": []}) == "monthly_reports"
    assert su.pack_part_for("params.json", {"parameters_from_language_model": {}}) == "input"
    assert su.pack_part_for("other.json", {"rows": []}) is None

    sess = su.upsert_uploads("renamed", [("good_cash.json", json.dumps(cash).encode())], ttl_s=60)
    assert sess.figures["summary"]["key_figures"]["cash_balance_latest"]["eur"] == 10
    su.clear_session("renamed")


def test_key_figures_list_the_largest_weekly_changes() -> None:
    cash = {
        "balance_history": [
            {"date": "2026-08-22", "balance": 321697},
            {"date": "2026-08-29", "balance": 310019},
            {"date": "2026-09-05", "balance": 312091},
            {"date": "2026-10-17", "balance": 334315},
            {"date": "2026-10-24", "balance": 323254},
        ]
    }
    key = su.key_cash_figures(cash)
    top = key["largest_weekly_cash_drops"][0]
    assert top == {
        "from_date": "2026-08-22",
        "to_date": "2026-08-29",
        "from_eur": 321697,
        "to_eur": 310019,
        "change_eur": -11678,
    }
    assert key["largest_weekly_cash_drops"][1]["change_eur"] == -11061
    assert key["largest_weekly_cash_rises"][0]["change_eur"] == 22224
    assert key["cash_change_over_history"]["change_eur"] == 1557
