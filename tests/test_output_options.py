"""Finer control of the amount and format of the generated data (work order)."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest
from payloq_generator.pipeline import run_generation
from payloq_schemas.models import GeneratorInput, OutputOptions
from payloq_validate.checks import validate_pack

ROOT = Path(__file__).resolve().parents[1]
SCENARIOS = ("good", "weak", "cash_critical", "cash_turning_critical_later")


def _input(slug: str, **output: object) -> GeneratorInput:
    inp = GeneratorInput.model_validate_json(
        (ROOT / "scenarios" / slug / "input.json").read_text(encoding="utf-8")
    )
    inp.options.output = OutputOptions.model_validate(output)
    return inp


@pytest.mark.parametrize("slug", SCENARIOS)
@pytest.mark.parametrize(
    "output",
    [
        {"invoice_count": 10, "history_weeks": 8, "projection_weeks": 6},
        {"invoice_count": 60, "history_weeks": 104, "projection_weeks": 13},
    ],
)
def test_chosen_amounts_are_produced_and_pass_the_checks(
    tmp_path: Path, slug: str, output: dict
) -> None:
    outcome = run_generation(_input(slug, **output), tmp_path, seed=42)
    assert outcome.ok, [i.message for i in outcome.validation.issues if i.severity == "error"]
    cash = outcome.pack.cash_and_invoices
    assert len(cash.open_invoices) == output["invoice_count"]
    assert len(cash.balance_history) == output["history_weeks"]
    assert len(cash.projection_from_open_invoices) == output["projection_weeks"]


def test_defaults_are_unchanged(tmp_path: Path) -> None:
    outcome = run_generation(_input("good"), tmp_path, seed=42)
    cash = outcome.pack.cash_and_invoices
    assert 15 <= len(cash.open_invoices) <= 25
    assert len(cash.balance_history) == 26
    assert len(cash.projection_from_open_invoices) == 8
    assert (tmp_path / "accounting_entries.json").exists()
    assert list(tmp_path.glob("scenario*.xlsx"))
    assert not list(tmp_path.glob("*.csv"))


def test_a_wrong_count_is_caught(tmp_path: Path) -> None:
    outcome = run_generation(_input("good", invoice_count=12), tmp_path, seed=42)
    pack = outcome.pack.model_copy(deep=True)
    pack.input.options.output = OutputOptions(invoice_count=13)
    codes = {issue.code for issue in validate_pack(pack).issues}
    assert "invoice_count" in codes


def test_files_and_styles_follow_the_choice(tmp_path: Path) -> None:
    inp = _input(
        "good",
        csv=True,
        excel=False,
        accounting_entries=False,
        number_style="fi",
        date_style="fi",
    )
    outcome = run_generation(inp, tmp_path, seed=42)
    assert outcome.ok
    assert not list(tmp_path.glob("*.xlsx"))
    assert not (tmp_path / "accounting_entries.json").exists()
    assert not (tmp_path / "accounting_entries.csv").exists()
    with (tmp_path / "projection.csv").open(encoding="utf-8-sig") as handle:
        rows = list(csv.reader(handle, delimiter=";"))
    assert rows[0][:2] == ["week", "week_end"]
    week = rows[1]
    assert "." in week[1] and "-" not in week[1]  # 7.11.2026
    assert "," in week[-1] and "." not in week[-1]  # decimal comma

    english = run_generation(
        _input("good", csv=True, number_style="en", date_style="en"), tmp_path / "en", seed=42
    )
    assert english.ok
    with (tmp_path / "en" / "open_invoices.csv").open(encoding="utf-8-sig") as handle:
        rows = list(csv.reader(handle, delimiter=","))
    assert "/" in rows[1][4]
    assert (tmp_path / "en" / "accounting_entries.csv").exists()
