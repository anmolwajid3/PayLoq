"""Read the scorecard board the Scorecards tab displays.

Rows live in ``<artifact_dir>/scorecards/board.json`` when a race has written
them. An empty store still returns the race list and an empty ranked set.
This module does not call a model or read an API key into the payload.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from payloq_benchmark.ranking import build_scorecard_view
from payloq_llm.cloud_anthropic import mask_secrets

from payloq_api.services.judge_toggle import snapshot


def board_path(artifact_dir: Path) -> Path:
    return Path(artifact_dir) / "scorecards" / "board.json"


def load_rows(artifact_dir: Path) -> tuple[list[dict[str, Any]], str | None]:
    path = board_path(artifact_dir)
    if not path.is_file():
        return [], None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return [], "scorecard store could not be read"
    if isinstance(raw, dict):
        rows = raw.get("rows")
        if rows is None:
            rows = raw.get("by_model")
    elif isinstance(raw, list):
        rows = raw
    else:
        return [], "scorecard store could not be read"
    if not isinstance(rows, list):
        return [], "scorecard store could not be read"
    return [row for row in rows if isinstance(row, dict)], None


def scorecard_payload(artifact_dir: Path) -> dict[str, Any]:
    rows, store_error = load_rows(artifact_dir)
    view = build_scorecard_view(rows)
    toggle = snapshot()
    from payloq_api.services.race import job_snapshot

    view["judge_toggle"] = toggle
    view["judge"]["live"] = bool(toggle["enabled"])
    view["store_error"] = store_error
    view["race_job"] = job_snapshot(artifact_dir)
    masked = mask_secrets(json.dumps(view, ensure_ascii=False))
    parsed = json.loads(masked)
    if not isinstance(parsed, dict):
        raise TypeError("scorecard payload was not an object")
    return parsed
