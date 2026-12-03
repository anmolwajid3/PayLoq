"""Session-only company Excel/CSV upload + chat (PL-56)."""

from __future__ import annotations

import json
import logging
import re
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field

from payloq_api.auth import get_current_user
from payloq_api.config import Settings, get_settings
from payloq_api.models import User
from payloq_api.services import session_upload as su
from payloq_llm.adapters import get_adapter
from payloq_llm.answer_checker import AnswerRejected, figures_for_answer, require_displayable_answer
from payloq_llm.answer_model import ModelUnavailable, require_named_model
from payloq_llm.defaults import (
    DEFAULT_COMPARE_MODELS,
    DEFAULT_OLLAMA_HOST,
    DEFAULT_OLLAMA_MODEL,
)

router = APIRouter(prefix="/company-data", tags=["company-data"])
# uvicorn prints this logger, so a withheld answer can be read with `docker compose logs api`.
_log = logging.getLogger("uvicorn.error")


def _log_rejected(kind: str, answer: str, problems: list[str]) -> None:
    _log.warning(
        "%s answer withheld: %s\n--- answer ---\n%s\n--- end ---",
        kind,
        "; ".join(problems),
        answer,
    )


class CompanySessionOut(BaseModel):
    username: str
    created_at: float
    expires_at: float
    ttl_remaining_s: int
    filenames: list[str]
    notes: list[str] = Field(default_factory=list)
    model: str | None = None
    has_figures: bool = False
    figure_summary: dict[str, Any] = Field(default_factory=dict)
    situation_report: str | None = None
    chat: list[dict[str, Any]] = Field(default_factory=list)


class CompanyChatRequest(BaseModel):
    question: str = Field(min_length=2)
    language: str = "fi"
    ollama_model: str | None = None


class CompanyReportRequest(BaseModel):
    """Situation report body — question is optional (server supplies default)."""

    language: str = "fi"
    ollama_model: str | None = None
    question: str | None = None


class CompanyChatResponse(BaseModel):
    answer: str
    model: str | None
    session: CompanySessionOut


_PROMPT_CHAR_LIMIT = 24_000
_MONTHLY_ONLY = re.compile(
    r"only monthly|monthly reports only|only the monthly|only have monthly|just monthly|"
    r"vain kuukausi",
    re.IGNORECASE,
)


def _json_len(payload: dict[str, Any]) -> int:
    return len(json.dumps(payload, ensure_ascii=False, default=str))


def _cash_document(figs: dict[str, Any], summary: dict[str, Any]) -> dict[str, Any] | None:
    cash = summary.get("cash_and_invoices")
    if isinstance(cash, dict) and cash:
        return cash
    pack = figs.get("pack_like")
    if isinstance(pack, dict):
        nested = pack.get("cash_and_invoices")
        if isinstance(nested, dict) and nested:
            return nested
    return None


def _with_cash(payload: dict[str, Any], cash: dict[str, Any] | None) -> dict[str, Any]:
    """Keep the cash file on the prompt for every question.

    ``balance_history`` is also copied to the top so a week question can see
    it when monthly reports and input are in the same upload.
    """
    if not cash:
        return payload
    out = dict(payload)
    out["cash_and_invoices"] = cash
    history = cash.get("balance_history")
    if isinstance(history, list) and history:
        out["balance_history"] = history
    projection = cash.get("projection_from_open_invoices")
    if isinstance(projection, list) and projection:
        out["projection_from_open_invoices"] = projection
    return out


def _has_balance_history(figures: dict[str, Any]) -> bool:
    history = figures.get("balance_history")
    if isinstance(history, list) and history:
        return True
    cash = figures.get("cash_and_invoices")
    if isinstance(cash, dict):
        nested = cash.get("balance_history")
        if isinstance(nested, list) and nested:
            return True
    return False


def _claims_monthly_only(answer: str) -> bool:
    text = re.sub(r"\bnot only monthly\b", "", (answer or "").lower())
    return _MONTHLY_ONLY.search(text) is not None


def _reject_monthly_only(answer: str, figures: dict[str, Any]) -> None:
    if _has_balance_history(figures) and _claims_monthly_only(answer):
        raise AnswerRejected(
            [
                (
                    "Weekly cash history is included. "
                    "Do not say that only monthly reports are available."
                )
            ]
        )


# A situation report is long and has many amounts, so a small local model
# sometimes misstates one (for example 3 300 000 for a cash of 330 000).
# The report is asked for again with the checker's reasons before it fails.
_REPORT_RETRIES = 2
# A chat answer is short; one more try keeps the wait reasonable.
_CHAT_RETRIES = 1


