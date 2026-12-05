"""In-app model race.

A signed-in user starts the approved model list. The work runs in this
process after the response is sent, and the progress file stays on disk so a
reloaded page can read it. Results are written to the scorecard board the
Scorecards tab already reads. This module does not call the full Task B
scorecard script and does not read an API key into a response.
"""

from __future__ import annotations

import json
import logging
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from payloq_benchmark.config import BenchmarkConfig, JudgeConfig, ModelSpec
from payloq_benchmark.ranking import (
    FINGPT_TAG,
    OPTIONAL_OFF,
    RACE_ON,
    RANKING_STATUSES,
    canonical_model,
    whole_milliseconds,
)
from payloq_benchmark.runner import _ollama_tag_present
from payloq_benchmark.spotcheck_review import (
    FIXED_SEEDS,
    answer_overlays_for_runs,
    build_catalog,
    ready_made_scenario_ids,
)
from payloq_llm.adapters import list_ollama_models
from payloq_llm.cloud_anthropic import mask_secrets, product_openrouter_ready

from payloq_api.services.judge_toggle import product_judge_enabled
from payloq_api.services.model_compare import _composite
from payloq_api.services.scorecards import board_path

logger = logging.getLogger("payloq.race")

_LOCK = threading.Lock()
_THREADS: dict[str, threading.Thread] = {}

_CRITERIA = (
    "parameter_score",
    "reading_score",
    "mom_score",
    "interpretation_score",
    "judge_score",
    "fi_quality_score",
)
_CRITERION_KEYS: dict[str, tuple[str, ...]] = {
    "parameter_score": ("parameter_score", "avg_parameter"),
    "reading_score": ("reading_score", "avg_reading"),
    "mom_score": ("mom_score", "avg_mom"),
    "interpretation_score": ("interpretation_score", "avg_interpretation"),
    "judge_score": ("judge_score", "avg_judge"),
    "fi_quality_score": ("fi_quality_score", "avg_fi_quality"),
    "latency_ms": ("latency_ms", "avg_latency_ms"),
}


class RaceBusy(RuntimeError):
    """A comparison is already running in this process."""


def selected_models(*, include_optional: bool) -> list[str]:
    """Approved race list. The optional model stays off unless asked for."""
    models = list(RACE_ON)
    if include_optional:
        models.extend(OPTIONAL_OFF)
    return models


def job_path(artifact_dir: Path) -> Path:
    return Path(artifact_dir) / "scorecards" / "race_job.json"


def partial_board_path(artifact_dir: Path) -> Path:
    return Path(artifact_dir) / "scorecards" / "board_partial.json"


def idle_job() -> dict[str, Any]:
    return {
        "status": "idle",
        "percent": 0,
        "stage": "idle",
        "label_en": "No comparison is running.",
        "label_fi": "Vertailu ei ole käynnissä.",
        "models_total": 0,
        "models_done": 0,
        "current_model": None,
        "started_by": None,
        "started_at": None,
        "finished_at": None,
        "error": None,
        "judge_enabled": False,
        "include_optional": False,
        "judge_note": None,
        "models": [],
    }


def job_snapshot(artifact_dir: Path) -> dict[str, Any]:
    """Progress the page reads after a reload."""
    return _public(_read_job(artifact_dir))


def reconcile_stale_race(artifact_dir: Path) -> None:
    """A restart has no worker. A file left at running is not still running."""
    current = _read_job(artifact_dir)
    if current.get("status") != "running":
        return
    if _thread_alive(artifact_dir):
        return
    current["status"] = "failed"
    current["stage"] = "interrupted"
    current["error"] = "Comparison stopped because the API restarted."
    current["label_en"] = current["error"]
    current["label_fi"] = "Vertailu keskeytyi, koska rajapinta käynnistyi uudelleen."
    current["finished_at"] = _now()
    _write_job(artifact_dir, current)


