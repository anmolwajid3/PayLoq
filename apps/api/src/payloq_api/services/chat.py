"""§4 chat demo over a stored generation run."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, NamedTuple

from payloq_api.config import Settings
from payloq_api.models import GenerationRun
from payloq_api.services.model_compare import JUDGE_NAME, is_judge_model, load_comparison
from payloq_llm.answer_model import ModelUnavailable, require_named_model
from payloq_llm.chat_demo import (
    ChatDemoResult,
    build_chat_figures,
    list_demo_presets,
    run_chat_demo,
    suggest_followup_questions,
)
from payloq_llm.defaults import DEFAULT_OLLAMA_HOST
from payloq_schemas.models import (
    CashAndInvoices,
    GeneratorInput,
    MonthlyReports,
    ScenarioPack,
)


class ChatModelChoice(NamedTuple):
    adapter: str
    model: str
    source: str
    recommended_model: str | None
    override: bool


def benchmark_recommendation(
    run: GenerationRun, artifact_dir: Path | None = None
) -> str | None:
    """Chat default (work order: the chat uses the best model).

    In order: a model pinned for this scenario by the user; the best model of the
    benchmark (Scorecards), which compares models on every scenario; the winner of
    this run's own three-model comparison.
    """

    def _usable(name: str | None) -> str | None:
        name = str(name or "").strip()
        if not name or name.lower() in {"none", "null", "stub"}:
            return None
        if is_judge_model(name) or name == JUDGE_NAME:
            return None
        return name

    if artifact_dir is not None:
        from payloq_api.services.judge_config import pin_for

        summary = run.pack_summary if isinstance(run.pack_summary, dict) else {}
        options = summary.get("options") if isinstance(summary.get("options"), dict) else {}
        scenario = str(summary.get("scenario") or options.get("scenario_id") or "").strip()
        pinned = _usable(pin_for(artifact_dir, scenario))
        if pinned:
            return pinned
        leader = _usable(_scorecard_leader(artifact_dir))
        if leader:
            return leader
    payload = load_comparison(getattr(run, "artifact_dir", None))
    return _usable((payload or {}).get("recommended_model"))


def _scorecard_leader(artifact_dir: Path) -> str | None:
    """Top-ranked model on the stored scorecard board, when a race has been run."""
    from payloq_benchmark.ranking import select_top_ranked

    from payloq_api.services.scorecards import load_rows

    rows, _error = load_rows(artifact_dir)
    if not rows:
        return None
    try:
        ranked = select_top_ranked(rows)
    except Exception:  # noqa: BLE001 - a malformed board means no recommendation
        return None
    for row in ranked:
        name = str(row.get("model") or "").strip()
        usable = name and name.lower() not in {"none", "null", "stub"}
        if usable and not is_judge_model(name) and name != JUDGE_NAME:
            return name
    return None


def resolve_run_chat_llm(
    run: GenerationRun,
    settings: Settings,
    *,
    llm_override: str | None = None,
    ollama_model_override: str | None = None,
) -> ChatModelChoice:
    """
    Pick adapter + model for chat.

    The default is the benchmark recommendation. A user override is allowed and
    marked. There is no silent fallback to a template, the generate-time model,
    or another tag. A missing model is an error.
    Tests may pass ``llm_override="stub"``, which is an explicit override.
    """
    store = getattr(settings, "artifact_dir", None)
    recommended = benchmark_recommendation(run, store)
    override_tag = (ollama_model_override or "").strip()

    if llm_override == "stub":
        adapter, model = require_named_model("stub", "stub")
        return ChatModelChoice(adapter, model, "override", recommended, True)
    if llm_override not in {None, "", "ollama"}:
        raise ValueError(f"Unknown LLM adapter: {llm_override}")
    if override_tag:
        if is_judge_model(override_tag):
            raise ModelUnavailable("The judge is not a chat model.")
        adapter, model = require_named_model("ollama", override_tag)
        return ChatModelChoice(adapter, model, "override", recommended, True)
    if not recommended:
        raise ModelUnavailable("No benchmark recommendation is available.")
    adapter, model = require_named_model("ollama", recommended)
    return ChatModelChoice(adapter, model, "recommendation", recommended, False)


def load_pack_from_run(run: GenerationRun) -> ScenarioPack:
    if not run.artifact_dir:
        raise FileNotFoundError("Run has no artifact directory")
    root = Path(run.artifact_dir)
    pack = ScenarioPack(
        input=GeneratorInput.model_validate_json(
            (root / "input.json").read_text(encoding="utf-8")
        ),
        monthly_reports=MonthlyReports.model_validate_json(
            (root / "monthly_reports.json").read_text(encoding="utf-8")
        ),
        cash_and_invoices=CashAndInvoices.model_validate_json(
            (root / "cash_and_invoices.json").read_text(encoding="utf-8")
        ),
    )
    return pack


CLIENT_FORMAT_FILES = (
    "financial_statement.json",
    "accounts_receivable.json",
    "accounts_payable.json",
    "cashflow_forecast.json",
    "creditor_report.json",
    "slump_warning.json",
)


def load_client_files(run: GenerationRun) -> dict[str, Any]:
    """Client-format files the run has (pilot). Missing or unreadable files are left out."""
    if not run.artifact_dir:
        return {}
    root = Path(run.artifact_dir)
    out: dict[str, Any] = {}
    for name in CLIENT_FORMAT_FILES:
        path = root / name
        if not path.is_file():
            continue
        try:
            out[name] = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
    return out


def chat_on_run(
    run: GenerationRun,
    settings: Settings,
    *,
    question: str | None = None,
    preset: str | None = None,
    language: str = "fi",
    llm: str | None = None,
    ollama_model: str | None = None,
    ollama_host: str | None = None,
    no_fallback_stub: bool = False,
) -> ChatDemoResult:
    pack = load_pack_from_run(run)
    client_files = load_client_files(run)
    choice = resolve_run_chat_llm(
        run,
        settings,
        llm_override=llm,
        ollama_model_override=ollama_model,
    )
    # A missing model is an error. Do not silently answer with another model.
    block_stub_fallback = no_fallback_stub or choice.adapter != "stub"
    result = run_chat_demo(
        pack,
        question=question,
        preset=preset,
        language=language,
        llm=choice.adapter,
        ollama_model=choice.model,
        ollama_host=ollama_host or settings.ollama_host or DEFAULT_OLLAMA_HOST,
        ollama_timeout=settings.ollama_timeout,
        no_fallback_stub=block_stub_fallback,
        client_files=client_files,
    )
    if result.fallback_note and choice.adapter != "stub":
        raise ModelUnavailable("No model is available.")
    if (result.llm_model or "") != choice.model:
        raise ModelUnavailable("No model is available.")
    result.model_source = choice.source
    result.recommended_model = choice.recommended_model
    result.model_override = choice.override
    return result


def demo_presets_payload(language: str = "fi") -> list[dict[str, str]]:
    return list_demo_presets(language)


def suggestions_for_run(
    run: GenerationRun,
    *,
    language: str = "fi",
    prior_questions: list[str] | None = None,
    limit: int = 4,
) -> list[dict[str, str]]:
    pack = load_pack_from_run(run)
    figures = build_chat_figures(pack, load_client_files(run))
    return suggest_followup_questions(
        figures,
        prior_questions=prior_questions,
        language=language,
        limit=limit,
    )


def result_to_dict(result: ChatDemoResult, *, llm_model: str | None = None) -> dict[str, Any]:
    adapter, model = require_named_model(result.llm_adapter, llm_model or result.llm_model)
    return {
        "question": result.question,
        "answer": result.answer,
        "figures": result.figures,
        "preset": result.preset,
        "llm_adapter": adapter,
        "llm_model": model,
        "model_source": getattr(result, "model_source", None),
        "recommended_model": getattr(result, "recommended_model", None),
        "model_override": bool(getattr(result, "model_override", False)),
        "fallback_note": result.fallback_note,
        "metrics": result.metrics,
    }

