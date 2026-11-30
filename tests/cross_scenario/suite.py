"""X-01 row discovery and the pass / fail / not implemented table.

E-01 … E-12 start as xfail labelled ``not implemented``. A later part replaces
the function in ``CHECKS`` with a hard assert. This module does not generate
packs: unimplemented checks return before any run work.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pytest
from _pytest.outcomes import XFailed

CHECK_IDS: tuple[str, ...] = tuple(f"E-{index:02d}" for index in range(1, 13))
SEEDS: tuple[int, ...] = (1, 2, 3, 42, 99)

Case = tuple[str, str, int]
CheckFn = Callable[[Case, str], None]


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def preset_ids(root: Path | None = None) -> list[str]:
    base = (root or repo_root()) / "scenarios"
    return sorted(
        path.name
        for path in base.iterdir()
        if path.is_dir() and (path / "input.json").is_file()
    )


def fixture_ids(root: Path | None = None) -> list[str]:
    base = (root or repo_root()) / "tests" / "harness" / "fixtures"
    found: list[str] = []
    for path in sorted(base.glob("*.json")):
        if path.name == "invoice_texts.json":
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        found.append(str(data["id"]))
    return found


def discover_rows(root: Path | None = None) -> list[Case]:
    """Every ready-made preset and every generator fixture, times the five seeds."""
    root = root or repo_root()
    rows: list[Case] = []
    for scenario in preset_ids(root):
        for seed in SEEDS:
            rows.append(("preset", scenario, seed))
    for scenario in fixture_ids(root):
        for seed in SEEDS:
            rows.append(("fixture", scenario, seed))
    return rows


def format_preamble(rows: list[Case]) -> str:
    n_seeds = len(SEEDS)
    n_scenarios = len(rows) // n_seeds if n_seeds else 0
    return (
        f"X-01 total rows: {len(rows)} "
        f"({n_scenarios} scenarios x {n_seeds} seeds)"
    )


def _not_implemented(case: Case, check_id: str) -> None:
    _ = case
    pytest.xfail(f"{check_id} not implemented")


# Later parts replace an entry with a real assert. Do not remove the xfail
# until that part lands.
CHECKS: dict[str, CheckFn] = {check_id: _not_implemented for check_id in CHECK_IDS}


@dataclass
class SuiteResult:
    rows: list[Case]
    cells: dict[tuple[Case, str], str]
    failures: list[str]

    def status(self, case: Case, check_id: str) -> str:
        return self.cells[(case, check_id)]


def evaluate_rows(
    rows: list[Case],
    *,
    checks: dict[str, CheckFn] | None = None,
) -> SuiteResult:
    registry = checks or CHECKS
    cells: dict[tuple[Case, str], str] = {}
    failures: list[str] = []
    for case in rows:
        for check_id in CHECK_IDS:
            fn = registry[check_id]
            try:
                fn(case, check_id)
            except XFailed:
                cells[(case, check_id)] = "not implemented"
            except AssertionError as exc:
                cells[(case, check_id)] = "fail"
                failures.append(f"{case[0]}:{case[1]}:{case[2]} {check_id}: {exc}")
            else:
                cells[(case, check_id)] = "pass"
    return SuiteResult(rows=rows, cells=cells, failures=failures)


def render_table(result: SuiteResult) -> str:
    header = ["kind", "scenario", "seed", *CHECK_IDS]
    lines = ["\t".join(header)]
    for case in result.rows:
        kind, scenario, seed = case
        values = [kind, scenario, str(seed)]
        values.extend(result.status(case, check_id) for check_id in CHECK_IDS)
        lines.append("\t".join(values))
    return "\n".join(lines)
