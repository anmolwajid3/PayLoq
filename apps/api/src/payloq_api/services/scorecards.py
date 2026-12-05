"""Read the scorecard board the Scorecards tab displays.

Rows live in ``<artifact_dir>/scorecards/board.json`` when a race has written
them. An empty store still returns the race list and an empty ranked set.
This module does not call a model or read an API key into the payload.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from payloq_benchmark.costs import load_settings as load_cost_settings
from payloq_benchmark.costs import row_cost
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


def load_board(artifact_dir: Path) -> dict[str, Any]:
    path = board_path(artifact_dir)
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return raw if isinstance(raw, dict) else {}


def scorecard_payload(artifact_dir: Path) -> dict[str, Any]:
    rows, store_error = load_rows(artifact_dir)
    from payloq_api.services.race import read_fingpt_verified

    view = build_scorecard_view(rows, fingpt_verified=read_fingpt_verified(artifact_dir))
    toggle = snapshot()
    from payloq_api.services.judge_config import public_judge
    from payloq_api.services.race import job_snapshot
    from payloq_api.services.spotcheck import review_snapshot
    from payloq_benchmark.ranking import best_by_scenario

    review = review_snapshot(artifact_dir)
    judge = public_judge(artifact_dir, [item["text"] for item in review["preferences"]])
    board = load_board(artifact_dir)
    cells = board.get("by_scenario") if isinstance(board.get("by_scenario"), list) else []
    view["judge_toggle"] = toggle
    view["judge"]["name"] = judge["judge_name"]
    view["judge"]["wire_model"] = judge["judge_wire"]
    view["judge"]["label"] = judge["judge_label"]
    view["judge"]["live"] = bool(toggle["enabled"])
    view["judge"]["provider"] = "openrouter"
    view["store_error"] = store_error
    view["race_job"] = job_snapshot(artifact_dir)
    view["ranking_advisory"] = True
    view["by_scenario"] = best_by_scenario(cells)
    view["judge_catalog"] = judge["judge_catalog"]
    view["judge_prompt"] = judge["judge_prompt"]
    view["judge_prompt_custom"] = judge["judge_prompt_custom"]
    view["include_preferences"] = judge["include_preferences"]
    view["preferences"] = review["preferences"]
    view["review_status"] = review["review_status"]
    costs = load_cost_settings(artifact_dir)
    for group in ("top", "others", "provisional"):
        for card in view.get(group) or []:
            if isinstance(card, dict):
                card["cost"] = row_cost(card, costs)
    view["cost_settings"] = costs.as_dict()
    masked = mask_secrets(json.dumps(view, ensure_ascii=False))
    parsed = json.loads(masked)
    if not isinstance(parsed, dict):
        raise TypeError("scorecard payload was not an object")
    return parsed
