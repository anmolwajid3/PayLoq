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
    MIN_INTERPRETATION_REVIEWS,
    RANDOM_PER_MODEL,
    RANDOM_SAMPLE_SEED,
    VERDICTS,
    agreements_by_model,
    apply_hidden,
    apply_verdicts,
    build_catalog,
    classify_automatic_failure,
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
    state = _load_state(artifact_dir)
    preview = _rows(artifact_dir, repo_root, state)
    review_ids = {
        row["row_id"] for row in preview if classify_automatic_failure(row) is None
    }
    incoming, notes = _verdict_map(verdicts, review_ids)
    when = _now()
    state["submitted"] = True
    state["reviewer"] = name
    state["submitted_at"] = when
    state["verdicts"] = incoming
    state["notes"] = notes
    _remember_findings(state, notes, incoming)
    state["audit"] = _unique_audit(list(state.get("audit") or []), incoming, name, when)
    _write_json(state_path(artifact_dir), state)
    rows = _rows(artifact_dir, repo_root, state)
    _sync_board(artifact_dir, rows, state)
    logger.info("spot-check submit reviewer=%s at=%s rows=%s", name, when, len(incoming))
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
    review_rows, failures = _split(material)
    public_rows = [project_row(row, reveal=show_scores) for row in review_rows]
    toggle = snapshot()
    payload: dict[str, Any] = {
        "submitted": submitted,
        "reviewer": stored.get("reviewer"),
        "submitted_at": stored.get("submitted_at"),
        "random_seed": RANDOM_SAMPLE_SEED,
        "fixed_seeds": list(FIXED_SEEDS),
        "random_per_model": RANDOM_PER_MODEL,
        "agreement_threshold": AGREEMENT_THRESHOLD,
        "min_interpretation_reviews": MIN_INTERPRETATION_REVIEWS,
        "empty_count": sum(1 for item in failures if item["reason"] == "empty"),
        "automatic_failures": [item for item in failures if item["reason"] != "empty"],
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
    _apply_shared(artifact_dir, payload, stored)
    if not show_scores:
        payload = strip_hidden_scores(payload)
    return _mask(payload)


def _rows(artifact_dir: Path, repo_root: Path, state: dict[str, Any]) -> list[dict[str, Any]]:
    catalog = apply_hidden(build_catalog(repo_root), _load_hidden(artifact_dir))
    verdicts = state.get("verdicts") or {}
    if not isinstance(verdicts, dict):
        verdicts = {}
    rows = apply_verdicts(catalog, {str(key): str(value) for key, value in verdicts.items()})
    notes = state.get("notes") if isinstance(state.get("notes"), dict) else {}
    for row in rows:
        note = str((notes or {}).get(row["row_id"]) or "").strip()
        if note:
            row["note"] = note
    return rows


def _model_view(
    rows: list[dict[str, Any]], decisions: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    latest: dict[str, dict[str, Any]] = {}
    for item in decisions:
        if isinstance(item, dict) and item.get("model"):
            latest[str(item["model"])] = item
    shares = agreements_by_model(rows)
    counts = _interpretation_counts(rows)
    view: list[dict[str, Any]] = []
    seen: set[str] = set()
    for model in spotcheck_models():
        seen.add(model)
        view.append(_one_model(model, shares.get(model), latest.get(model), counts.get(model, 0)))
    for model, share in shares.items():
        if model and model not in seen:
            view.append(_one_model(model, share, latest.get(model), counts.get(model, 0)))
    return view


def _one_model(
    model: str,
    agreement: float | None,
    decision: dict[str, Any] | None,
    interpretation_reviews: int = 0,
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
        "interpretation_reviews": interpretation_reviews,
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
        target = by_model.get(model)
        if target is None:
            if item.get("agreement") is None and item.get("decision") is None:
                if int(item.get("interpretation_reviews") or 0) < 1:
                    continue
            target = {"model": model}
            by_model[model] = target
            ordered.append(target)
        before = {key: target.get(key) for key in _SCORE_KEYS}
        if item.get("agreement") is None:
            target.pop("agreement", None)
        else:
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


def _split(rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    review: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    for row in rows:
        failure = classify_automatic_failure(row)
        if failure is None:
            review.append(row)
            continue
        item = {
            "row_id": str(row.get("row_id") or ""),
            "model": str(row.get("model") or ""),
            "scenario_id": str(row.get("scenario_id") or ""),
            "reason": failure["reason"],
        }
        marker = failure.get("marker")
        if marker:
            item["marker"] = marker
        failures.append(item)
    return review, failures


def _interpretation_counts(rows: list[dict[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in rows:
        if str(row.get("question_id") or "") != "interpretation":
            continue
        if row.get("verdict") not in VERDICTS:
            continue
        if classify_automatic_failure(row) is not None:
            continue
        model = str(row.get("model") or "")
        counts[model] = counts.get(model, 0) + 1
    return counts


def _unique_audit(
    audit: list[Any], incoming: dict[str, str], reviewer: str, when: str
) -> list[dict[str, Any]]:
    """One line per row id. A later submit replaces that line."""
    order: list[str] = []
    by_id: dict[str, dict[str, Any]] = {}
    for entry in audit:
        if not isinstance(entry, dict) or not entry.get("row_id"):
            continue
        row_id = str(entry["row_id"])
        if row_id not in by_id:
            order.append(row_id)
        by_id[row_id] = {
            "reviewer": entry.get("reviewer"),
            "date": entry.get("date"),
            "row_id": row_id,
            "verdict": entry.get("verdict"),
        }
    for row_id, verdict in incoming.items():
        if row_id not in by_id:
            order.append(row_id)
        by_id[row_id] = {
            "reviewer": reviewer,
            "date": when,
            "row_id": row_id,
            "verdict": verdict,
        }
    return [by_id[row_id] for row_id in order]


def _verdict_map(
    verdicts: list[dict[str, str]], expected: set[str]
) -> tuple[dict[str, str], dict[str, str]]:
    found: dict[str, str] = {}
    notes: dict[str, str] = {}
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
        note = str(item.get("note") or "").strip()
        if len(note) > 240:
            raise SpotcheckError("Note is too long.")
        if note:
            notes[row_id] = note
    missing = expected - set(found)
    if missing:
        raise SpotcheckError("Every spot-check row needs a verdict.")
    return found, notes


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
    raw.setdefault("notes", {})
    raw.setdefault("findings", [])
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


def findings_for(artifact_dir: Path | None) -> list[str]:
    if artifact_dir is None:
        return []
    return _finding_texts(_load_state(artifact_dir))


def review_snapshot(artifact_dir: Path) -> dict[str, Any]:
    """Agreement status and saved human findings. Does not read a key."""
    state = _load_state(artifact_dir)
    return {
        "review_status": _review_status(state),
        "preferences": [{"text": item} for item in _finding_texts(state)],
    }


def prepare_for_new_race(artifact_dir: Path) -> None:
    """Drop verdicts for the new answers. Keep the finding list for the next judge."""
    state = _load_state(artifact_dir)
    notes = state.get("notes") if isinstance(state.get("notes"), dict) else {}
    verdicts = state.get("verdicts") if isinstance(state.get("verdicts"), dict) else {}
    _remember_findings(state, notes, verdicts)
    state["submitted"] = False
    state["reviewer"] = None
    state["submitted_at"] = None
    state["verdicts"] = {}
    state["notes"] = {}
    _write_json(state_path(artifact_dir), state)


def _apply_shared(artifact_dir: Path, payload: dict[str, Any], state: dict[str, Any]) -> None:
    from payloq_api.services.judge_config import public_judge

    findings = _finding_texts(state)
    judge = public_judge(artifact_dir, findings)
    payload["ranking_advisory"] = True
    payload["review_status"] = _review_status(state)
    payload["judge_catalog"] = judge["judge_catalog"]
    payload["judge_prompt"] = judge["judge_prompt"]
    payload["judge_prompt_custom"] = judge["judge_prompt_custom"]
    payload["include_preferences"] = judge["include_preferences"]
    payload["preferences"] = [{"text": item} for item in findings]
    current = payload.get("judge")
    if isinstance(current, dict):
        current["name"] = judge["judge_name"]
        current["wire_model"] = judge["judge_wire"]
        current["label"] = judge["judge_label"]
        current["provider"] = "openrouter"


def _remember_findings(
    state: dict[str, Any], notes: dict[str, Any], verdicts: dict[str, Any]
) -> None:
    found = [str(item).strip() for item in (state.get("findings") or []) if str(item).strip()]
    seen = set(found)
    for row_id, verdict in verdicts.items():
        if str(verdict) != "disagree":
            continue
        note = str(notes.get(row_id) or "").strip()
        if note and note not in seen:
            found.append(note)
            seen.add(note)
    state["findings"] = found


def _finding_texts(state: dict[str, Any]) -> list[str]:
    raw = state.get("findings") or []
    if not isinstance(raw, list):
        return []
    found: list[str] = []
    seen: set[str] = set()
    for item in raw:
        text = str(item).strip()
        if text and text not in seen:
            found.append(text)
            seen.add(text)
    return found


def _review_status(state: dict[str, Any]) -> str:
    if state.get("submitted"):
        return "complete"
    verdicts = state.get("verdicts") or {}
    if isinstance(verdicts, dict) and any(str(value) in VERDICTS for value in verdicts.values()):
        return "in_progress"
    return "not_started"


def _mask(payload: dict[str, Any]) -> dict[str, Any]:
    masked = mask_secrets(json.dumps(payload, ensure_ascii=False))
    parsed = json.loads(masked)
    if not isinstance(parsed, dict):
        raise TypeError("spot-check payload was not an object")
    return parsed
