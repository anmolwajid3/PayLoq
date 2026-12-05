"""The full benchmark: the chosen models on every ready-made scenario, one method.

It uses exactly the same scoring as the comparison on Generate
(``model_compare.score_model_on_pack``) and the same side-by-side judge. The only
differences are that it covers every ready-made scenario and seed, and that each
model answers all of its questions before the next model is loaded, so only one
model is in memory at a time.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from pathlib import Path
from statistics import mean
from typing import Any

from payloq_benchmark.pack_summary import build_pack_summary
from payloq_benchmark.ranking import canonical_model, whole_milliseconds
from payloq_benchmark.spotcheck_review import (
    FIXED_SEEDS,
    ready_made_scenario_ids,
    scenario_language,
)
from payloq_generator.engine import generate_pack, load_input
from payloq_llm.adapters import get_adapter, ollama_loaded_models, ollama_unload
from payloq_llm.answer_checker import attach_week_tables
from payloq_llm.cloud_anthropic import mask_secrets

from payloq_api.services import model_compare as mc

logger = logging.getLogger(__name__)

QUICK_SEEDS: tuple[int, ...] = (42,)
DEPTHS = {"quick": QUICK_SEEDS, "full": FIXED_SEEDS}
# "scenario": each scenario is asked in its own language. "both": every scenario
# is asked in Finnish and in English, and each language gets its own score.
LANGUAGE_MODES = ("scenario", "both")
BOTH_LANGUAGES = ("fi", "en")

_SCORE_KEYS = (
    "parameter_score",
    "reading_score",
    "mom_score",
    "interpretation_score",
    "interpretation_code_score",
    "fi_quality_score",
    "judge_score",
    "composite_score",
)

Progress = Callable[[dict[str, Any]], None]


def seeds_for(depth: str | None) -> tuple[int, ...]:
    return DEPTHS.get(str(depth or "full"), FIXED_SEEDS)


def build_packs(
    repo_root: Path, seeds: tuple[int, ...], languages: str = "scenario"
) -> list[dict[str, Any]]:
    """Every ready-made scenario at every seed (and language), built by code."""
    packs: list[dict[str, Any]] = []
    for scenario_id in ready_made_scenario_ids(Path(repo_root)):
        inp = load_input(Path(repo_root) / "scenarios" / scenario_id / "input.json")
        asked = (
            BOTH_LANGUAGES
            if languages == "both"
            else (scenario_language(Path(repo_root), scenario_id),)
        )
        for seed in seeds:
            pack = generate_pack(inp, seed=int(seed))
            summary = attach_week_tables(build_pack_summary(pack), pack)
            for language in asked:
                packs.append(
                    {
                        "scenario_id": scenario_id,
                        "seed": int(seed),
                        "language": language,
                        "pack": pack,
                        "summary": summary,
                        "description_fi": inp.scenario_description.fi or "",
                        "description_en": inp.scenario_description.en or "",
                        "options": {**inp.options.model_dump(), "language": language},
                    }
                )
    return packs


def _stopped_row(model: str, kind: str, notes: str) -> dict[str, Any]:
    row: dict[str, Any] = {key: None for key in _SCORE_KEYS}
    row.update(
        {
            "model": model,
            "status": "timeout" if kind == "timeout" else "failed",
            "timeout": kind == "timeout",
            "excluded_from_ranking": True,
            "_stop_kind": kind,
            "notes": notes,
            "skipped_after_stop": True,
        }
    )
    return row


def run_matrix(
    *,
    repo_root: Path,
    models: list[str],
    host: str,
    seeds: tuple[int, ...],
    use_judge: bool,
    timeout_s: float | None = None,
    on_progress: Progress | None = None,
    adapter_factory: Callable[[str], Any] | None = None,
    judge_factory: Callable[[Any], Any] | None = None,
    unload: bool = True,
    languages: str = "scenario",
    reference: bool = False,
    reference_factory: Callable[[], Any] | None = None,
) -> dict[str, Any]:
    """Score ``models`` on every pack, then let the judge compare each pack's answers.

    With ``reference`` a cloud model (the one chosen as judge on Scorecards) answers
    the same questions as a reference point. It is scored the same way, judged on
    its own so it cannot shift the local models' ratings, and kept out of the
    ranking.
    """
    packs = build_packs(repo_root, seeds, languages)
    models = [tag for tag in models if not mc.is_judge_model(tag)]
    rows: list[dict[str, Any]] = []
    memory: dict[str, dict[str, Any]] = {}
    total = max(1, len(models) * len(packs))
    done = 0

    def tell(**info: Any) -> None:
        if on_progress is not None:
            on_progress({"done": done, "total": total, **info})

    for model in models:
        tell(stage="model", model=model)
        if adapter_factory is not None:
            adapter = adapter_factory(model)
        else:
            adapter = get_adapter(
                "ollama",
                fallback_stub=False,
                model=model,
                host=host,
                timeout_s=timeout_s,
                http_timeout_retries=0,
            )
        stopped: tuple[str, str] | None = None
        for index, item in enumerate(packs):
            if stopped is not None:
                row = _stopped_row(model, *stopped)
            else:
                row = mc.score_model_on_pack(
                    adapter=adapter,
                    model=model,
                    description_fi=item["description_fi"],
                    description_en=item["description_en"],
                    options=item["options"],
                    parameter_key={},
                    pack_summary=item["summary"],
                    language=item["language"],
                )
                if row.get("_stop_kind"):
                    stopped = (str(row["_stop_kind"]), str(row.get("notes") or ""))
                if index == 0 and adapter_factory is None:
                    loaded = [m for m in ollama_loaded_models(host) if m["model"] == model]
                    if loaded:
                        memory[model] = loaded[0]
            row["scenario_id"] = item["scenario_id"]
            row["seed"] = item["seed"]
            row["language"] = item["language"]
            rows.append(row)
            done += 1
            tell(stage="answer", model=model, scenario_id=item["scenario_id"], seed=item["seed"])
        if unload and adapter_factory is None:
            # Free the memory before the next model loads.
            ollama_unload(host, model)

    side_by_side: list[dict[str, Any]] = []
    for item in packs:
        pack_rows = [
            row
            for row in rows
            if row["scenario_id"] == item["scenario_id"]
            and row["seed"] == item["seed"]
            and row["language"] == item["language"]
        ]
        judge_adapter = None
        skip_reason: str | None = None
        if use_judge:
            try:
                if judge_factory is not None:
                    judge_adapter = judge_factory(item["pack"])
                else:
                    sid = mc.judge_scenario_id(item["pack"])
                    if sid is None:
                        skip_reason = mc.NOT_SYNTHETIC_REASON
                    else:
                        judge_adapter = mc._product_judge_adapter(sid)
            except Exception as exc:  # noqa: BLE001
                skip_reason = mask_secrets(f"judge unavailable: {exc}")
        else:
            skip_reason = mc.JUDGE_NOT_CHOSEN_REASON
        if judge_adapter is not None:
            tell(stage="judge", scenario_id=item["scenario_id"], seed=item["seed"])
        result = mc._apply_side_by_side(
            pack_rows,
            judge_adapter=judge_adapter,
            judge_skip=skip_reason,
            pack_summary=item["summary"],
            language=item["language"],
        )
        result["scenario_id"] = item["scenario_id"]
        result["seed"] = item["seed"]
        result["language"] = item["language"]
        side_by_side.append(result)

    reference_result = (
        _run_reference(packs, factory=reference_factory, use_judge=use_judge, tell=tell)
        if reference
        else None
    )

    for row in rows:
        reason = mc.failure_reason(row, timeout_s=mc._effective_timeout(timeout_s))
        if reason:
            row["failure_reason_en"], row["failure_reason_fi"] = reason
        row["question"] = row.pop("_question", None)
        row["answer_raw"] = row.pop("_interpretation_raw", None)
        row.pop("_stop_kind", None)

    return {
        "models": models,
        "seeds": list(seeds),
        "scenarios": sorted({item["scenario_id"] for item in packs}),
        "languages": languages,
        "rows": rows,
        "side_by_side": side_by_side,
        "by_model": [summarize_model(model, rows, memory.get(model)) for model in models],
        "by_scenario": scenario_cells(rows),
        "judge_used": bool(use_judge),
        "reference": reference_result,
    }


def _reference_adapter(scenario_id: str | None) -> Any:
    """The model chosen as judge on Scorecards, through OpenRouter, for one scenario."""
    from payloq_llm.cloud_anthropic import build_product_cloud_adapter

    from payloq_api.config import get_settings
    from payloq_api.services.judge_config import race_judge_settings

    name, _instructions, provider = race_judge_settings(get_settings().artifact_dir)
    return build_product_cloud_adapter(model=name, provider_model=provider, scenario_id=scenario_id)


def _run_reference(
    packs: list[dict[str, Any]],
    *,
    factory: Callable[[], Any] | None,
    use_judge: bool,
    tell: Callable[..., None],
) -> dict[str, Any]:
    """The cloud reference answers every pack. Its rows never enter the ranking."""
    rows: list[dict[str, Any]] = []
    name = "cloud reference"
    try:
        adapter = factory() if factory is not None else _reference_adapter(None)
        name = str(getattr(adapter, "model", None) or name)
    except Exception as exc:  # noqa: BLE001 - no key or no access: say so, run the rest
        logger.warning("cloud reference unavailable: %s", mask_secrets(str(exc)))
        no_key = "key" in str(exc).lower()
        return {
            "model": name,
            "status": "unavailable",
            "reason": (
                "The cloud reference could not be used: no OpenRouter key is set."
                if no_key
                else "The cloud reference could not be used: the cloud service did not answer."
            ),
            "reason_fi": (
                "Pilvivertailukohtaa ei voitu käyttää: OpenRouter-avainta ei ole asetettu."
                if no_key
                else "Pilvivertailukohtaa ei voitu käyttää: pilvipalvelu ei vastannut."
            ),
        }
    cost = 0.0
    for item in packs:
        sid = mc.judge_scenario_id(item["pack"])
        tell(stage="reference", model=name, scenario_id=item["scenario_id"], seed=item["seed"])
        if sid is None:
            continue  # the cloud only ever sees the ready-made synthetic scenarios
        if hasattr(adapter, "bind_scenario"):
            adapter.bind_scenario(sid)
        before = float(getattr(adapter, "cost_eur_total", 0.0) or 0.0)
        row = mc.score_model_on_pack(
            adapter=adapter,
            model=name,
            description_fi=item["description_fi"],
            description_en=item["description_en"],
            options=item["options"],
            parameter_key={},
            pack_summary=item["summary"],
            language=item["language"],
        )
        cost += float(getattr(adapter, "cost_eur_total", 0.0) or 0.0) - before
        judge_adapter = None
        skip = mc.JUDGE_NOT_CHOSEN_REASON
        if use_judge:
            try:
                judge_adapter = mc._product_judge_adapter(sid)
            except Exception as exc:  # noqa: BLE001
                skip = mask_secrets(f"judge unavailable: {exc}")
        mc._apply_side_by_side(
            [row],
            judge_adapter=judge_adapter,
            judge_skip=skip,
            pack_summary=item["summary"],
            language=item["language"],
        )
        row["scenario_id"] = item["scenario_id"]
        row["seed"] = item["seed"]
        row["language"] = item["language"]
        row["question"] = row.pop("_question", None)
        row["answer_raw"] = row.pop("_interpretation_raw", None)
        row.pop("_stop_kind", None)
        row["reference"] = True
        rows.append(row)
        if row.get("status") != "ok":
            break  # a refused or failed cloud call: stop spending on it
    summary = summarize_model(name, rows)
    summary.update(
        {
            "reference": True,
            "status": "ok" if rows and all(r.get("status") == "ok" for r in rows) else "partial",
            "cost_eur": round(cost, 4),
            "rows": rows,
        }
    )
    return summary


def _avg(values: list[Any]) -> float | None:
    numbers = [float(v) for v in values if isinstance(v, (int, float)) and not isinstance(v, bool)]
    return round(mean(numbers), 4) if numbers else None


def summarize_model(
    model: str, rows: list[dict[str, Any]], memory: dict[str, Any] | None = None
) -> dict[str, Any]:
    """One board row per model: averages over every pack it finished."""
    mine = [row for row in rows if row.get("model") == model]
    ok = [row for row in mine if row.get("status") == "ok"]
    timed_out = any(row.get("timeout") for row in mine)
    failed = [row for row in mine if row.get("status") != "ok"]
    out: dict[str, Any] = {"model": canonical_model(model), "runs": len(ok)}
    if not ok:
        first = failed[0] if failed else {}
        out.update(
            {
                "timeout": timed_out,
                "run_status": "timed_out" if timed_out else "failed",
                "excluded_from_ranking": True,
                "error": first.get("failure_reason_en") or first.get("notes"),
            }
        )
        return out
    for key in _SCORE_KEYS:
        out[key] = _avg([row.get(key) for row in ok])
    out["composite"] = out.pop("composite_score")
    latencies = [row.get("latency_ms") for row in ok]
    avg_latency = _avg(latencies)
    out["latency_ms"] = whole_milliseconds(avg_latency) if avg_latency is not None else None
    tokens_in = sum(int(row.get("tokens_in") or 0) for row in ok)
    tokens_out = sum(int(row.get("tokens_out") or 0) for row in ok)
    out["tokens_in"] = tokens_in
    out["tokens_out"] = tokens_out
    out["tokens_total"] = tokens_in + tokens_out
    out["tokens_per_answer_set"] = round((tokens_in + tokens_out) / len(ok))
    out["failure_count"] = len(failed) + sum(1 for row in ok if row.get("answer_flag"))
    out["flagged_answer_count"] = sum(1 for row in ok if row.get("answer_flag"))
    out["judge_cap_count"] = sum(int(row.get("judge_cap_count") or 0) for row in ok)
    out["failed_judge_count"] = sum(int(row.get("failed_judge_count") or 0) for row in ok)
    out["withheld_answer_count"] = sum(1 for row in ok if row.get("answer_rejected"))
    # Each language on its own (work order: Finnish is evaluated separately).
    for language in BOTH_LANGUAGES:
        in_language = [row for row in ok if row.get("language") == language]
        out[f"composite_{language}"] = _avg([row.get("composite_score") for row in in_language])
        out[f"interpretation_{language}"] = _avg(
            [row.get("interpretation_score") for row in in_language]
        )
        out[f"runs_{language}"] = len(in_language)
    if failed:
        # Part of the questions could not be answered (stopped after a timeout, out of
        # memory, server error): the averages above would flatter the model.
        out["excluded_from_ranking"] = True
        out["timeout"] = timed_out
        out["run_status"] = "timed_out" if timed_out else "failed"
        out["error"] = failed[0].get("failure_reason_en") or failed[0].get("notes")
    if memory:
        out["resource_use"] = {
            "memory_gb": round(memory.get("memory_bytes", 0) / 1024**3, 2),
            "gpu_memory_gb": round(memory.get("gpu_memory_bytes", 0) / 1024**3, 2),
            "tokens_total": tokens_in + tokens_out,
        }
    else:
        out["resource_use"] = {"tokens_total": tokens_in + tokens_out}
    return out


def scenario_cells(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Average overall score per model and scenario."""
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in rows:
        if row.get("status") != "ok":
            continue
        grouped.setdefault((str(row["model"]), str(row["scenario_id"])), []).append(row)
    cells: list[dict[str, Any]] = []
    for (model, scenario_id), group in sorted(grouped.items()):
        latency = _avg([row.get("latency_ms") for row in group])
        cells.append(
            {
                "model": canonical_model(model),
                "scenario_id": scenario_id,
                "composite": _avg([row.get("composite_score") for row in group]),
                "latency_ms": float(whole_milliseconds(latency)) if latency is not None else None,
            }
        )
    return cells


