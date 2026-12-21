"""Client data format, stage 2: read-back checks, threshold option, run log."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from payloq_generator.client_format import check_client_files, write_client_files
from payloq_generator.engine import generate_pack, load_input, write_pack
from payloq_schemas.models import Options

ROOT = Path(__file__).resolve().parents[1]
SCENARIOS = ROOT / "scenarios"


@pytest.fixture(scope="module")
def pack():
    return generate_pack(load_input(SCENARIOS / "good" / "input.json"), seed=42)


def test_clean_run_passes_read_back_checks(pack, tmp_path: Path) -> None:
    result = write_client_files(pack, tmp_path)
    assert result["ok"] is True
    assert result["issues"] == []


def test_mismatched_creditor_statement_is_reported(pack, tmp_path: Path) -> None:
    write_client_files(pack, tmp_path)
    cr_path = tmp_path / "creditor_report.json"
    cr = json.loads(cr_path.read_text(encoding="utf-8"))
    cr["financialStatement"]["cash"] = cr["financialStatement"]["cash"] + 1000.0
    cr_path.write_text(json.dumps(cr), encoding="utf-8")
    result = check_client_files(tmp_path)
    assert result["ok"] is False
    assert any(i["check"] == "creditor_statement_differs" for i in result["issues"])


def test_tampered_aging_total_is_reported(pack, tmp_path: Path) -> None:
    write_client_files(pack, tmp_path)
    ar_path = tmp_path / "accounts_receivable.json"
    ar = json.loads(ar_path.read_text(encoding="utf-8"))
    ar["buckets"][0]["amount"] = ar["buckets"][0]["amount"] + 500.0
    ar_path.write_text(json.dumps(ar), encoding="utf-8")
    checks = {i["check"] for i in check_client_files(tmp_path)["issues"]}
    assert "aging_amount_mismatch" in checks


def test_threshold_option_defaults_to_none_and_is_accepted() -> None:
    base = dict(industry="x", company_size="small", months=12)
    assert Options(**base).warning_threshold_eur is None
    assert Options(**base, warning_threshold_eur=250000).warning_threshold_eur == 250000


def test_run_log_records_client_checks(pack, tmp_path: Path) -> None:
    write_pack(pack, tmp_path, write_xlsx=False)
    log = json.loads((tmp_path / "run_log.json").read_text(encoding="utf-8"))
    assert log["client_format_checks"]["ok"] is True
    assert (tmp_path / "creditor_report.json").exists()
