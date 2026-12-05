"""Runs whose checks fail on purpose (test scenarios), told apart from real failures.

The generator writes ``test_only_broken: true`` into the run's ``run_log.json`` when a
scenario is broken on purpose. Screens and PDFs then say the checks caught the break
as intended instead of showing an error, and internal test markers stay out of text
meant for people.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

# Internal markers such as "TEST_ONLY_BROKEN:" or "TEST_ONLY_BROKEN —" in notes.
_MARKER = re.compile(r"\bTEST_ONLY_[A-Z0-9_]+\b\s*[:;,—–-]?\s*")
# Rule ids such as "VR-05" or "(VR-05)" mean nothing to people reading a run.
_RULE_ID = re.compile(r"\s*\(?\bVR-\d+\b\)?")


def strip_internal_markers(value: Any) -> Any:
    """The same value with internal test markers removed from every string in it."""
    if isinstance(value, str):
        return _RULE_ID.sub("", _MARKER.sub("", value)).strip()
    if isinstance(value, list):
        return [strip_internal_markers(item) for item in value]
    if isinstance(value, dict):
        return {key: strip_internal_markers(item) for key, item in value.items()}
    return value


def _run_log(artifact_dir: str | Path | None) -> dict[str, Any]:
    if not artifact_dir:
        return {}
    path = Path(artifact_dir) / "run_log.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def intended_failure(
    artifact_dir: str | Path | None, validation_json: dict[str, Any] | None
) -> dict[str, Any] | None:
    """What the checks caught on a run broken on purpose; None for every other run."""
    if not _run_log(artifact_dir).get("test_only_broken"):
        return None
    issues = (validation_json or {}).get("issues") or []
    codes = [
        str(issue.get("code"))
        for issue in issues
        if isinstance(issue, dict) and issue.get("severity") == "error" and issue.get("code")
    ]
    return {
        "codes": codes,
        "en": (
            "This test scenario is broken on purpose. The checks caught the break, "
            "as intended."
        ),
        "fi": (
            "Tämä testiskenaario on rikottu tarkoituksella. Tarkistukset havaitsivat "
            "virheen, kuten pitääkin."
        ),
    }
