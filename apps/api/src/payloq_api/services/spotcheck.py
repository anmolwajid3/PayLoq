"""Spot-check sheet for signed-in reviewers.

Rows are the fixed scenario grid plus a seeded random sample. Judge and
automatic scores are stored beside the sheet and omitted from the response
until submit. Submit recalculates agreement and status. It never writes a
model score.
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from payloq_benchmark.ranking import (
    AGREEMENT_THRESHOLD,
    JUDGE_NAME,
    JUDGE_WIRE,
    STATUS_BELOW,
    STATUS_RANKED,
)
from payloq_benchmark.spotcheck_review import (
    _HIDDEN_OVERLAY_KEYS,
    DECISIONS,
    FIXED_SEEDS,
    RANDOM_PER_MODEL,
    RANDOM_SAMPLE_SEED,
    VERDICTS,
    agreements_by_model,
    apply_hidden,
    apply_verdicts,
    build_catalog,
    decision_pending,
    project_row,
    ready_made_scenario_ids,
    spotcheck_models,
    status_from_agreement,
    strip_hidden_scores,
)
from payloq_llm.cloud_anthropic import mask_secrets

from payloq_api.services.judge_toggle import snapshot
from payloq_api.services.scorecards import board_path, load_rows

logger = logging.getLogger("payloq.spotcheck")

_SCORE_KEYS = (
    "composite",
    "composite_score",
    "latency_ms",
    "avg_latency_ms",
    "parameter_score",
    "avg_parameter",
    "reading_score",
    "avg_reading",
    "mom_score",
    "avg_mom",
    "interpretation_score",
    "avg_interpretation",
    "judge_score",
    "avg_judge",
    "auto_score",
    "fi_quality_score",
    "resource_use",
    "resource",
)


class SpotcheckError(ValueError):
    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


def state_path(artifact_dir: Path) -> Path:
    return Path(artifact_dir) / "scorecards" / "spotcheck_state.json"


def hidden_path(artifact_dir: Path) -> Path:
    return Path(artifact_dir) / "scorecards" / "spotcheck_hidden.json"


def merge_hidden_answers(artifact_dir: Path, updates: dict[str, dict[str, Any]]) -> None:
    """Write answer text into the store the Spot-check tab already reads.

    Rows for other models stay. A new value replaces only the key it carries,
    so a later race does not wipe a judge field it did not measure.
    """
    if not updates:
        return
    hidden = _load_hidden(artifact_dir)
    for row_id, extra in updates.items():
        if not row_id or not isinstance(extra, dict):
            continue
        current = dict(hidden.get(row_id) or {})
        for key, value in extra.items():
            if key not in _HIDDEN_OVERLAY_KEYS or value is None:
                continue
            if isinstance(value, str) and not value.strip():
                continue
            current[key] = value
        if current:
            hidden[row_id] = current
    if not hidden:
        return
    _write_json(hidden_path(artifact_dir), {"rows": hidden})


def spotcheck_payload(artifact_dir: Path, repo_root: Path) -> dict[str, Any]:
    return _payload(artifact_dir, repo_root, reveal=None)


def submit_spotcheck(
    artifact_dir: Path,
    repo_root: Path,
    *,
    reviewer: str,
    verdicts: list[dict[str, str]],
) -> dict[str, Any]:
    name = _require_reviewer(reviewer)
    catalog = build_catalog(repo_root)
    incoming = _verdict_map(verdicts, catalog)
    state = _load_state(artifact_dir)
    when = _now()
    state["submitted"] = True
    state["reviewer"] = name
    state["submitted_at"] = when
    state["verdicts"] = incoming
    audit = list(state.get("audit") or [])
    for row in catalog:
        audit.append(
            {
                "reviewer": name,
                "date": when,
                "row_id": row["row_id"],
                "verdict": incoming[row["row_id"]],
            }
        )
    state["audit"] = audit
    _write_json(state_path(artifact_dir), state)
    rows = _rows(artifact_dir, repo_root, state)
    _sync_board(artifact_dir, rows, state)
    logger.info("spot-check submit reviewer=%s at=%s rows=%s", name, when, len(catalog))
    return _payload(artifact_dir, repo_root, reveal=True, state=state, rows=rows)


def record_decision(
    artifact_dir: Path,
    repo_root: Path,
    *,
    reviewer: str,
    model: str,
    choice: str,
) -> dict[str, Any]:
    name = _require_reviewer(reviewer)
    if choice not in DECISIONS:
        raise SpotcheckError("Choice must be withhold or change judge.")
    if model not in set(spotcheck_models()):
        raise SpotcheckError("Unknown model.")
    state = _load_state(artifact_dir)
    if not state.get("submitted"):
        raise SpotcheckError("Submit the spot-check first.")
    rows = _rows(artifact_dir, repo_root, state)
    view = _model_view(rows, list(state.get("decisions") or []))
    current = next((item for item in view if item["model"] == model), None)
    if current is None:
        raise SpotcheckError("Unknown model.")
    if current["status"] != STATUS_BELOW or current["decision"] is not None:
        raise SpotcheckError("This model is not waiting on a below-threshold decision.")
    when = _now()
    decision = {"choice": choice, "reviewer": name, "date": when, "model": model}
    decisions = list(state.get("decisions") or [])
    decisions.append(decision)
    state["decisions"] = decisions
    _write_json(state_path(artifact_dir), state)
    rows = _rows(artifact_dir, repo_root, state)
    _sync_board(artifact_dir, rows, state)
    logger.info(
        "spot-check decision model=%s choice=%s reviewer=%s at=%s",
        model,
        choice,
        name,
        when,
    )
    return _payload(artifact_dir, repo_root, reveal=True, state=state, rows=rows)


def _payload(
    artifact_dir: Path,
    repo_root: Path,
    *,
    reveal: bool | None,
    state: dict[str, Any] | None = None,
    rows: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    stored = state if state is not None else _load_state(artifact_dir)
    material = rows if rows is not None else _rows(artifact_dir, repo_root, stored)
    submitted = bool(stored.get("submitted"))
    show_scores = submitted if reveal is None else reveal
    public_rows = [project_row(row, reveal=show_scores) for row in material]
    toggle = snapshot()
    payload: dict[str, Any] = {
        "submitted": submitted,
        "reviewer": stored.get("reviewer"),
        "submitted_at": stored.get("submitted_at"),
        "random_seed": RANDOM_SAMPLE_SEED,
        "fixed_seeds": list(FIXED_SEEDS),
        "random_per_model": RANDOM_PER_MODEL,
        "agreement_threshold": AGREEMENT_THRESHOLD,
        "ready_made_scenarios": ready_made_scenario_ids(repo_root),
        "judge": {
            "name": JUDGE_NAME,
            "wire_model": JUDGE_WIRE,
            "provider": "openrouter",
            "live": bool(toggle["enabled"]),
        },
        "judge_toggle": toggle,
        "rows": public_rows,
        "models": _model_view(material, list(stored.get("decisions") or [])),
        "audit": list(stored.get("audit") or []),
        "decisions": list(stored.get("decisions") or []),
    }
    if not show_scores:
        payload = strip_hidden_scores(payload)
    return _mask(payload)


def _rows(artifact_dir: Path, repo_root: Path, state: dict[str, Any]) -> list[dict[str, Any]]:
    catalog = apply_hidden(build_catalog(repo_root), _load_hidden(artifact_dir))
    verdicts = state.get("verdicts") or {}
    if not isinstance(verdicts, dict):
        verdicts = {}
    return apply_verdicts(catalog, {str(key): str(value) for key, value in verdicts.items()})


def _model_view(
    rows: list[dict[str, Any]], decisions: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    for item in decisions:
        if isinstance(item, dict) and item.get("model"):
            latest[str(item["model"])] = item
    shares = agreements_by_model(rows)
    view: list[dict[str, Any]] = []
    seen: set[str] = set()
    for model in spotcheck_models():
        seen.add(model)
        view.append(_one_model(model, shares.get(model), latest.get(model)))
    for model, share in shares.items():
        if model and model not in seen:
            view.append(_one_model(model, share, latest.get(model)))
    return view


def _one_model(
    model: str, agreement: float | None, decision: dict[str, Any] | None
) -> dict[str, Any]:
    choice = str(decision.get("choice")) if decision else None
    status = status_from_agreement(agreement, decision=choice)
    pending = decision_pending(status, choice)
    shown = None
    if decision is not None:
        shown = {
            "choice": decision.get("choice"),
            "reviewer": decision.get("reviewer"),
            "date": decision.get("date"),
            "model": model,
        }
    item: dict[str, Any] = {
        "model": model,
        "status": status,
        "decision_pending": pending,
        "decision": shown,
    }
    if agreement is not None:
        item["agreement"] = agreement
    return item


def _sync_board(artifact_dir: Path, rows: list[dict[str, Any]], state: dict[str, Any]) -> None:
    """Write agreement and status. Leave every stored score untouched."""
    view = {item["model"]: item for item in _model_view(rows, list(state.get("decisions") or []))}
    stored, _error = load_rows(artifact_dir)
    by_model: dict[str, dict[str, Any]] = {}
    ordered: list[dict[str, Any]] = []
    for row in stored:
        model = str(row.get("model") or "")
        if model and model not in by_model:
            by_model[model] = row
            ordered.append(row)
    for model, item in view.items():
        if item.get("agreement") is None and item.get("decision") is None:
            continue
        target = by_model.get(model)
        if target is None:
            target = {"model": model}
            by_model[model] = target
            ordered.append(target)
        before = {key: target.get(key) for key in _SCORE_KEYS}
        if item.get("agreement") is not None:
            target["agreement"] = item["agreement"]
        status = item["status"]
        target["status"] = status
        target["spot_check_status"] = status
        decision = item.get("decision") or {}
        if decision.get("choice") == "withhold":
            target["human_decision"] = "withheld"
            target["withheld"] = True
        elif decision.get("choice") == "change_judge":
            target["human_decision"] = "change_judge"
        for key, value in before.items():
            if target.get(key) != value:
                target[key] = value
        if status == STATUS_RANKED:
            target.pop("withheld", None)
    _write_board(artifact_dir, ordered)


def _write_board(artifact_dir: Path, rows: list[dict[str, Any]]) -> None:
    path = board_path(artifact_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    existing: dict[str, Any] = {}
    if path.is_file():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            raw = None
        if isinstance(raw, dict):
            existing = dict(raw)
    existing["rows"] = rows
    _write_json(path, existing)


def _verdict_map(verdicts: list[dict[str, str]], catalog: list[dict[str, Any]]) -> dict[str, str]:
    expected = {row["row_id"] for row in catalog}
    found: dict[str, str] = {}
    for item in verdicts:
        row_id = str(item.get("row_id") or "")
        verdict = str(item.get("verdict") or "")
        if row_id not in expected:
            raise SpotcheckError("Unknown spot-check row.")
        if verdict not in VERDICTS:
            raise SpotcheckError("Verdict must be agree, disagree, or unsure.")
        if row_id in found:
            raise SpotcheckError("Duplicate spot-check row.")
        found[row_id] = verdict
    missing = expected - set(found)
    if missing:
        raise SpotcheckError("Every spot-check row needs a verdict.")
    return found


def _require_reviewer(reviewer: str) -> str:
    name = str(reviewer or "").strip()
    if not name:
        raise SpotcheckError("Reviewer name is required.")
    if len(name) > 80:
        raise SpotcheckError("Reviewer name is too long.")
    return name


def _load_state(artifact_dir: Path) -> dict[str, Any]:
    path = state_path(artifact_dir)
    if not path.is_file():
        return {
            "submitted": False,
            "reviewer": None,
            "submitted_at": None,
            "verdicts": {},
            "audit": [],
            "decisions": [],
        }
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {
            "submitted": False,
            "reviewer": None,
            "submitted_at": None,
            "verdicts": {},
            "audit": [],
            "decisions": [],
        }
    if not isinstance(raw, dict):
        return {
            "submitted": False,
            "reviewer": None,
            "submitted_at": None,
            "verdicts": {},
            "audit": [],
            "decisions": [],
        }
    raw.setdefault("verdicts", {})
    raw.setdefault("audit", [])
    raw.setdefault("decisions", [])
    return raw


def _load_hidden(artifact_dir: Path) -> dict[str, dict[str, Any]]:
    path = hidden_path(artifact_dir)
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    rows = raw.get("rows") if isinstance(raw, dict) else None
    if not isinstance(rows, dict):
        return {}
    cleaned: dict[str, dict[str, Any]] = {}
    for key, value in rows.items():
        if isinstance(value, dict):
            cleaned[str(key)] = value
    return cleaned


def _now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _mask(payload: dict[str, Any]) -> dict[str, Any]:
    masked = mask_secrets(json.dumps(payload, ensure_ascii=False))
    parsed = json.loads(masked)
    if not isinstance(parsed, dict):
        raise TypeError("spot-check payload was not an object")
    return parsed
