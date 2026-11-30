"""X-01 skeleton. Prints the row count before the checks, then the table."""

from __future__ import annotations

import pytest

import cross_scenario.checks_b  # noqa: F401 — registers E-01…E-07
import cross_scenario.checks_c  # noqa: F401 — registers E-08…E-12
from cross_scenario.suite import (
    CHECK_IDS,
    SEEDS,
    discover_rows,
    evaluate_rows,
    fixture_ids,
    format_preamble,
    preset_ids,
    render_table,
    repo_root,
)


def _write(request: pytest.FixtureRequest, text: str) -> None:
    reporter = request.config.pluginmanager.getplugin("terminalreporter")
    if reporter is not None:
        for line in text.splitlines():
            reporter.write_line(line)
    else:
        print(text)


def test_x01_table(request: pytest.FixtureRequest) -> None:
    root = repo_root()
    rows = discover_rows(root)
    preamble = format_preamble(rows)
    _write(request, preamble)
    result = evaluate_rows(rows)
    _write(request, render_table(result))

    n_scenarios = len(preset_ids(root)) + len(fixture_ids(root))
    assert len(rows) == n_scenarios * len(SEEDS)
    assert preamble.startswith("X-01 total rows:")
    assert f"{n_scenarios} scenarios x {len(SEEDS)} seeds" in preamble
    assert set(SEEDS) == {1, 2, 3, 42, 99}
    assert result.failures == []
    implemented = {f"E-{index:02d}" for index in range(1, 13)}
    for (case, check_id), status in result.cells.items():
        if check_id in implemented:
            assert status == "pass", f"{case} {check_id} is {status}"
        else:
            assert status == "not implemented", f"{case} {check_id} is {status}"
    table = render_table(result)
    assert table.splitlines()[0].split("\t") == ["kind", "scenario", "seed", *CHECK_IDS]


def test_x01_failing_check_fails_the_suite() -> None:
    rows = discover_rows(repo_root())[:1]

    def boom(case: tuple[str, str, int], check_id: str) -> None:
        _ = case
        if check_id == "E-01":
            raise AssertionError("broken")
        pytest.xfail(f"{check_id} not implemented")

    result = evaluate_rows(rows, checks={check_id: boom for check_id in CHECK_IDS})
    assert result.failures
    assert result.status(rows[0], "E-01") == "fail"
    assert result.status(rows[0], "E-02") == "not implemented"
