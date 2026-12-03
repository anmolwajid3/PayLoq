"""Scorecard export helpers — JSON / CSV under runs/ (SQLite is MetricsStore)."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, Iterable

CLOUD_REFERENCE_LABEL = "cloud reference"

# Aggregate scorecard columns (by_model).
SCORECARD_CSV_HEADERS = [
    "batch_id",
    "model",
    "label",
    "n",
    "avg_parameter",
    "avg_reading",
    "avg_mom",
    "avg_interpretation",
    "avg_fi_quality",
    "fi_band",
    "avg_judge",
    "failed_judge_count",
    "avg_latency_ms",
    "tokens_total",
    "cost_eur",
    "timeout",
    "excluded_from_ranking",
    "judge_name",
    "excluded_from_local_recommendation",
]

# Flat per-run export.
RUNS_CSV_HEADERS = [
    "batch_id",
    "model",
    "adapter",
    "scenario_id",
    "status",
    "latency_ms",
    "tokens_in",
    "tokens_out",
    "parameter_score",
    "reading_score",
    "mom_score",
    "interpretation_score",
    "fi_quality_score",
    "fi_band",
    "judge_score",
    "rough_cost_eur",
    "timeout",
    "excluded_from_ranking",
    "notes",
]


def annotate_scorecard_rows(
    by_model: Iterable[dict[str, Any]],
    *,
    cloud_model_ids: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Label the cloud reference row and keep it out of the local recommendation."""
    ids = cloud_model_ids or set()
    out: list[dict[str, Any]] = []
    for row in by_model:
        item = dict(row)
        is_cloud = (
            str(item.get("model") or "") in ids
            or item.get("label") == CLOUD_REFERENCE_LABEL
            or item.get("role") == "cloud_reference"
        )
        if is_cloud:
            item["label"] = CLOUD_REFERENCE_LABEL
            item["role"] = "cloud_reference"
            item["excluded_from_local_recommendation"] = True
        else:
            item.setdefault("label", "")
            item["excluded_from_local_recommendation"] = bool(
                item.get("excluded_from_local_recommendation", False)
            )
        out.append(item)
    return out


def classify_wrong_language(text: str, *, expected_language: str) -> str | None:
    """Language class for a scorecard answer.

    Same helper the spot-check uses. This does not write or change a score.
    """
    from payloq_benchmark.graders import wrong_language_marker

    return wrong_language_marker(text, expected_language=expected_language)


def is_timeout_text(text: str) -> bool:
    """True when an error string is a timeout."""
    low = (text or "").lower()
    return "timed out" in low or "timeout" in low


def excluded_from_ranking(row: dict[str, Any]) -> bool:
    """Timeouts, the stub, and the judge/cloud reference are not ranked."""
    if row.get("excluded_from_ranking"):
        return True
    if row.get("timeout") or str(row.get("status") or "") == "timeout":
        return True
    if str(row.get("model") or "") == "stub":
        return True
    if row.get("excluded_from_local_recommendation"):
        return True
    if row.get("label") == CLOUD_REFERENCE_LABEL or row.get("role") == "cloud_reference":
        return True
    return False


def local_recommendation_candidates(by_model: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Local models only. Stub, timeouts, and the cloud judge are not candidates."""
    picked: list[dict[str, Any]] = []
    for row in by_model:
        if excluded_from_ranking(row):
            continue
        picked.append(row)
    return picked


def aggregate_judge_panel(panel_rows: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Mean of successful judges. Failed judges score 0 and stay out of the mean."""
    scored: list[float] = []
    failed = 0
    timeouts = 0
    for cell in panel_rows:
        status = str(cell.get("status") or "ok")
        timed_out = bool(cell.get("timeout")) or status == "timeout"
        dropped = (
            cell.get("included_in_average") is False
            or status in {"failed", "timeout"}
            or timed_out
        )
        if dropped or cell.get("score") is None:
            failed += 1
            if timed_out:
                timeouts += 1
            continue
        scored.append(float(cell["score"]))
    return {
        "avg": round(sum(scored) / len(scored), 4) if scored else None,
        "n_scored": len(scored),
        "failed_judge_count": failed,
        "judge_timeout_count": timeouts,
    }


def fi_band_label(score: float | None) -> str:
    """
    Finnish quality band for EN-only / FI prompts.

    High ≥ 0.75 · Mid 0.40–0.75 · Low < 0.40 · n/a when not applicable.
    """
    if score is None:
        return "n/a"
    if score >= 0.75:
        return "high"
    if score >= 0.40:
        return "mid"
    return "low"


def write_scorecard_json(
    path: Path,
    *,
    batch_id: str,
    by_model: list[dict[str, Any]],
    skipped_models: list[dict[str, Any]] | None = None,
    notes: dict[str, Any] | None = None,
) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    enriched = []
    for row in by_model:
        item = dict(row)
        item["fi_band"] = fi_band_label(item.get("avg_fi_quality"))
        enriched.append(item)
    payload = {
        "batch_id": batch_id,
        "by_model": enriched,
        "skipped_models": skipped_models or [],
        "fi_band_legend": {
            "high": "≥ 0.75 — clear Finnish markers on FI prompts",
            "mid": "0.40–0.75 — partial FI / mixed language",
            "low": "< 0.40 — EN-only or little Finnish on FI prompts",
            "n/a": "no FI-band score (skipped / EN prompt only)",
        },
        "notes": notes or {},
    }
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def write_scorecard_csv(
    path: Path,
    *,
    batch_id: str,
    by_model: Iterable[dict[str, Any]],
) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=SCORECARD_CSV_HEADERS, extrasaction="ignore")
        writer.writeheader()
        for row in by_model:
            out = {
                "batch_id": batch_id,
                "model": row.get("model"),
                "label": row.get("label") or "",
                "n": row.get("n"),
                "avg_parameter": row.get("avg_parameter"),
                "avg_reading": row.get("avg_reading"),
                "avg_mom": row.get("avg_mom"),
                "avg_interpretation": row.get("avg_interpretation"),
                "avg_fi_quality": row.get("avg_fi_quality"),
                "fi_band": fi_band_label(row.get("avg_fi_quality")),
                "avg_judge": row.get("avg_judge"),
                "failed_judge_count": row.get("failed_judge_count") or 0,
                "avg_latency_ms": row.get("avg_latency_ms"),
                "tokens_total": row.get("tokens_total"),
                "cost_eur": row.get("cost_eur"),
                "timeout": bool(row.get("timeout") or row.get("excluded_from_ranking")),
                "excluded_from_ranking": bool(row.get("excluded_from_ranking") or row.get("timeout")),
                "judge_name": row.get("judge_name") or "",
                "excluded_from_local_recommendation": row.get(
                    "excluded_from_local_recommendation", False
                ),
            }
            writer.writerow(out)
    return path


def write_runs_csv(
    path: Path,
    *,
    batch_id: str,
    runs: Iterable[dict[str, Any]],
) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=RUNS_CSV_HEADERS, extrasaction="ignore")
        writer.writeheader()
        for row in runs:
            out = {h: row.get(h) for h in RUNS_CSV_HEADERS}
            out["batch_id"] = batch_id
            if out.get("fi_band") is None:
                out["fi_band"] = fi_band_label(row.get("fi_quality_score"))
            writer.writerow(out)
    return path
