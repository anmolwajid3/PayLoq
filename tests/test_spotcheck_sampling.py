"""Same seed selects the same spot-check row ids. Answers are not part of the id."""

from __future__ import annotations

import csv
from pathlib import Path

from payloq_benchmark.spotcheck import (
    sample_spotcheck_rows,
    spotcheck_row_id,
    write_spotcheck_csv,
)


def _main(argv: list[str]) -> int:
    import importlib.util

    path = Path(__file__).resolve().parents[1] / "scripts" / "sample_spotcheck.py"
    spec = importlib.util.spec_from_file_location("sample_spotcheck", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.main(argv)


def _rows(answer: str) -> list[dict[str, str]]:
    found: list[dict[str, str]] = []
    for model in ("model-a", "model-b", "model-c"):
        for scenario in ("good", "weak", "cash_critical"):
            found.append(
                {
                    "model": model,
                    "scenario_id": scenario,
                    "question": "Why does cash change?",
                    "model_answer": answer,
                    "interpretation_score": "0.5",
                    "fi_quality_score": "0.5",
                    "judge_score": "",
                }
            )
    return found


def test_same_seed_same_ids_and_answers_do_not_matter() -> None:
    first = sample_spotcheck_rows(_rows("alpha"), seed=42, every=3)
    second = sample_spotcheck_rows(_rows("beta — different answer"), seed=42, every=3)
    ids_first = [spotcheck_row_id(row) for row in first]
    ids_second = [spotcheck_row_id(row) for row in second]
    assert ids_first == ids_second
    assert ids_first
    again = sample_spotcheck_rows(list(reversed(_rows("alpha"))), seed=42, every=3)
    assert sorted(spotcheck_row_id(row) for row in again) == sorted(ids_first)


def test_sample_script_leaves_human_fields_empty(tmp_path: Path) -> None:
    source = tmp_path / "spotcheck.csv"
    write_spotcheck_csv(source, _rows("alpha"), batch_id="batch")
    with source.open(encoding="utf-8", newline="") as handle:
        raw = list(csv.DictReader(handle))
    raw[0]["reviewer_notes"] = "should be dropped"
    raw[0]["reviewed_by"] = "someone"
    with source.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(raw[0].keys()))
        writer.writeheader()
        writer.writerows(raw)

    out = tmp_path / "sample.csv"
    code = _main(
        [
            str(source),
            "--seed",
            "42",
            "--every",
            "1",
            "--out",
            str(out),
            "--batch-id",
            "batch",
        ]
    )
    assert code == 0
    with out.open(encoding="utf-8", newline="") as handle:
        picked = list(csv.DictReader(handle))
    assert picked
    for row in picked:
        assert row["reviewer_factual_0_1"] == ""
        assert row["reviewer_understandable_0_1"] == ""
        assert row["reviewer_no_invented_causes_0_1"] == ""
        assert row["reviewer_fi_quality_0_1"] == ""
        assert row["reviewer_notes"] == ""
        assert row["reviewed_by"] == ""
        assert row["reviewed_at"] == ""
        assert row["model_answer"] == "alpha"