def race_judge_request() -> tuple[bool, str | None]:
    """Whether this race may call the cloud judge.

    The switch is the in-app toggle. The key is the OpenRouter environment
    variable only. Off is the normal state and is not an error.
    """
    if not product_judge_enabled():
        return False, None
    if not product_openrouter_ready():
        return False, "Live judging is on, but the OpenRouter key is not set. No live call."
    return True, None


def start_race(
    artifact_dir: Path,
    *,
    repo_root: Path,
    host: str,
    username: str,
    include_optional: bool = False,
) -> dict[str, Any]:
    """Record a running job and continue it after the caller returns."""
    models = selected_models(include_optional=include_optional)
    judge_enabled, judge_note = race_judge_request()
    started_at = _now()
    job = idle_job()
    job.update(
        {
            "status": "running",
            "percent": 2,
            "stage": "starting",
            "label_en": "Starting the comparison.",
            "label_fi": "Vertailu käynnistyy.",
            "models_total": len(models),
            "models_done": 0,
            "started_by": username,
            "started_at": started_at,
            "judge_enabled": judge_enabled,
            "include_optional": include_optional,
            "judge_note": judge_note,
            "models": [{"model": model, "state": "pending"} for model in models],
        }
    )
    key = _key(artifact_dir)
    with _LOCK:
        if _thread_alive(artifact_dir):
            raise RaceBusy("A comparison is already running.")
        partial_board_path(artifact_dir).unlink(missing_ok=True)
        _write_job(artifact_dir, job)
        thread = threading.Thread(
            target=_run,
            kwargs={
                "artifact_dir": Path(artifact_dir),
                "repo_root": Path(repo_root),
                "host": host,
                "models": models,
                "judge_enabled": judge_enabled,
            },
            name="payloq-race",
            daemon=True,
        )
        _THREADS[key] = thread
        thread.start()
    logger.info(
        "race started by=%s at=%s judge=%s optional=%s",
        username,
        started_at,
        judge_enabled,
        include_optional,
    )
    return job_snapshot(artifact_dir)


def probe_models(models: list[str], *, host: str) -> dict[str, bool]:
    """True when the Ollama host has that tag. A down host marks every tag missing."""
    payload = list_ollama_models(host)
    if not payload.get("available"):
        return {model: False for model in models}
    names = [str(item.get("name") or "") for item in payload.get("models") or []]
    return {model: _ollama_tag_present(names, model) for model in models}


def fingpt_record_path(artifact_dir: Path) -> Path:
    return Path(artifact_dir) / "scorecards" / "fingpt_pull.json"


def read_fingpt_verified(artifact_dir: Path) -> bool:
    """True only when a probe wrote that the Mac has the FinGPT tag."""
    path = fingpt_record_path(artifact_dir)
    if not path.is_file():
        return False
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    if not isinstance(raw, dict):
        return False
    return bool(raw.get("verified")) and str(raw.get("tag") or "") == FINGPT_TAG


def write_fingpt_verified(artifact_dir: Path, verified: bool) -> None:
    _write_json(
        fingpt_record_path(artifact_dir),
        {"verified": bool(verified), "tag": FINGPT_TAG},
    )


def probe_fingpt_pull(artifact_dir: Path, *, host: str) -> bool:
    """Ask Ollama whether the FinGPT tag is pulled. The page calls this."""
    try:
        found = probe_models([FINGPT_TAG], host=host)
        verified = bool(found.get(FINGPT_TAG))
    except Exception:  # noqa: BLE001
        verified = False
    write_fingpt_verified(artifact_dir, verified)
    return verified


