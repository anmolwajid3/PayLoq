"""Every run lists every check with pass or fail, in plain words."""

from __future__ import annotations

from pathlib import Path

from payloq_generator.pipeline import run_generation
from payloq_schemas.models import GeneratorInput, OutputOptions
from payloq_validate.checklist import CHECKLIST, build_checklist
from payloq_validate.checks import ValidationIssue

ROOT = Path(__file__).resolve().parents[1]


def _run(tmp_path: Path, slug: str, **output: object) -> dict:
    inp = GeneratorInput.model_validate_json(
        (ROOT / "scenarios" / slug / "input.json").read_text(encoding="utf-8")
    )
    inp.options.output = OutputOptions.model_validate(output)
    return run_generation(inp, tmp_path, seed=42).validation.as_dict()


def test_a_passing_run_lists_every_check(tmp_path: Path) -> None:
    validation = _run(tmp_path, "good")
    rows = validation["checklist"]
    assert [row["rule_id"] for row in rows] == [rule for rule, _en, _fi in CHECKLIST]
    assert all(row["title_en"] and row["title_fi"] for row in rows)
    assert not [row for row in rows if row["status"] == "fail"]


def test_checks_that_do_not_apply_are_marked(tmp_path: Path) -> None:
    rows = {
        r["rule_id"]: r["status"]
        for r in _run(tmp_path, "good", accounting_entries=False)["checklist"]
    }
    assert rows["ACC-01"] == "skipped"


def test_the_broken_test_case_shows_the_failed_check(tmp_path: Path) -> None:
    rows = {
        r["rule_id"]: r["status"] for r in _run(tmp_path, "invoices_out_of_balance")["checklist"]
    }
    assert rows["VR-05"] == "fail"
    assert rows["VR-02"] == "pass"


def test_a_note_is_not_a_problem() -> None:
    issues = [
        ValidationIssue(code="x", message="m", severity="info", rule_id="VR-22"),
        ValidationIssue(code="y", message="m", severity="warning", rule_id="VR-21"),
    ]
    rows = {r["rule_id"]: r["status"] for r in build_checklist(issues, set())}
    assert rows["VR-22"] == "pass"
    assert rows["VR-21"] == "warning"
