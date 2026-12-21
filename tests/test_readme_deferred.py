"""A4 / A5 notes stay in the README."""

from __future__ import annotations

from pathlib import Path


def test_readme_has_deferred_sections() -> None:
    root = Path(__file__).resolve().parents[1]
    text = (root / "README.md").read_text(encoding="utf-8")
    assert "## Accounting entries and finer format controls" in text
    # Both optional items are built, so they are no longer listed as deferred.
    deferred = text.split("## Deferred", 1)[1]
    assert "Accounting entries" not in deferred.split("### Liquidity Lab server deploy")[0]
    assert "### Liquidity Lab server deploy (PL-10)" in text
    log = (root / "ERROR_LOG.md").read_text(encoding="utf-8")
    assert "## E-01" in log
    assert "## E-14" in log
    assert "## Cross-scenario (X-01)" in log