def execute_model(
    model: str,
    *,
    judge: bool,
    out_dir: Path,
    repo_root: Path,
    host: str,
    artifact_dir: Path | None = None,
) -> dict[str, Any]:
    """Run one approved model through the bench and return its summary row.

    The full Task B shell script is not invoked. One live model, the ready-made
    scenarios, and the in-app judge switch. Each fixed spot-check seed is run
    so the answer text exists. The scorecard row stays the seed-42 summary.
    Answer text is written to the hidden store Spot-check reads. The bench CSV
    flag stays off: that file is not the in-app sheet, and it has no seed.
    """
    from payloq_benchmark.runner import run_benchmark

    from payloq_api.services.judge_config import race_judge_settings
    from payloq_api.services.spotcheck import findings_for, merge_hidden_answers

    scenarios = ready_made_scenario_ids(repo_root)
    store = _answers_artifact_dir(Path(out_dir), artifact_dir)
    judge_name, instructions, provider_model = race_judge_settings(
        store, findings_for(store) if store is not None else None
    )
    wanted = {
        str(row["row_id"])
        for row in build_catalog(Path(repo_root))
        if str(row.get("model") or "") == model
    }
    overlays: dict[str, dict[str, str]] = {}
    summary: dict[str, Any] | None = None
    scenario_cells: list[dict[str, Any]] = []
    for seed in FIXED_SEEDS:
        config = BenchmarkConfig(
            scenario_ids=scenarios,
            models=[
                ModelSpec(
                    id=model,
                    adapter="ollama",
                    model=model,
                    host=host,
                    fallback_stub=False,
                )
            ],
            out_dir=Path(out_dir),
            scenarios_root=Path(repo_root),
            seed=int(seed),
            judge=JudgeConfig(
                enabled=judge,
                adapter="cloud" if judge else "stub",
                model=judge_name if judge else None,
                product=judge,
                instructions=instructions if judge else None,
                provider_model=provider_model if judge else None,
            ),
            write_spotcheck=False,
            skip_unavailable=True,
        )
        result = run_benchmark(config, scenarios_root=Path(repo_root))
        if _model_was_skipped(result.summary, model):
            return {"model": model, "unavailable": True}
        if summary is None or int(seed) == 42:
            summary = result.summary
            scenario_cells = _scenario_cells(model, result.runs)
        overlays.update(
            answer_overlays_for_runs(
                model=model,
                seed=int(seed),
                runs=result.runs,
                scenario_ids=scenarios,
            )
        )
    if summary is None:
        return {"model": model, "unavailable": True}
    match = _summary_match(summary, model)
    if match is None:
        return {"model": model, "unavailable": True}
    kept = {row_id: extra for row_id, extra in overlays.items() if row_id in wanted}
    store = _answers_artifact_dir(Path(out_dir), artifact_dir)
    if kept and store is not None:
        merge_hidden_answers(store, kept)
        logger.info("race stored spot-check answers model=%s rows=%s", model, len(kept))
    outcome = dict(match)
    outcome["model"] = model
    outcome["by_scenario"] = scenario_cells
    return outcome


