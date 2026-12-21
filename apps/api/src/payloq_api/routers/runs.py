"""Generate packs and fetch run artifacts."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from fastapi.responses import FileResponse
from payloq_llm.adapters import list_ollama_models
from payloq_llm.answer_checker import AnswerRejected
from payloq_llm.answer_model import ModelUnavailable, public_llm_fields
from payloq_llm.defaults import DEFAULT_COMPARE_MODELS, UI_SUGGESTED_OLLAMA_TAGS
from payloq_validate.plain_text import with_plain_titles
from sqlalchemy import String, cast, or_
from sqlmodel import Session, col, select

from payloq_api.auth import get_current_user
from payloq_api.config import Settings, get_settings
from payloq_api.db import get_session
from payloq_api.models import GenerationRun, Scenario, User
from payloq_api.schemas import (
    ChatPresetOut,
    ChatRequest,
    ChatResponse,
    ChatSuggestionsRequest,
    GenerateFromTextRequest,
    GeneratePresetRequest,
    OllamaModelOut,
    OllamaModelsResponse,
    RunListOut,
    RunOut,
    RunProgressOut,
)
from payloq_api.services.chat import (
    benchmark_recommendation,
    chat_on_run,
    demo_presets_payload,
    resolve_run_chat_llm,
    result_to_dict,
    suggestions_for_run,
)
from payloq_api.services.chat_log import append_chat_entry, clear_chat_log, load_chat_log
from payloq_api.services.model_jobs import ModelJobBusy, bind_job, finish_job, start_job
from payloq_api.services.generate import (
    artifacts_for_run,
    create_from_text_run,
    create_preset_run,
    execute_from_text_job,
    execute_preset_job,
    run_from_text,
    run_preset,
)
from payloq_api.services.intended_failure import intended_failure, strip_internal_markers
from payloq_api.services.model_compare import load_comparison
from payloq_api.services.preset_overrides import OverrideError, apply_overrides
from payloq_api.services.progress import load_progress

router = APIRouter(tags=["runs"])


def _scenario_slug(run: GenerationRun, explicit: str | None = None) -> str | None:
    if explicit and explicit.strip():
        return explicit.strip()
    summary = run.pack_summary if isinstance(run.pack_summary, dict) else {}
    raw = summary.get("scenario")
    if isinstance(raw, str) and raw.strip():
        return raw.strip()
    return None


def _run_out(run: GenerationRun, *, scenario_slug: str | None = None) -> RunOut:
    raw = load_progress(run.artifact_dir)
    progress = RunProgressOut(**raw) if raw else None
    adapter, model = public_llm_fields(run.llm_adapter, run.llm_model)
    intended = intended_failure(run.artifact_dir, run.validation_json)
    return RunOut(
        id=run.id or 0,
        scenario_id=run.scenario_id,
        scenario_slug=_scenario_slug(run, scenario_slug),
        source=run.source,
        llm_adapter=adapter,
        llm_model=model,
        llm_fallback_note=run.llm_fallback_note,
        seed=run.seed,
        status=run.status,
        # A failure that is the point of a test scenario is not an error.
        error_message=None if intended else run.error_message,
        intended_failure=intended,
        artifact_dir=run.artifact_dir,
        validation_ok=run.validation_ok,
        validation_json=with_plain_titles(run.validation_json),
        pack_summary=strip_internal_markers(run.pack_summary),
        from_text=run.from_text,
        created_at=run.created_at,
        artifacts=artifacts_for_run(run),
        comparison=load_comparison(run.artifact_dir),
        progress=progress,
    )


def _like(needle: str):
    escaped = needle.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped.lower()}%"


def _contains(column, needle: str):
    from sqlalchemy import func

    return func.lower(func.coalesce(column, "")).like(needle, escape="\\")


@router.get("/runs", response_model=RunListOut)
def list_runs(
    _: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
    scenario: str | None = None,
    status: str | None = None,
    model: str | None = None,
    source: str | None = None,
    seed: int | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    q: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> RunListOut:
    """Filterable run list. Pagination is limit/offset over the filtered set."""
    from sqlalchemy import func

    limit = min(max(int(limit), 1), 200)
    offset = max(int(offset), 0)
    joined = select(GenerationRun).outerjoin(Scenario, GenerationRun.scenario_id == Scenario.id)
    filters = []
    slug = (scenario or "").strip().lower()
    if slug:
        pack_slug = func.lower(
            func.coalesce(GenerationRun.pack_summary["scenario"].as_string(), "")
        )
        filters.append(or_(func.lower(func.coalesce(Scenario.slug, "")) == slug, pack_slug == slug))
    if status and status.strip():
        filters.append(GenerationRun.status == status.strip())
    if model and model.strip():
        filters.append(GenerationRun.llm_model == model.strip())
    if source and source.strip():
        filters.append(GenerationRun.source == source.strip())
    if seed is not None:
        filters.append(GenerationRun.seed == seed)
    if date_from is not None:
        start = datetime.combine(date_from, time.min, tzinfo=UTC)
        filters.append(GenerationRun.created_at >= start)
    if date_to is not None:
        end = datetime.combine(date_to + timedelta(days=1), time.min, tzinfo=UTC)
        filters.append(GenerationRun.created_at < end)
    needle = (q or "").strip().lower()
    if needle:
        pattern = _like(needle)
        filters.append(
            or_(
                cast(GenerationRun.id, String).like(pattern, escape="\\"),
                _contains(GenerationRun.source, pattern),
                _contains(GenerationRun.status, pattern),
                _contains(GenerationRun.llm_adapter, pattern),
                _contains(GenerationRun.llm_model, pattern),
                _contains(GenerationRun.from_text, pattern),
                _contains(GenerationRun.error_message, pattern),
                _contains(Scenario.slug, pattern),
                _contains(GenerationRun.pack_summary["scenario"].as_string(), pattern),
            )
        )
    filtered = joined.where(*filters) if filters else joined
    count_from = (
        select(func.count(func.distinct(GenerationRun.id)))
        .select_from(GenerationRun)
        .outerjoin(Scenario, GenerationRun.scenario_id == Scenario.id)
    )
    if filters:
        count_from = count_from.where(*filters)
    total = int(session.scalar(count_from) or 0)
    rows = session.exec(
        filtered.order_by(GenerationRun.id.desc()).offset(offset).limit(limit)
    ).all()
    ids = [row.scenario_id for row in rows if row.scenario_id]
    slug_by_id: dict[int, str] = {}
    if ids:
        found = session.exec(select(Scenario).where(col(Scenario.id).in_(ids))).all()
        slug_by_id = {row.id: row.slug for row in found if row.id is not None}
    raw_models = session.exec(select(GenerationRun.llm_model).distinct()).all()
    model_names: set[str] = set()
    for item in raw_models:
        text = item[0] if isinstance(item, tuple) else item
        if isinstance(text, str) and text.strip():
            model_names.add(text.strip())
    models = sorted(model_names)
    return RunListOut(
        items=[
            _run_out(
                row,
                scenario_slug=slug_by_id.get(row.scenario_id) if row.scenario_id else None,
            )
            for row in rows
        ],
        total=total,
        limit=limit,
        offset=offset,
        models=models,
    )


@router.get("/runs/{run_id}", response_model=RunOut)
def get_run(
    run_id: int,
    _: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> RunOut:
    run = session.get(GenerationRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")
    out = _run_out(run)
    out.chat_recommended_model = benchmark_recommendation(run, settings.artifact_dir)
    out.chat_default_model = settings.ollama_model or None
    return out


@router.delete("/runs/{run_id}")
def delete_run(
    run_id: int,
    _: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> dict[str, bool]:
    """Remove a generation run row (and best-effort artifact directory)."""
    import shutil

    run = session.get(GenerationRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")
    artifact = run.artifact_dir
    session.delete(run)
    session.commit()
    if artifact:
        try:
            path = Path(artifact)
            if path.is_dir() and "run_" in path.name:
                shutil.rmtree(path, ignore_errors=True)
        except Exception:  # noqa: BLE001
            pass
    return {"deleted": True}


@router.post("/generate/preset", response_model=RunOut)
def generate_preset(
    body: GeneratePresetRequest,
    background_tasks: BackgroundTasks,
    _: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> RunOut:
    scenario = session.exec(select(Scenario).where(Scenario.slug == body.scenario_slug)).first()
    if scenario is None:
        raise HTTPException(status_code=404, detail=f"Scenario '{body.scenario_slug}' not found")
    try:
        return _generate_preset(body, background_tasks, session, settings, scenario)
    except ModelUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


def _generate_preset(body, background_tasks, session, settings, scenario) -> RunOut:
    input_json, changes = None, []
    if body.overrides:
        try:
            input_json, changes = apply_overrides(
                scenario.input_json,
                body.overrides,
                scale_money_to_size=body.scale_money_to_size,
            )
        except OverrideError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        if not changes:
            input_json = None
    kwargs = dict(
        seed=body.seed,
        write_xlsx=body.write_xlsx,
        output=body.output.model_dump() if body.output else None,
        compare=body.compare,
        compare_models=body.compare_models,
        judge=body.judge,
        language=body.language,
        input_json=input_json,
        changes=changes,
    )
    if body.background:
        run = create_preset_run(
            session, settings, scenario=scenario, seed=body.seed
        )
        background_tasks.add_task(
            execute_preset_job,
            run.id,
            scenario.id,
            **kwargs,
        )
        return _run_out(run)
    run = run_preset(session, settings, scenario=scenario, **kwargs)
    return _run_out(run)


@router.post("/generate/from-text", response_model=RunOut)
def generate_from_text(
    body: GenerateFromTextRequest,
    background_tasks: BackgroundTasks,
    _: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> RunOut:
    try:
        return _generate_from_text(body, background_tasks, session, settings)
    except ModelUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ModelJobBusy as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


def _background_from_text(job_id: str, run_id: int, **kwargs: Any) -> None:
    bind_job(job_id)
    try:
        execute_from_text_job(run_id, **kwargs)
    finally:
        bind_job(None)
        finish_job(job_id)


def _generate_from_text(body, background_tasks, session, settings) -> RunOut:
    kwargs = dict(
        text=body.text,
        llm=body.llm,
        language=body.language,
        industry=body.industry,
        company_size=body.company_size,
        months=body.months,
        seed=body.seed,
        write_xlsx=body.write_xlsx,
        output=body.output.model_dump() if body.output else None,
        ollama_model=body.ollama_model,
        ollama_host=body.ollama_host,
        save_as_slug=body.save_as_slug,
        compare=body.compare,
        compare_models=body.compare_models,
        judge=body.judge,
    )
    job_id = start_job("generation", "Generation from text", stoppable=True)
    handed_off = False
    try:
        if body.background:
            run = create_from_text_run(
                session,
                settings,
                text=body.text,
                llm=body.llm,
                ollama_model=body.ollama_model,
                seed=body.seed,
            )
            background_tasks.add_task(_background_from_text, job_id, run.id, **kwargs)
            handed_off = True
            return _run_out(run)
        bind_job(job_id)
        try:
            run = run_from_text(session, settings, **kwargs)
        finally:
            bind_job(None)
        return _run_out(run)
    finally:
        if not handed_off:
            finish_job(job_id)


@router.get("/llm/models", response_model=OllamaModelsResponse)
def llm_models(
    _: Annotated[User, Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> OllamaModelsResponse:
    """List local Ollama models (``/api/tags``). Web Generate uses this for Ollama tags."""
    payload = list_ollama_models(settings.ollama_host)
    return OllamaModelsResponse(
        available=bool(payload.get("available")),
        host=str(payload.get("host") or settings.ollama_host),
        models=[OllamaModelOut(**m) for m in (payload.get("models") or [])],
        error=payload.get("error"),
        recommended=list(UI_SUGGESTED_OLLAMA_TAGS),
        compare_shortlist=list(DEFAULT_COMPARE_MODELS),
        default_model=settings.ollama_model or None,
    )


@router.get("/chat/presets", response_model=list[ChatPresetOut])
def chat_presets(
    _: Annotated[User, Depends(get_current_user)],
    language: Literal["fi", "en"] = "fi",
) -> list[ChatPresetOut]:
    return [ChatPresetOut(**row) for row in demo_presets_payload(language)]


@router.post("/runs/{run_id}/chat/suggestions", response_model=list[ChatPresetOut])
def chat_suggestions(
    run_id: int,
    body: ChatSuggestionsRequest,
    _: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> list[ChatPresetOut]:
    """Dynamic follow-ups from prior questions + this run's code figures."""
    run = session.get(GenerationRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")
    if run.status != "ok" or not run.artifact_dir:
        raise HTTPException(status_code=400, detail="Run has no usable artifacts")
    try:
        rows = suggestions_for_run(
            run,
            language=body.language,
            prior_questions=body.prior_questions,
            limit=body.limit,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return [ChatPresetOut(**row) for row in rows]


@router.post("/runs/{run_id}/chat", response_model=ChatResponse)
def chat_run(
    run_id: int,
    body: ChatRequest,
    _: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> ChatResponse:
    run = session.get(GenerationRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")
    if run.status != "ok" or not run.artifact_dir:
        raise HTTPException(status_code=400, detail="Run has no usable artifacts")
    if not body.question and not body.preset:
        raise HTTPException(status_code=400, detail="Provide question or preset")
    asked = (body.question or "").strip() or _preset_question(body.preset, body.language)
    model_name = (body.ollama_model or "").strip() or None
    try:
        choice = resolve_run_chat_llm(
            run,
            settings,
            llm_override=body.llm,
            ollama_model_override=body.ollama_model,
        )
        model_name = choice.model
        result = chat_on_run(
            run,
            settings,
            question=body.question,
            preset=body.preset,
            language=body.language,
            llm=body.llm,
            ollama_model=body.ollama_model,
            ollama_host=body.ollama_host,
            no_fallback_stub=body.no_fallback_stub,
        )
    except Exception as exc:  # every failure is logged, then mapped below
        http = _chat_http_error(exc)
        append_chat_entry(
            run.artifact_dir,
            {
                "question": asked,
                "preset": body.preset,
                "language": body.language,
                "status": "withheld" if http.status_code == 422 else "failed",
                "answer": None,
                # The model's text that failed the checks. Kept for review only;
                # it is never returned as an answer (E-12).
                "withheld_draft": exc.answer if isinstance(exc, AnswerRejected) else None,
                "reason": str(http.detail),
                "llm_model": model_name,
            },
        )
        raise http from exc
    payload = result_to_dict(result, llm_model=choice.model)
    append_chat_entry(
        run.artifact_dir,
        {
            "question": payload["question"] or asked,
            "preset": payload.get("preset") or body.preset,
            "language": body.language,
            "status": "answered",
            "answer": payload["answer"],
            "reason": None,
            "llm_adapter": payload["llm_adapter"],
            "llm_model": payload["llm_model"],
            "model_source": payload.get("model_source"),
            "model_override": payload.get("model_override"),
            "fallback_note": payload.get("fallback_note"),
            "figures": payload.get("figures") or {},
        },
    )
    return ChatResponse(**payload)


def _preset_question(preset: str | None, language: str) -> str:
    for row in demo_presets_payload(language):
        if row.get("id") == preset:
            return str(row.get("question") or preset)
    return str(preset or "")


def _chat_http_error(exc: Exception) -> HTTPException:
    if isinstance(exc, HTTPException):
        return exc
    if isinstance(exc, FileNotFoundError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, ModelUnavailable):
        return HTTPException(status_code=503, detail=str(exc))
    if isinstance(exc, AnswerRejected):
        return HTTPException(status_code=422, detail=str(exc))
    if isinstance(exc, RuntimeError):
        text = str(exc).lower()
        if "unavailable" in text or "timed out" in text or "no model" in text:
            return HTTPException(status_code=503, detail="No model is available.")
        return HTTPException(status_code=500, detail=f"Chat failed: {exc}")
    if isinstance(exc, ValueError):
        return HTTPException(status_code=400, detail=str(exc))
    return HTTPException(status_code=500, detail=f"Chat failed: {exc}")


@router.get("/runs/{run_id}/chat/history")
def chat_history(
    run_id: int,
    _: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> dict[str, Any]:
    """Every question asked on this run, oldest first, answered or not."""
    run = session.get(GenerationRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")
    return {"items": load_chat_log(run.artifact_dir)}


@router.delete("/runs/{run_id}/chat/history")
def delete_chat_history(
    run_id: int,
    _: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> dict[str, bool]:
    run = session.get(GenerationRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")
    clear_chat_log(run.artifact_dir)
    return {"ok": True}


@router.get("/runs/{run_id}/artifacts/{filename}/sheets")
def artifact_sheets(
    run_id: int,
    filename: str,
    _: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
) -> dict[str, Any]:
    """Tabs of a run's Excel file (name, size, header row), for the run PDF."""
    run = session.get(GenerationRun, run_id)
    if run is None or not run.artifact_dir:
        raise HTTPException(status_code=404, detail="Run or artifacts not found")
    safe = Path(filename).name
    path = Path(run.artifact_dir) / safe
    if not safe.endswith(".xlsx") or not path.is_file():
        raise HTTPException(status_code=404, detail="Excel artifact not found")
    from openpyxl import load_workbook

    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        sheets = []
        for ws in wb.worksheets:
            rows = [r for r in ws.iter_rows(values_only=True) if any(v is not None for v in r)]
            header = [str(v) for v in rows[0] if v is not None] if rows else []
            width = max((sum(v is not None for v in r) for r in rows), default=0)
            sheets.append(
                {
                    "name": ws.title,
                    "rows": max(len(rows) - 1, 0),
                    "columns": width,
                    "header": header,
                }
            )
    finally:
        wb.close()
    return {"filename": safe, "sheets": sheets}


@router.get("/runs/{run_id}/artifacts/{filename}")
def download_artifact(
    run_id: int,
    filename: str,
    _: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
):
    run = session.get(GenerationRun, run_id)
    if run is None or not run.artifact_dir:
        raise HTTPException(status_code=404, detail="Run or artifacts not found")
    # Prevent path traversal
    safe = Path(filename).name
    path = Path(run.artifact_dir) / safe
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Artifact not found")
    media = "application/json"
    if safe.endswith(".xlsx"):
        media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    elif safe.endswith(".csv"):
        media = "text/csv; charset=utf-8"
    elif safe.endswith(".txt"):
        media = "text/plain; charset=utf-8"
    return FileResponse(path, media_type=media, filename=safe)