def answers_path(artifact_dir: Path) -> Path:
    return Path(artifact_dir) / "scorecards" / "benchmark_answers.json"


def save_answers(artifact_dir: Path, result: dict[str, Any], meta: dict[str, Any]) -> None:
    """Every answer, with its scores, for Spot-check and the results report."""
    keep = (
        "model",
        "scenario_id",
        "seed",
        "language",
        "status",
        "question",
        "interpretation_answer",
        "answer_raw",
        "answer_rejected",
        "answer_flag",
        "probe_answers",
        "predicted_parameters",
        "parameter_field_scores",
        "score_rationale",
        "judge_notes",
        "judge_axes",
        "side_by_side_rank",
        "latency_ms",
        "tokens_in",
        "tokens_out",
        "failure_reason_en",
        "failure_reason_fi",
        *_SCORE_KEYS,
    )
    rows = [{key: row.get(key) for key in keep} for row in result.get("rows") or []]
    reference = result.get("reference")
    if isinstance(reference, dict):
        reference = {
            **{key: value for key, value in reference.items() if key != "rows"},
            "rows": [
                {key: row.get(key) for key in keep} for row in reference.get("rows") or []
            ],
        }
    payload = {
        **meta,
        "models": result.get("models"),
        "seeds": result.get("seeds"),
        "scenarios": result.get("scenarios"),
        "languages": result.get("languages") or "scenario",
        "judge_used": result.get("judge_used"),
        "side_by_side": result.get("side_by_side"),
        "rows": rows,
        "reference": reference,
    }
    path = answers_path(artifact_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False, default=str) + "\n", "utf-8")
    tmp.replace(path)


def load_answers(artifact_dir: Path) -> dict[str, Any]:
    path = answers_path(artifact_dir)
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return raw if isinstance(raw, dict) else {}
