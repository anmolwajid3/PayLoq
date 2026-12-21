"""Client format, stage 3: the Excel export shows the client figures as sheets."""

from __future__ import annotations

from pathlib import Path

from openpyxl import load_workbook

from payloq_export_xlsx.writer import write_scenario_xlsx
from payloq_generator.client_format import build_client_files
from payloq_generator.engine import generate_pack, load_input

ROOT = Path(__file__).resolve().parents[1]


def test_excel_has_client_sheets_matching_json(tmp_path: Path) -> None:
    pack = generate_pack(load_input(ROOT / "scenarios" / "good" / "input.json"), seed=42)
    out = tmp_path / "scenario.xlsx"
    write_scenario_xlsx(pack, out)
    wb = load_workbook(out, read_only=True)
    names = wb.sheetnames
    assert {"Client statement", "Client aging", "Client forecast"} <= set(names)

    files = build_client_files(pack)
    aging = list(wb["Client aging"].iter_rows(values_only=True))
    total_row = aging[-1]
    assert total_row[0].startswith("Yhteensä")
    assert round(total_row[2], 2) == round(files["accounts_receivable.json"]["totalOpenAmount"], 2)
    assert round(total_row[4], 2) == round(files["accounts_payable.json"]["totalOpenAmount"], 2)

    forecast = list(wb["Client forecast"].iter_rows(values_only=True))[1:]
    assert len(forecast) == len(files["cashflow_forecast.json"])
