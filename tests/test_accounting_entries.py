"""Accounting entries: balanced, and tied to the income statement and balance sheet."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from openpyxl import load_workbook
from payloq_generator.engine import generate_pack, load_input, write_pack
from payloq_schemas.accounting import ACCOUNTS, build_journal, journal_problems
from payloq_schemas.constants import VAT_RATE_FI
from payloq_validate.checks import validate_pack
from payloq_validate.plain_text import plain_title

ROOT = Path(__file__).resolve().parents[1]
SCENARIOS = sorted(p.name for p in (ROOT / "scenarios").iterdir() if (p / "input.json").is_file())


@pytest.mark.parametrize("scenario", SCENARIOS)
@pytest.mark.parametrize("seed", [0, 42, 100])
def test_entries_tie_to_the_reports_for_every_scenario(scenario: str, seed: int) -> None:
    pack = generate_pack(load_input(ROOT / "scenarios" / scenario / "input.json"), seed=seed)
    months = pack.monthly_reports.months
    journal = build_journal(months)
    assert journal_problems(journal, months) == []
    for entry in journal["entries"]:
        debit = sum(line["debit"] for line in entry["lines"])
        credit = sum(line["credit"] for line in entry["lines"])
        assert round(debit - credit, 2) == 0, entry["id"]
        assert all(line["account"] in ACCOUNTS for line in entry["lines"])
    booked = {entry["month"] for entry in journal["entries"]}
    assert booked == {m.month for m in months}


def test_sales_carry_finnish_vat() -> None:
    pack = generate_pack(load_input(ROOT / "scenarios" / "good" / "input.json"), seed=1)
    month = pack.monthly_reports.months[3]
    sales = next(
        e
        for e in build_journal(pack.monthly_reports.months)["entries"]
        if e["month"] == month.month and e["kind"] == "sales"
    )
    lines = {line["account"]: line for line in sales["lines"]}
    revenue = round(month.income_statement.revenue, 2)
    assert lines["3000"]["credit"] == revenue
    assert lines["2939"]["credit"] == round(revenue * VAT_RATE_FI, 2)
    assert lines["1700"]["debit"] == round(lines["3000"]["credit"] + lines["2939"]["credit"], 2)


def test_a_change_in_the_reports_is_caught() -> None:
    pack = generate_pack(load_input(ROOT / "scenarios" / "good" / "input.json"), seed=1)
    journal = build_journal(pack.monthly_reports.months)
    broken = pack.model_copy(deep=True)
    broken.monthly_reports.months[5].income_statement.personnel_costs += 500.0
    problems = journal_problems(journal, broken.monthly_reports.months)
    assert any("5000" in p and broken.monthly_reports.months[5].month in p for p in problems)


def test_unbalanced_balance_sheet_fails_the_accounting_check() -> None:
    pack = generate_pack(load_input(ROOT / "scenarios" / "good" / "input.json"), seed=1)
    pack.monthly_reports.months[4].balance_sheet.assets.inventory += 1_000.0
    result = validate_pack(pack, check_fidelity=False)
    assert "accounting_entries" in {issue.code for issue in result.issues}
    en, fi = plain_title("accounting_entries")
    assert "accounting entries" in en and "Kirjaukset" in fi


def test_entries_are_written_as_json_and_an_excel_tab(tmp_path: Path) -> None:
    pack = generate_pack(load_input(ROOT / "scenarios" / "weak" / "input.json"), seed=3)
    write_pack(pack, tmp_path, seed=3)
    data = json.loads((tmp_path / "accounting_entries.json").read_text(encoding="utf-8"))
    assert data["entries"] and data["accounts"]
    workbook = load_workbook(tmp_path / "scenario.xlsx", read_only=True)
    try:
        sheet = workbook["Accounting entries"]
        rows = list(sheet.iter_rows(values_only=True))
    finally:
        workbook.close()
    assert rows[0][0].startswith("Tosite")
    assert len(rows) - 1 == sum(len(e["lines"]) for e in data["entries"])