def _retry_question(question: str, problems: list[str], language: str) -> str:
    reasons = "\n".join(f"- {problem}" for problem in problems)
    if language == "fi":
        return (
            f"{question}\n\nEdellinen vastaus hylättiin, koska:\n{reasons}\n"
            "Kirjoita vastaus uudelleen. Ota summat, erotukset ja suurimmat muutokset "
            "suoraan luvuista (key_figures), älä laske niitä itse. Kopioi jokainen summa täsmälleen sellaisena "
            "kuin se on luvuissa, samoin numeroin ja samassa suuruusluokassa. "
            "Älä pyöristä summia äläkä keksi raja-arvoja. "
            "Jätä pois luku, jota ei löydy luvuista."
        )
    return (
        f"{question}\n\nThe previous answer was rejected because:\n{reasons}\n"
        "Write the answer again. Take totals, changes and the largest changes straight "
        "from the figures (key_figures); do not work them out yourself. "
        "Copy every amount exactly as it is in the figures "
        "with the same digits and the same magnitude. Do not round amounts or make up "
        "thresholds. Leave out any number that is "
        "not in the figures."
    )


def _checked_answer(
    adapter: Any,
    question: str,
    shown: dict[str, Any],
    language: str,
    *,
    kind: str = "Situation report",
    retries: int = _REPORT_RETRIES,
) -> str:
    """Ask, and ask again with the checker's reasons when it rejects the answer."""
    ask = question
    for attempt in range(retries + 1):
        answer = adapter.interpret_figures(ask, shown)
        try:
            _reject_monthly_only(answer, shown)
            return require_displayable_answer(answer, shown)
        except AnswerRejected as exc:
            _log_rejected(f"{kind} (try {attempt + 1})", answer, exc.problems)
            if attempt >= retries:
                raise
            ask = _retry_question(question, exc.problems, language)
    raise AssertionError("unreachable")


def _monthly_stub(monthly: Any) -> dict[str, Any]:
    months = monthly.get("months") if isinstance(monthly, dict) else None
    count = len(months) if isinstance(months, list) else 0
    return {"month_count": count}


def _figures_for_llm(sess: su.CompanySession) -> dict[str, Any]:
    figs = sess.figures if isinstance(sess.figures, dict) else {}
    summary = figs.get("summary") if isinstance(figs.get("summary"), dict) else None
    if summary is None:
        peek = figs.get("peek")
        summary = peek if isinstance(peek, dict) else figs
    if not isinstance(summary, dict):
        summary = {"summary": summary}
    cash = _cash_document(figs, summary)
    payload = _with_cash(summary, cash)
    if _json_len(payload) <= _PROMPT_CHAR_LIMIT:
        return payload
    if cash is not None:
        # Monthly reports and input stay named, but they are shortened first
        # so the cash file is still passed in full.
        trimmed = _with_cash(
            {
                "key_figures": summary.get("key_figures") or {},
                "filenames": list(sess.filenames),
                "has_monthly_reports": bool(
                    summary.get("has_monthly_reports") or summary.get("monthly_reports")
                ),
                "has_input": summary.get("input") is not None,
                "monthly_reports": _monthly_stub(summary.get("monthly_reports")),
                "input": {"kept": False},
            },
            cash,
        )
        if _json_len(trimmed) <= _PROMPT_CHAR_LIMIT:
            return trimmed
        history = cash.get("balance_history")
        if not isinstance(history, list):
            history = []
        compact = {
            "key_figures": summary.get("key_figures") or {},
            "filenames": list(sess.filenames),
            "cash_and_invoices": cash,
            "balance_history": history,
        }
        if _json_len(compact) <= _PROMPT_CHAR_LIMIT:
            return compact
        return {"filenames": list(sess.filenames), "balance_history": history}
    raw = json.dumps(payload, ensure_ascii=False, default=str)
    if len(raw) > _PROMPT_CHAR_LIMIT:
        return {
            "truncated_summary": raw[:_PROMPT_CHAR_LIMIT] + "…",
            "filenames": list(sess.filenames),
        }
    return payload


@router.get("/session", response_model=CompanySessionOut)
def get_company_session(
    user: Annotated[User, Depends(get_current_user)],
) -> CompanySessionOut:
    sess = su.get_session(user.username)
    if sess is None:
        raise HTTPException(status_code=404, detail="No active company-data session")
    return CompanySessionOut(**su.session_public(sess))


