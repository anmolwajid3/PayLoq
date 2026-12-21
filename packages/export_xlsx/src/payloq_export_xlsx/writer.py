"""Write bilingual (FI/EN) Excel workbook matching example tab structure."""

from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook
from payloq_schemas.accounting import build_journal
from payloq_schemas.models import ScenarioPack
from payloq_export_xlsx.formats import fmt_date, fmt_month
from payloq_schemas.run_summary import (
    LEAVES_OUT_HEADING,
    LEAVES_OUT_LINES,
    REFERENCE_ONLY_LABEL,
    build_run_summary,
)


def write_scenario_xlsx(
    pack: ScenarioPack,
    path: Path | str,
) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    wb = Workbook()

    _scenario_sheet(wb.active, pack)
    _income_sheet(wb.create_sheet("Income statement"), pack)
    _balance_sheet(wb.create_sheet("Balance sheet"), pack)
    _history_sheet(wb.create_sheet("Balance history"), pack)
    _invoices_sheet(wb.create_sheet("Open invoices"), pack)
    _projection_sheet(wb.create_sheet("Projection"), pack)
    if pack.input.options.output.accounting_entries:
        _journal_sheet(wb.create_sheet("Accounting entries"), pack)
    _client_sheets(wb, pack)
    _assumptions_sheet(wb.create_sheet("Assumptions"), pack)

    wb.save(path)
    return path


def _scenario_sheet(ws, pack: ScenarioPack) -> None:
    ws.title = "Scenario"
    inp = pack.input
    rows = [
        ("Kenttä / Field", "FI", "EN / Value"),
        ("Kuvaus / Description", inp.scenario_description.fi, inp.scenario_description.en),
        ("Toimiala / Industry", inp.options.industry, inp.options.industry),
        ("Yrityksen koko / Company size", inp.options.company_size, inp.options.company_size),
        ("Kuukaudet / Months", inp.options.months, inp.options.months),
        ("Kieli / Language", inp.options.language, inp.options.language),
        ("Valuutta / Currency", inp.options.currency, inp.options.currency),
        ("Skenaario / Scenario", inp.options.scenario_id or "", inp.meta.scenario or ""),
        (
            "Kuukausiliikevaihto alussa / Monthly revenue start (EUR)",
            inp.parameters_from_language_model.monthly_revenue_start_eur,
            inp.parameters_from_language_model.monthly_revenue_start_eur,
        ),
        (
            "Kasvu / Growth",
            inp.parameters_from_language_model.monthly_revenue_growth,
            inp.parameters_from_language_model.monthly_revenue_growth,
        ),
        (
            "DSO (pv) / Days sales outstanding",
            inp.parameters_from_language_model.days_sales_outstanding,
            inp.parameters_from_language_model.days_sales_outstanding,
        ),
        (
            "DPO (pv) / Days payables outstanding",
            inp.parameters_from_language_model.days_payables_outstanding,
            inp.parameters_from_language_model.days_payables_outstanding,
        ),
        (
            f"Kassatavoite / {REFERENCE_ONLY_LABEL} (EUR)",
            inp.parameters_from_language_model.target_cash_at_end_eur,
            REFERENCE_ONLY_LABEL,
        ),
        (
            "Erityisinvestointi / Special investment (EUR)",
            inp.parameters_from_language_model.special_investment_eur,
            inp.parameters_from_language_model.special_investment_eur,
        ),
        (
            "Investointikuukausi / Special investment month (1-based)",
            inp.parameters_from_language_model.special_investment_month,
            inp.parameters_from_language_model.special_investment_month,
        ),
        (
            "Kausivaihtelu / Monthly revenue factors (Jan–Dec)",
            str(inp.parameters_from_language_model.monthly_revenue_factors or ""),
            str(inp.parameters_from_language_model.monthly_revenue_factors or ""),
        ),
        ("Huomiot / Notes", inp.parameters_from_language_model.notes or "", ""),
    ]
    for r in rows:
        ws.append(list(r))