def _run(
    *,
    artifact_dir: Path,
    repo_root: Path,
    host: str,
    models: list[str],
    judge_enabled: bool,
) -> None:
    try:
        from payloq_api.services.judge_config import load_config
        from payloq_api.services.spotcheck import prepare_for_new_race

        prepare_for_new_race(artifact_dir)
        saved = load_config(artifact_dir)
        logger.info(
            "race judge wire=%s custom_prompt=%s",
            saved["wire_model"],
            bool(saved.get("custom_prompt")),
        )
        _write_progress(
            artifact_dir,
            percent=8,
            stage="availability",
            label_en="Checking which models are available.",
            label_fi="Tarkistetaan, mitkä mallit ovat käytettävissä.",
            current_model=None,
        )
        available = probe_models(models, host=host)
        if FINGPT_TAG in available:
            write_fingpt_verified(artifact_dir, bool(available.get(FINGPT_TAG)))
        total = len(models)
        for index, model in enumerate(models):
            _set_model_state(artifact_dir, model, "running")
            percent = 8 + int(((index) / max(total, 1)) * 88)
            _write_progress(
                artifact_dir,
                percent=percent,
                stage="model",
                label_en=f"Running {model}.",
                label_fi=f"Ajetaan {model}.",
                current_model=model,
            )
            if not available.get(model, False):
                _store_outcome(artifact_dir, {"model": model, "unavailable": True})
                _set_model_state(artifact_dir, model, "unavailable")
                continue
            try:
                raw = execute_model(
                    model,
                    judge=judge_enabled,
                    out_dir=artifact_dir / "scorecards" / "race_work" / _safe(model),
                    repo_root=repo_root,
                    host=host,
                    artifact_dir=artifact_dir,
                )
            except TimeoutError:
                raw = {"model": model, "timeout": True}
            except Exception as exc:  # noqa: BLE001
                text = mask_secrets(str(exc))
                if _is_timeout_message(text):
                    raw = {"model": model, "timeout": True}
                else:
                    raw = {
                        "model": model,
                        "excluded_from_ranking": True,
                        "run_status": "failed",
                        "error": text[:500],
                    }
            outcome = normalize_outcome(model, raw)
            _store_outcome(artifact_dir, outcome)
            _set_model_state(artifact_dir, model, _progress_state(outcome))
            done = index + 1
            _write_progress(
                artifact_dir,
                percent=8 + int((done / max(total, 1)) * 88),
                stage="model",
                label_en=f"Finished {done} of {total}.",
                label_fi=f"Valmis {done}/{total}.",
                current_model=model,
                models_done=done,
            )
        _finish(artifact_dir, status="done", error=None)
    except Exception as exc:
        logger.exception("race failed")
        _finish(artifact_dir, status="failed", error=mask_secrets(str(exc))[:500])
    finally:
        with _LOCK:
            current = _THREADS.get(_key(artifact_dir))
            if current is threading.current_thread():
                _THREADS.pop(_key(artifact_dir), None)


def _model_was_skipped(summary: dict[str, Any], model: str) -> bool:
    for skipped in summary.get("skipped_models") or []:
        if not isinstance(skipped, dict):
            continue
        skipped_name = str(skipped.get("model") or "")
        if skipped_name in {model, f"ollama:{model}"}:
            return True
    return False


def _summary_match(summary: dict[str, Any], model: str) -> dict[str, Any] | None:
    for row in summary.get("by_model") or []:
        if not isinstance(row, dict):
            continue
        name = str(row.get("model") or "")
        if name in {model, f"ollama:{model}"}:
            return row
    return None


def _answers_artifact_dir(out_dir: Path, artifact_dir: Path | None) -> Path | None:
    """Directory whose scorecards folder holds ``spotcheck_hidden.json``."""
    if artifact_dir is not None:
        return Path(artifact_dir)
    if out_dir.parent.name == "race_work":
        return out_dir.parent.parent.parent
    return None


def normalize_outcome(model: str, raw: dict[str, Any]) -> dict[str, Any]:
    """Map a bench summary onto the board row. Scores come from ``raw`` only."""
    name = canonical_model(model)
    if raw.get("unavailable") is True or str(raw.get("run_status") or "") == "unavailable":
        return {"model": name, "unavailable": True, "run_status": "unavailable"}
    timed_out = _raw_timed_out(raw)
    if timed_out:
        return {
            "model": name,
            "timeout": True,
            "run_status": "timed_out",
            "excluded_from_ranking": True,
            "unavailable": False,
            "parameter_score": 0.0,
            "reading_score": 0.0,
            "mom_score": 0.0,
            "interpretation_score": 0.0,
            "fi_quality_score": 0.0,
            "judge_score": 0.0,
            "composite": 0.0,
            "failure_count": 1,
            "flagged_answer_count": 1,
        }
    row: dict[str, Any] = {
        "model": name,
        "unavailable": False,
        "timeout": False,
        "run_status": "ok",
        "excluded_from_ranking": bool(raw.get("excluded_from_ranking")),
    }
    present = False
    for field, keys in _CRITERION_KEYS.items():
        value = _first_number(raw, keys)
        row[field] = value
        if field in _CRITERIA and value is not None:
            present = True
    composite = _first_number(raw, ("composite", "composite_score"))
    if composite is None and present:
        composite = float(
            _composite({field: row.get(field) for field in _CRITERIA})
        )
    row["composite"] = composite
    if row.get("latency_ms") is not None:
        row["latency_ms"] = whole_milliseconds(float(row["latency_ms"]))
    for extra in (
        "failed_judge_count",
        "judge_cap_count",
        "flagged_answer_count",
        "failure_count",
        "tokens_total",
        "tokens_in",
        "tokens_out",
    ):
        if extra in raw and raw.get(extra) is not None:
            row[extra] = raw.get(extra)
    runs = raw.get("runs", raw.get("n"))
    if isinstance(runs, (int, float)) and not isinstance(runs, bool) and runs > 0:
        row["runs"] = int(runs)
    if isinstance(raw.get("language_markers"), list):
        row["language_markers"] = [str(item) for item in raw["language_markers"] if item]
    elif raw.get("language_marker"):
        row["language_markers"] = [str(raw["language_marker"])]
    resource = raw.get("resource_use", raw.get("resource"))
    if resource is None and raw.get("hardware") not in (None, ""):
        resource = raw.get("hardware")
    elif resource is None and raw.get("tokens_total") is not None:
        resource = {"tokens_total": raw.get("tokens_total")}
    row["resource_use"] = resource
    if raw.get("judge_name"):
        row["judge_name"] = raw.get("judge_name")
    if raw.get("error"):
        row["error"] = mask_secrets(str(raw.get("error")))[:500]
    return row


