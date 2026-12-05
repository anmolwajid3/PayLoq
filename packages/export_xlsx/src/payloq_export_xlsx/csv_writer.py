"""The scenario pack as CSV files, one per table (finer control of the data format)."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

from payloq_schemas.accounting import build_journal
from payloq_schemas.models import ScenarioPack

from payloq_export_xlsx.formats import csv_separator, fmt_date, fmt_month, fmt_number

CSV_FILES = (
    "monthly_reports.csv",
    "balance_history.csv",
    "open_invoices.csv",
    "projection.csv",
    "accounting_entries.csv",
)


def _flat(prefix: str, data: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in data.items():
        if isinstance(value, dict):
            out.update(_flat(f"{prefix}{key}.", value))
        else:
            out[f"{prefix}{key}"] = value
    return out


def _write(path: Path, header: list[str], rows: list[list[Any]], number_style: str) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle, delimiter=csv_separator(number_style))
        writer.writerow(header)
        for row in rows:
            writer.writerow([fmt_number(cell, number_style) for cell in row])


def write_scenario_csv(pack: ScenarioPack, out_dir: Path | str) -> list[Path]:
    """Write the tables as CSV in the pack's chosen number and date style."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    output = pack.input.options.output
    numbers, dates = output.number_style, output.date_style
    written: list[Path] = []

    months = [
        {
            "month": fmt_month(m.month, dates),
            **_flat("income_statement.", m.income_statement.model_dump()),
            **_flat("balance_sheet.", m.balance_sheet.model_dump()),
        }
        for m in pack.monthly_reports.months
    ]
    if months:
        header = list(months[0])
        path = out_dir / "monthly_reports.csv"
        _write(path, header, [[row[key] for key in header] for row in months], numbers)
        written.append(path)

    cash = pack.cash_and_invoices
    path = out_dir / "balance_history.csv"
    _write(
        path,
        ["week", "date", "balance"],
        [[p.week, fmt_date(p.date, dates), p.balance] for p in cash.balance_history],
        numbers,
    )
    written.append(path)

    path = out_dir / "open_invoices.csv"
    _write(
        path,
        [
            "id",
            "type",
            "counterparty",
            "description",
            "issue_date",
            "due_date",
            "amount_net_eur",
            "vat_eur",
            "amount_incl_vat",
            "status",
        ],
        [
            [
                inv.id,
                inv.type,
                inv.counterparty,
                inv.description,
                fmt_date(inv.issue_date, dates),
                fmt_date(inv.due_date, dates),
                inv.amount_net_eur,
                inv.vat_eur,
                inv.amount_incl_vat,
                inv.status,
            ]
            for inv in cash.open_invoices
        ],
        numbers,
    )
    written.append(path)

    path = out_dir / "projection.csv"
    _write(
        path,
        [
            "week",
            "week_end",
            "sales_inflow",
            "overdue_sales_inflow",
            "purchase_outflow",
            "projected_balance",
        ],
        [
            [
                w.week,
                fmt_date(w.week_end, dates),
                w.sales_inflow,
                w.overdue_sales_inflow,
                w.purchase_outflow,
                w.projected_balance,
            ]
            for w in cash.projection_from_open_invoices
        ],
        numbers,
    )
    written.append(path)

    if output.accounting_entries:
        journal = build_journal(pack.monthly_reports.months)
        path = out_dir / "accounting_entries.csv"
        _write(
            path,
            ["entry", "month", "description", "account", "account_name", "debit", "credit"],
            [
                [
                    entry["id"],
                    fmt_month(entry["month"], dates),
                    entry["description_en"],
                    line["account"],
                    line["account_name_en"],
                    line["debit"] or None,
                    line["credit"] or None,
                ]
                for entry in journal["entries"]
                for line in entry["lines"]
            ],
            numbers,
        )
        written.append(path)
    return written