def _income_sheet(ws, pack: ScenarioPack) -> None:
    headers = [
        "Kuukausi / Month",
        "Liikevaihto / Revenue",
        "Aineet ja palvelut / Materials and services",
        "Henkilöstökulut / Personnel costs",
        "Liiketoiminnan muut kulut / Other operating costs",
        "Poistot / Depreciation",
        "Liikevoitto / Operating profit",
        "Korkokulut / Interest expense",
        "Tulos ennen veroja / Profit before tax",
        "Tulovero / Income tax",
        "Tilikauden tulos / Net result",
    ]
    ws.append(headers)
    for m in pack.monthly_reports.months:
        is_ = m.income_statement
        ws.append(
            [
                fmt_month(m.month, pack.input.options.output.date_style),
                is_.revenue,
                is_.materials_and_services,
                is_.personnel_costs,
                is_.other_operating_costs,
                is_.depreciation,
                is_.operating_profit,
                is_.interest_expense,
                is_.profit_before_tax,
                is_.income_tax,
                is_.net_result,
            ]
        )


def _balance_sheet(ws, pack: ScenarioPack) -> None:
    headers = [
        "Kuukausi / Month",
        "Pysyvät vastaavat / Fixed assets",
        "Vaihto-omaisuus / Inventory",
        "Saamiset / Receivables",
        "Rahat / Cash",
        "Vastaavaa yhteensä / Total assets",
        "Oma pääoma / Equity",
        "Lainat / Loans",
        "Ostovelat / Payables",
        "Muut lyhytaikaiset velat / Other current liabilities",
        "Vastattavaa yhteensä / Total equity and liabilities",
    ]
    ws.append(headers)
    for m in pack.monthly_reports.months:
        a = m.balance_sheet.assets
        e = m.balance_sheet.equity_and_liabilities
        ws.append(
            [
                fmt_month(m.month, pack.input.options.output.date_style),
                a.fixed_assets,
                a.inventory,
                a.receivables,
                a.cash,
                a.total_assets,
                e.equity,
                e.loans,
                e.payables,
                e.other_current_liabilities,
                e.total_equity_and_liabilities,
            ]
        )


def _history_sheet(ws, pack: ScenarioPack) -> None:
    ws.append(["Viikko / Week", "Päivä / Date", "Saldo / Balance"])
    style = pack.input.options.output.date_style
    for p in pack.cash_and_invoices.balance_history:
        ws.append([p.week, fmt_date(p.date, style), p.balance])


def _invoices_sheet(ws, pack: ScenarioPack) -> None:
    ws.append(
        [
            "Tunnus / Id",
            "Tyyppi / Type",
            "Vastapuoli / Counterparty",
            "Kuvaus / Description",
            "Laskutuspäivä / Issue date",
            "Eräpäivä / Due date",
            "Netto / Amount net EUR",
            "ALV / VAT EUR",
            "Summa sis. ALV / Amount gross EUR",
            "Tila / Status",
        ]
    )
    style = pack.input.options.output.date_style
    for inv in pack.cash_and_invoices.open_invoices:
        ws.append(
            [
                inv.id,
                inv.type,
                inv.counterparty,
                inv.description,
                fmt_date(inv.issue_date, style),
                fmt_date(inv.due_date, style),
                inv.amount_net_eur,
                inv.vat_eur,
                inv.amount_incl_vat,
                inv.status,
            ]
        )


def _projection_sheet(ws, pack: ScenarioPack) -> None:
    ws.append(
        [
            "Viikko / Week",
            "Viikon loppu / Week end",
            "Myyntitulot / Sales inflow",
            "Erääntyneet myynnit / Overdue sales inflow (assumed, shown separately)",
            "Ostoimenot / Purchase outflow",
            "Ennustettu saldo / Projected balance",
        ]
    )
    style = pack.input.options.output.date_style
    for w in pack.cash_and_invoices.projection_from_open_invoices:
        ws.append(
            [
                w.week,
                fmt_date(w.week_end, style),
                w.sales_inflow,
                w.overdue_sales_inflow,
                w.purchase_outflow,
                w.projected_balance,
            ]
        )