def _store_outcome(artifact_dir: Path, outcome: dict[str, Any]) -> None:
    """Stage one model. The visible board stays until the race finishes."""
    stored, cells = _load_partial(artifact_dir)
    by_model: dict[str, dict[str, Any]] = {}
    ordered: list[dict[str, Any]] = []
    for row in stored:
        model = canonical_model(str(row.get("model") or ""))
        if not model or model in by_model:
            continue
        row = dict(row)
        row["model"] = model
        by_model[model] = row
        ordered.append(row)
    model = canonical_model(str(outcome.get("model") or ""))
    fresh = dict(outcome)
    incoming_cells = fresh.pop("by_scenario", None)
    merged = _merge_row(by_model.get(model, {"model": model}), fresh)
    if model in by_model:
        ordered[ordered.index(by_model[model])] = merged
    else:
        ordered.append(merged)
    if isinstance(incoming_cells, list):
        cells = [
            cell
            for cell in cells
            if not (
                isinstance(cell, dict)
                and canonical_model(str(cell.get("model") or "")) == model
            )
        ]
        for cell in incoming_cells:
            if isinstance(cell, dict):
                copied = dict(cell)
                copied["model"] = model
                cells.append(copied)
    _write_partial(artifact_dir, ordered, cells)


def _merge_row(previous: dict[str, Any], outcome: dict[str, Any]) -> dict[str, Any]:
    """Replace measurements. Keep a stored spot-check decision."""
    row = dict(previous)
    row["model"] = canonical_model(str(outcome.get("model") or previous.get("model") or ""))
    agreement = previous.get("agreement")
    ranking_status = previous.get("status") if previous.get("status") in RANKING_STATUSES else None
    spot = previous.get("spot_check_status")
    decision = previous.get("human_decision")
    withheld = previous.get("withheld")
    if outcome.get("unavailable") is True:
        _clear_measurements(row)
        row["unavailable"] = True
        row["timeout"] = False
        row["run_status"] = "unavailable"
        row["status"] = "unavailable"
        row["excluded_from_ranking"] = True
    elif outcome.get("timeout") is True or str(outcome.get("run_status") or "") == "timed_out":
        _clear_measurements(row)
        row["unavailable"] = False
        row["timeout"] = True
        row["run_status"] = "timed_out"
        row["status"] = "timed_out"
        row["excluded_from_ranking"] = True
        for key in (*_CRITERIA, "composite", "failure_count", "flagged_answer_count"):
            if outcome.get(key) is not None:
                row[key] = outcome[key]
    else:
        for key, value in outcome.items():
            if key == "model":
                continue
            row[key] = value
        row["unavailable"] = False
        row["timeout"] = False
        if ranking_status is not None:
            row["status"] = ranking_status
        else:
            row.pop("status", None)
        if str(outcome.get("run_status") or "") == "failed":
            row["run_status"] = "failed"
            row["excluded_from_ranking"] = True
    row["race_included"] = True
    if agreement is not None:
        row["agreement"] = agreement
    if spot in RANKING_STATUSES:
        row["spot_check_status"] = spot
    if decision is not None:
        row["human_decision"] = decision
    if withheld is not None:
        row["withheld"] = withheld
    return row


