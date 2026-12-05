"""Telling test scenarios that are broken on purpose apart from real ones."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from payloq_schemas.constants import BROKEN_ON_PURPOSE_IDS


def is_broken_on_purpose(input_json: dict[str, Any] | None) -> bool:
    """True when a scenario input says its data is broken on purpose."""
    if not isinstance(input_json, dict):
        return False
    meta = input_json.get("meta") if isinstance(input_json.get("meta"), dict) else {}
    if meta.get("broken_on_purpose") is True:
        return True
    options = input_json.get("options") if isinstance(input_json.get("options"), dict) else {}
    ids = {
        str(options.get("scenario_id") or "").strip().lower(),
        str(meta.get("scenario") or "").strip().lower(),
    }
    return bool(ids & BROKEN_ON_PURPOSE_IDS)


def scenario_is_broken_on_purpose(scenario_dir: Path) -> bool:
    """The same check for a scenario folder holding an ``input.json``."""
    try:
        data = json.loads((Path(scenario_dir) / "input.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return is_broken_on_purpose(data)