def _journal_sheet(ws, pack: ScenarioPack) -> None:
    """Double-entry journal calculated from the monthly reports (one row per line)."""
    journal = build_journal(pack.monthly_reports.months)
    ws.append(
        [
            "Tosite / Entry",
            "Kuukausi / Month",
            "Selite / Description",
            "Tili / Account",
            "Tilin nimi / Account name",
            "Debet / Debit",
            "Kredit / Credit",
        ]
    )
    for entry in journal["entries"]:
        for line in entry["lines"]:
            ws.append(
                [
                    entry["id"],
                    fmt_month(entry["month"], pack.input.options.output.date_style),
                    f"{entry['description_fi']} / {entry['description_en']}",
                    line["account"],
                    f"{line['account_name_fi']} / {line['account_name_en']}",
                    line["debit"] or None,
                    line["credit"] or None,
                ]
            )


def _assumptions_sheet(ws, pack: ScenarioPack) -> None:
    """Work order F: list every value with source: assumed."""
    params = pack.input.parameters_from_language_model
    sources = dict(getattr(params, "field_sources", None) or {})
    ws.append(
        [
            "Kenttä / Field",
            "Arvo / Value",
            "Lähde / Source",
        ]
    )
    dump = params.model_dump()
    assumed_rows = 0
    for key, value in dump.items():
        if key == "field_sources":
            continue
        src = sources.get(key)
        if src != "assumed":
            # Nested cost shares may be assumed per-component
            if key == "cost_shares_of_revenue" and isinstance(value, dict):
                for sk, sv in value.items():
                    nested_src = sources.get(f"cost_shares_of_revenue.{sk}") or sources.get(key)
                    if nested_src == "assumed":
                        ws.append([f"cost_shares_of_revenue.{sk}", sv, "assumed"])
                        assumed_rows += 1
            continue
        ws.append([key, str(value), "assumed"])
        assumed_rows += 1
    if assumed_rows == 0:
        ws.append(["(none)", "", "stated"])
    summary = build_run_summary(pack)
    ws.append([])
    ws.append([LEAVES_OUT_HEADING, "", ""])
    for line in LEAVES_OUT_LINES:
        ws.append([line, "", ""])
    ws.append([])
    overdue = summary["overdue_sales"]
    ws.append([overdue["label"], overdue["amount_eur"], overdue["source"]])
    for item in summary["reference_only"]:
        ws.append([item["label"], item["value"], "reference only"])


def _client_sheets(wb, pack: ScenarioPack) -> None:
    """Client format (pilot): the same figures as the six JSON files, as sheets."""
    from payloq_generator.client_format import build_client_files

    files = build_client_files(pack)

    ws = wb.create_sheet("Client statement")
    ws.append(["Kenttä / Field", "Arvo / Value"])
    for key, value in files["financial_statement.json"].items():
        ws.append([key, value])

    ws = wb.create_sheet("Client aging")
    ws.append(["Erä / Bucket", "Myynti: kpl / Sales: count", "Myynti: EUR / Sales: EUR",
               "Osto: kpl / Purchases: count", "Osto: EUR / Purchases: EUR"])
    ar = files["accounts_receivable.json"]
    ap = files["accounts_payable.json"]
    for b_ar, b_ap in zip(ar["buckets"], ap["buckets"]):
        ws.append([b_ar["label"], b_ar["invoiceCount"], b_ar["amount"],
                   b_ap["invoiceCount"], b_ap["amount"]])
    ws.append(["Yhteensä / Total", ar["openInvoiceCount"], ar["totalOpenAmount"],
               ap["openInvoiceCount"], ap["totalOpenAmount"]])

    ws = wb.create_sheet("Client forecast")
    ws.append(["Päivä / Date", "Saldo / Balance EUR"])
    for row in files["cashflow_forecast.json"]:
        ws.append([row["date"], row["balance"]])