def _write_board(artifact_dir: Path, rows: list[dict[str, Any]]) -> None:
    path = board_path(artifact_dir)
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


def _progress_state(outcome: dict[str, Any]) -> str:
    if outcome.get("unavailable") is True:
        return "unavailable"
    if outcome.get("timeout") is True or str(outcome.get("run_status") or "") == "timed_out":
        return "timed_out"
    if str(outcome.get("run_status") or "") == "failed":
        return "failed"
    return "done"


def _raw_timed_out(raw: dict[str, Any]) -> bool:
    if raw.get("timeout") is True:
        return True
    try:
        if int(raw.get("timeout_count") or 0) > 0:
            return True
    except (TypeError, ValueError):
        pass
    status = str(raw.get("status") or raw.get("run_status") or "")
    return status in {"timeout", "timed_out"}


def _is_timeout_message(text: str) -> bool:
    low = text.lower()
    return "timed out" in low or "timeout" in low


def _first_number(raw: dict[str, Any], keys: tuple[str, ...]) -> float | None:
    for key in keys:
        value = raw.get(key)
        if isinstance(value, bool) or value is None:
            continue
        if isinstance(value, (int, float)):
            return float(value)
    return None


def _set_model_state(artifact_dir: Path, model: str, state: str) -> None:
    job = _read_job(artifact_dir)
    models = []
    for item in job.get("models") or []:
        if not isinstance(item, dict):
            continue
        copied = dict(item)
        if copied.get("model") == model:
            copied["state"] = state
        models.append(copied)
    job["models"] = models
    _write_job(artifact_dir, job)


def _write_progress(
    artifact_dir: Path,
    *,
    percent: int,
    stage: str,
    label_en: str,
    label_fi: str,
    current_model: str | None,
    models_done: int | None = None,
) -> None:
    job = _read_job(artifact_dir)
    job["percent"] = max(0, min(99, int(percent)))
    job["stage"] = stage
    job["label_en"] = label_en
    job["label_fi"] = label_fi
    job["current_model"] = current_model
    if models_done is not None:
        job["models_done"] = models_done
    job["status"] = "running"
    _write_job(artifact_dir, job)


def _finish(artifact_dir: Path, *, status: str, error: str | None) -> None:
    if status == "done":
        _commit_partial(artifact_dir)
    else:
        _discard_partial(artifact_dir)
    job = _read_job(artifact_dir)
    job["status"] = status
    job["percent"] = 100 if status == "done" else int(job.get("percent") or 0)
    job["stage"] = status
    job["finished_at"] = _now()
    job["current_model"] = None
    job["error"] = error
    if status == "done":
        job["label_en"] = "Comparison finished."
        job["label_fi"] = "Vertailu on valmis."
        job["models_done"] = job.get("models_total") or job.get("models_done") or 0
    else:
        job["label_en"] = error or "Comparison failed."
        job["label_fi"] = "Vertailu epäonnistui."
    _write_job(artifact_dir, job)


def _read_job(artifact_dir: Path) -> dict[str, Any]:
    path = job_path(artifact_dir)
    if not path.is_file():
        return idle_job()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return idle_job()
    if not isinstance(raw, dict):
        return idle_job()
    job = idle_job()
    job.update(raw)
    if not isinstance(job.get("models"), list):
        job["models"] = []
    return job


def _write_job(artifact_dir: Path, job: dict[str, Any]) -> None:
    _write_json(job_path(artifact_dir), job)


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    temporary.replace(path)