@router.delete("/session")
def discard_company_session(
    user: Annotated[User, Depends(get_current_user)],
) -> dict[str, bool]:
    return {"cleared": su.clear_session(user.username)}


@router.post("/upload", response_model=CompanySessionOut)
async def upload_company_files(
    user: Annotated[User, Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
    files: list[UploadFile] = File(...),
) -> CompanySessionOut:
    if not files:
        raise HTTPException(status_code=400, detail="No files uploaded")
    blobs: list[tuple[str, bytes]] = []
    for f in files:
        name = f.filename or "upload.bin"
        data = await f.read()
        if len(data) > 8_000_000:
            raise HTTPException(status_code=400, detail=f"{name} too large (max 8MB)")
        blobs.append((name, data))
    try:
        ttl = float(settings.jwt_expire_hours) * 3600
        sess = su.upsert_uploads(user.username, blobs, ttl_s=ttl, replace=True)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return CompanySessionOut(**su.session_public(sess))


@router.post("/situation-report", response_model=CompanyChatResponse)
def situation_report(
    user: Annotated[User, Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
    body: CompanyReportRequest | None = None,
) -> CompanyChatResponse:
    sess = su.get_session(user.username)
    if sess is None:
        raise HTTPException(status_code=404, detail="Upload company data first")
    language = (body.language if body else "fi") or "fi"
    model = (
        (body.ollama_model if body else None)
        or settings.ollama_model
        or DEFAULT_COMPARE_MODELS[-1]
        or DEFAULT_OLLAMA_MODEL
    )
    figures = _figures_for_llm(sess)
    custom_q = (body.question if body else None) or ""
    if custom_q.strip():
        question = custom_q.strip()
    elif language == "fi":
        question = (
            "Kirjoita lyhyt virtuaalikirjanpitäjän tilanneraportti yhtiöstä. "
            "Käytä vain annettuja lukuja; älä keksi syitä. Kopioi summat "
            "täsmälleen sellaisina kuin ne ovat luvuissa. Mainitse kassa, "
            "avoimet laskut ja lähiviikkojen riskit jos luvut sen näyttävät."
        )
    else:
        question = (
            "Write a short virtual-accountant situation report for this company. "
            "Use only the given figures; do not invent causes. Copy amounts "
            "exactly as they are in the figures. Mention cash, "
            "open invoices, and near-term risks when the figures show them."
        )
    try:
        _, model = require_named_model("ollama", model)
        adapter = get_adapter(
            "ollama",
            fallback_stub=False,
            model=model,
            host=settings.ollama_host or DEFAULT_OLLAMA_HOST,
            timeout_s=settings.ollama_timeout,
        )
        shown = figures_for_answer(figures, question)
        answer = _checked_answer(adapter, question, shown, language)
    except ModelUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except AnswerRejected as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"Report failed: {exc}") from exc

    # The report has its own place on the page and in the PDF; it is not a chat turn.
    sess = su.set_report(user.username, answer, model=model)
    return CompanyChatResponse(
        answer=answer,
        model=model,
        session=CompanySessionOut(**su.session_public(sess)),
    )


@router.post("/chat", response_model=CompanyChatResponse)
def chat_company_data(
    body: CompanyChatRequest,
    user: Annotated[User, Depends(get_current_user)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> CompanyChatResponse:
    sess = su.get_session(user.username)
    if sess is None:
        raise HTTPException(status_code=404, detail="Upload company data first")
    model = body.ollama_model or sess.model or settings.ollama_model or DEFAULT_OLLAMA_MODEL
    figures = _figures_for_llm(sess)
    try:
        _, model = require_named_model("ollama", model)
        adapter = get_adapter(
            "ollama",
            fallback_stub=False,
            model=model,
            host=settings.ollama_host or DEFAULT_OLLAMA_HOST,
            timeout_s=settings.ollama_timeout,
        )
        shown = figures_for_answer(figures, body.question)
        answer = _checked_answer(
            adapter, body.question, shown, body.language, kind="Chat", retries=_CHAT_RETRIES
        )
    except ModelUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except AnswerRejected as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"Chat failed: {exc}") from exc

    su.append_chat(user.username, "user", body.question)
    sess = su.append_chat(user.username, "assistant", answer)
    sess.model = model
    return CompanyChatResponse(
        answer=answer,
        model=model,
        session=CompanySessionOut(**su.session_public(sess)),
    )
