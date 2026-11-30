"""§4 chat demo over a stored generation run."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from payloq_api.config import Settings
from payloq_api.models import GenerationRun
from payloq_llm.answer_model import require_named_model, resolve_configured_model
from payloq_llm.chat_demo import (
    ChatDemoResult,
    build_chat_figures,
    list_demo_presets,
    run_chat_demo,
    suggest_followup_questions,
)
from payloq_llm.defaults import DEFAULT_OLLAMA_HOST, DEFAULT_OLLAMA_MODEL
from payloq_schemas.models import (
    CashAndInvoices,
    GeneratorInput,
    MonthlyReports,
    ScenarioPack,
)


def resolve_run_chat_llm(
    run: GenerationRun,
    settings: Settings,
    *,
    llm_override: str | None = None,
    ollama_model_override: str | None = None,
) -> tuple[str, str]:
    """
    Pick adapter + model for chat.

    Preset questions and free-form questions both call this. The names are the
    real adapter and model. A missing model is an error.
    Tests may pass ``llm_override="stub"``.
    """
    if llm_override == "stub":
        return require_named_model("stub", "stub")
    if llm_override == "ollama":
        model = ollama_model_override or run.llm_model or settings.ollama_model or DEFAULT_OLLAMA_MODEL
        return require_named_model("ollama", model)
    if llm_override:
        raise ValueError(f"Unknown LLM adapter: {llm_override}")

    adapter = (run.llm_adapter or "").split("->")[0].strip().lower()
    if adapter == "stub":
        return require_named_model("stub", "stub")
    if adapter in {"", "none"}:
        # Legacy rows: same configured model a from-text answer would use.
        return resolve_configured_model(settings)
    model = ollama_model_override or run.llm_model or settings.ollama_model or DEFAULT_OLLAMA_MODEL
    return require_named_model(adapter, model)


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
    resolved_llm, resolved_model = resolve_run_chat_llm(
        run,
        settings,
        llm_override=llm,
        ollama_model_override=ollama_model,
    )
    # A missing model is an error. Do not silently answer with another model.
    block_stub_fallback = no_fallback_stub or resolved_llm != "stub"
    return run_chat_demo(
        pack,
        question=question,
        preset=preset,
        language=language,
        llm=resolved_llm,
        ollama_model=resolved_model,
        ollama_host=ollama_host or settings.ollama_host or DEFAULT_OLLAMA_HOST,
        ollama_timeout=settings.ollama_timeout,
        no_fallback_stub=block_stub_fallback,
    )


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
    figures = build_chat_figures(pack)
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
        "fallback_note": result.fallback_note,
        "metrics": result.metrics,
    }