def _public(job: dict[str, Any]) -> dict[str, Any]:
    masked = mask_secrets(json.dumps(job, ensure_ascii=False))
    parsed = json.loads(masked)
    if not isinstance(parsed, dict):
        return idle_job()
    return parsed


def _thread_alive(artifact_dir: Path) -> bool:
    thread = _THREADS.get(_key(artifact_dir))
    return thread is not None and thread.is_alive()


def _key(artifact_dir: Path) -> str:
    return str(Path(artifact_dir).resolve())


def _clear_measurements(row: dict[str, Any]) -> None:
    for key in (*_CRITERIA, "latency_ms", "resource_use", "composite", "composite_score"):
        row[key] = None


def _scenario_cells(model: str, runs: list[Any]) -> list[dict[str, Any]]:
    """Per-scenario composite from the seed that feeds the scorecard row."""
    cells: list[dict[str, Any]] = []
    for run in runs:
        if isinstance(run, dict):
            scenario_id = str(run.get("scenario_id") or "")
            status = str(run.get("status") or "ok")
            scores = run
            latency = run.get("latency_ms")
        else:
            scenario_id = str(getattr(run, "scenario_id", "") or "")
            status = str(getattr(run, "status", "") or "ok")
            scores = {
                "parameter_score": getattr(run, "parameter_score", None),
                "reading_score": getattr(run, "reading_score", None),
                "mom_score": getattr(run, "mom_score", None),
                "interpretation_score": getattr(run, "interpretation_score", None),
                "fi_quality_score": getattr(run, "fi_quality_score", None),
            }
            latency = getattr(run, "latency_ms", None)
        if not scenario_id or status == "skipped":
            continue
        if not any(scores.get(key) is not None for key in (
            "parameter_score",
            "reading_score",
            "mom_score",
            "interpretation_score",
            "fi_quality_score",
        )):
            continue
        cells.append(
            {
                "scenario_id": scenario_id,
                "model": canonical_model(model),
                "composite": float(_composite(scores)),
                "latency_ms": (
                    float(whole_milliseconds(float(latency)))
                    if isinstance(latency, (int, float))
                    else None
                ),
            }
        )
    return cells


def _load_partial(artifact_dir: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    path = partial_board_path(artifact_dir)
    if not path.is_file():
        return [], []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return [], []
    if not isinstance(raw, dict):
        return [], []
    rows = raw.get("rows") if isinstance(raw.get("rows"), list) else []
    cells = raw.get("by_scenario") if isinstance(raw.get("by_scenario"), list) else []
    kept_rows = [row for row in rows if isinstance(row, dict)]
    kept_cells = [cell for cell in cells if isinstance(cell, dict)]
    return kept_rows, kept_cells


def _write_partial(
    artifact_dir: Path, rows: list[dict[str, Any]], cells: list[dict[str, Any]]
) -> None:
    _write_json(partial_board_path(artifact_dir), {"rows": rows, "by_scenario": cells})


def _commit_partial(artifact_dir: Path) -> None:
    rows, cells = _load_partial(artifact_dir)
    if not rows and not cells and not partial_board_path(artifact_dir).is_file():
        return
    path = board_path(artifact_dir)
    existing: dict[str, Any] = {}
    if path.is_file():
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            raw = None
        if isinstance(raw, dict):
            existing = dict(raw)
    existing["rows"] = rows
    existing["by_scenario"] = cells
    _write_json(path, existing)
    _discard_partial(artifact_dir)
    from payloq_benchmark.ranking import best_by_scenario

    from payloq_api.services.judge_config import write_pins

    write_pins(
        artifact_dir,
        {item["scenario_id"]: item["model"] for item in best_by_scenario(cells)},
    )


def _discard_partial(artifact_dir: Path) -> None:
    partial_board_path(artifact_dir).unlink(missing_ok=True)


def _safe(model: str) -> str:
    cleaned = "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in model)
    return cleaned[:80] or "model"


def _now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()
