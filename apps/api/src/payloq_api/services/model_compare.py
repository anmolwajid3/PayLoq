"""PL-52: per-input multi-model compare on NL generate (same pack figures)."""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

from payloq_benchmark.graders import (
    DEFAULT_PROBES,
    classify_answer_failure,
    fi_applicable,
    coerce_score,
    grade_fi_quality,
    grade_interpretation,
    grade_probes,
)
from payloq_benchmark.judge import (
    cap_axes_for_ungrounded_figure,
    judge_call_failed,
    run_llm_judge,
)
from payloq_benchmark.ranking import whole_milliseconds
from payloq_benchmark.pack_summary import build_pack_summary
from payloq_benchmark.understanding import NOTHING_TO_CHECK, grade_understanding
from payloq_benchmark.scorecard import (
    aggregate_judge_panel,
    excluded_from_ranking,
    fi_band_label,
    is_timeout_text,
)
from payloq_llm.adapters import (
    LlmAdapter,
    get_adapter,
    list_ollama_models,
    ollama_loaded_models,
    ollama_unload,
    take_usage,
)
from payloq_llm.answer_checker import answer_for_display, attach_week_tables, figures_for_answer
from payloq_llm.cloud_anthropic import (
    CLOUD_REFERENCE_MODEL,
    mask_secrets,
)
from payloq_llm.defaults import (
    DEFAULT_COMPARE_FINANCE_MODEL,
    DEFAULT_COMPARE_MODELS,
    DEFAULT_OLLAMA_HOST,
    DEFAULT_OLLAMA_MODEL,
)
from payloq_schemas.models import ScenarioPack

from payloq_api.services.judge_toggle import PRODUCT_JUDGE_OFF_REASON, product_judge_enabled

INTERPRET_QUESTION_FI = (
    "Miksi kassa muuttuu ennusteessa? Käytä vain annettuja lukuja; älä keksi syitä."
)
INTERPRET_QUESTION_EN = (
    "Why does cash change in the projection? Use only the given figures; do not invent causes."
)

# The only judge. Named, and never a member of the comparison set.
JUDGE_NAME = CLOUD_REFERENCE_MODEL
_JUDGE_TAGS = {
    CLOUD_REFERENCE_MODEL,
    "claude-sonnet-5.5",
    "anthropic/claude-sonnet-5.5",
}


def is_judge_model(tag: str | None) -> bool:
    """True for a catalog judge, including its OpenRouter slug."""
    from payloq_benchmark.judge import judge_ids

    token = (tag or "").strip()
    return token in _JUDGE_TAGS or token in judge_ids()


def resolve_judge_models(
    *,
    pulled: list[str] | set[str] | None = None,
    pack_model: str | None = None,
    preferred: list[str] | None = None,
) -> list[str]:
    """The named cloud judge only. It is not chosen from the comparison set.

    ``pulled``, ``pack_model``, and ``preferred`` are ignored. Local tags are
    never judges, so a pulled compare model cannot score itself.
    """
    _ = (pulled, pack_model, preferred)
    return [JUDGE_NAME]


def resolve_judge_model(
    *,
    pulled: list[str] | set[str] | None = None,
    pack_model: str | None = None,
    preferred: str | None = None,
) -> str:
    """The named cloud judge. Always returned, and never a compare candidate."""
    _ = (pulled, pack_model, preferred)
    return JUDGE_NAME


def resolve_compare_models(
    *,
    requested: list[str] | None,
    primary: str | None,
    host: str | None = None,
    available_only: bool = True,
) -> list[str]:
    """
    Build ordered unique compare list.

    ``None`` / empty requested → default shortlist (+ primary).
    When ``available_only``, drop tags not present in Ollama ``/api/tags``.
    """
    if requested:
        base = list(requested)
    else:
        base = list(DEFAULT_COMPARE_MODELS)
        # Size / specialty ladder: append finance-tuned when caller left defaults.
        base.append(DEFAULT_COMPARE_FINANCE_MODEL)
    if primary:
        base = [primary, *[m for m in base if m != primary]]
    # de-dupe preserve order
    seen: set[str] = set()
    ordered: list[str] = []
    for tag in base:
        tag = (tag or "").strip()
        if not tag or tag in seen or tag == "stub" or is_judge_model(tag):
            continue
        seen.add(tag)
        ordered.append(tag)

    if not available_only:
        return ordered

    payload = list_ollama_models(host or DEFAULT_OLLAMA_HOST)
    if not payload.get("available"):
        # Host down: still return primary-only so generate can proceed without compare noise.
        if primary and not is_judge_model(primary):
            return [primary]
        return []

    names = {str(m.get("name") or "") for m in payload.get("models") or []}

    # Also accept bare name matching name:latest
    def _present(tag: str) -> bool:
        if tag in names:
            return True
        if ":" not in tag and f"{tag}:latest" in names:
            return True
        if tag.endswith(":latest") and tag.rsplit(":", 1)[0] in names:
            return True
        return False

    return [t for t in ordered if _present(t)]


def resolve_compare_lineup(
    *,
    host: str | None = None,
    board_rows: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """The three compared models (small, mid-size, finance-tuned) among installed ones.

    Each slot takes the model with the best scorecard result; see
    ``payloq_benchmark.lineup``. Empty when the model server cannot be reached.
    """
    from payloq_benchmark.judge import judge_ids
    from payloq_benchmark.lineup import choose_lineup

    payload = list_ollama_models(host or DEFAULT_OLLAMA_HOST)
    if not payload.get("available"):
        return []
    return choose_lineup(
        payload.get("models") or [],
        board_rows or [],
        exclude=[*sorted(_JUDGE_TAGS), *sorted(judge_ids())],
    )


def _code_findings(row: dict[str, Any], language: str) -> list[str]:
    """What code already checked about one model's answers, for the side-by-side judge."""
    fi = language == "fi"
    lines = [
        (
            f"Luvut luettu oikein: {float(row.get('reading_score') or 0):.0%}"
            if fi
            else f"Figures read correctly: {float(row.get('reading_score') or 0):.0%}"
        ),
        (
            f"Kuukausimuutokset tunnistettu oikein: {float(row.get('mom_score') or 0):.0%}"
            if fi
            else f"Month-to-month changes identified correctly: {float(row.get('mom_score') or 0):.0%}"
        ),
    ]
    axes = row.get("interpretation_axes") or {}
    if float(axes.get("grounded", 1.0) or 0.0) < 1.0:
        lines.append(
            "Vastauksessa on summia, joita luvuissa ei ole."
            if fi
            else "The answer cites amounts that are not in the figures."
        )
    if float(axes.get("no_invented_causes", 1.0) or 0.0) < 1.0:
        lines.append(
            "Vastaus mainitsee syitä, joita luvut eivät tue."
            if fi
            else "The answer mentions causes the figures do not support."
        )
    return lines


def _apply_side_by_side(
    rows: list[dict[str, Any]],
    *,
    judge_adapter: LlmAdapter | None,
    judge_skip: str | None,
    pack_summary: dict[str, Any],
    language: str,
) -> dict[str, Any]:
    """One judge call over all answers; scores go back onto each row."""
    eligible = [
        row
        for row in rows
        if not row.get("answer_flag")
        and not row.get("timeout")
        and str(row.get("_interpretation_raw") or "").strip()
    ]
    if judge_adapter is None:
        return {"status": "skipped", "reason": judge_skip or "", "ranking": [], "judge": JUDGE_NAME}
    if not eligible:
        return {
            "status": "skipped",
            "reason": "No model gave an answer the judge could compare.",
            "ranking": [],
            "judge": JUDGE_NAME,
        }
    from payloq_benchmark.judge import run_side_by_side_judge

    question = str(eligible[0].get("_question") or "")
    result = run_side_by_side_judge(
        judge_adapter,
        question=question,
        answers={str(row["model"]): str(row["_interpretation_raw"]) for row in eligible},
        findings={str(row["model"]): _code_findings(row, language) for row in eligible},
        pack_summary=pack_summary,
    )
    failed = result.get("status") != "ok"
    for row in eligible:
        model = str(row["model"])
        cell = (result.get("scores") or {}).get(model)
        if failed or cell is None:
            row["judge_panel"] = [
                {
                    "judge_model": JUDGE_NAME,
                    "score": 0.0,
                    "axes": {},
                    "notes": str(result.get("reason") or "judge failed"),
                    "status": "failed",
                    "included_in_average": False,
                }
            ]
            row["judge_score"] = None
            row["failed_judge_count"] = 1
            continue
        notes = cell["notes"]
        if cell["capped"]:
            notes = (notes + "; " if notes else "") + "capped: code found ungrounded amounts"
        row["judge_panel"] = [
            {
                "judge_model": JUDGE_NAME,
                "score": coerce_score(cell["score"]),
                "axes": cell["axes"],
                "notes": notes,
                "status": "ok",
                "included_in_average": True,
            }
        ]
        row["judge_score"] = coerce_score(cell["score"])
        row["judge_axes"] = cell["axes"]
        row["judge_notes"] = notes
        row["judge_cap_count"] = 1 if cell["capped"] else 0
        row["failed_judge_count"] = 0
        row["side_by_side_rank"] = result["ranking"].index(model) + 1
        if row.get("status", "ok") == "ok":
            apply_judge_to_interpretation(row)
    reason = mask_secrets(str(result.get("reason") or ""))
    out: dict[str, Any] = {
        "status": "failed" if failed else "ok",
        "reason": reason,
        "ranking": list(result.get("ranking") or []),
        "judge": JUDGE_NAME,
        "compared": [str(row["model"]) for row in eligible],
    }
    if failed:
        out["reason_en"], out["reason_fi"] = judge_failure_text(reason)
        for row in eligible:
            for cell in row.get("judge_panel") or []:
                cell["notes"] = out["reason_en"]
    return out


# (pattern in the error, English, Finnish). First match wins.
_JUDGE_FAILURES: tuple[tuple[tuple[str, ...], str, str], ...] = (
    (
        ("non-synthetic",),
        "Claude was not sent the data, because it is not marked as made-up.",
        "Claudelle ei lähetetty dataa, koska sitä ei ole merkitty keksityksi.",
    ),
    (
        ("401", "403", "unauthor", "invalid api key", "invalid_api_key", "no auth"),
        "OpenRouter did not accept the key. Check OPENROUTER_API_KEY in .env and restart.",
        "OpenRouter ei hyväksynyt avainta. Tarkista OPENROUTER_API_KEY .env-tiedostosta.",
    ),
    (
        ("402", "credit", "insufficient", "payment"),
        "The OpenRouter account has no credit left.",
        "OpenRouter-tilillä ei ole enää saldoa.",
    ),
    (
        ("404", "not a valid model", "model not found", "no endpoints"),
        "OpenRouter does not offer the chosen judge model. Pick another under Model comparison.",
        "OpenRouter ei tarjoa valittua tuomarimallia. Valitse toinen Mallivertailu-sivulla.",
    ),
    (
        ("429", "rate limit"),
        "OpenRouter is busy (too many requests). Try again in a minute.",
        "OpenRouter on kiireinen (liian monta pyyntöä). Yritä minuutin päästä.",
    ),
    (
        ("timed out", "timeout"),
        "Claude did not answer in time.",
        "Claude ei vastannut ajoissa.",
    ),
    (
        ("name or service", "getaddrinfo", "connection", "network", "unreachable", "ssl"),
        "The app could not reach OpenRouter. Check the internet connection of Docker.",
        "Sovellus ei saanut yhteyttä OpenRouteriin. Tarkista Dockerin verkkoyhteys.",
    ),
    (
        ("could not be read",),
        "Claude answered, but not in the expected format.",
        "Claude vastasi, mutta ei odotetussa muodossa.",
    ),
)


def judge_failure_text(reason: str) -> tuple[str, str]:
    """A plain explanation of why the judge failed, in English and Finnish."""
    low = (reason or "").lower()
    for patterns, en, fi in _JUDGE_FAILURES:
        if any(p in low for p in patterns):
            return en, fi
    return (
        "Claude could not judge this run. Details are in the technical log.",
        "Claude ei voinut arvioida tätä ajoa. Lisätiedot ovat teknisessä lokissa.",
    )


JUDGE_NOT_CHOSEN_REASON = (
    "Judging was not chosen for this run. Tick 'Claude judges the answers' when you "
    "generate. No live call."
)


def _effective_timeout(timeout_s: float | None) -> float | None:
    try:
        from payloq_llm.defaults import resolve_ollama_timeout_s

        return float(resolve_ollama_timeout_s(timeout_s))
    except Exception:  # noqa: BLE001
        return timeout_s


def judge_scenario_id(pack: ScenarioPack) -> str | None:
    """The id the cloud judge is told the data comes from, or None to send nothing.

    The judge only ever sees made-up data: a ready-made scenario, or a pack whose
    figures the generator made up (meta.fictional). Anything else stays local.
    """
    from payloq_llm.cloud_anthropic import GENERATED_PACK_ID, SYNTHETIC_SCENARIO_IDS

    sid = str(pack.input.options.scenario_id or pack.input.meta.scenario or "").strip()
    if sid in SYNTHETIC_SCENARIO_IDS:
        return sid
    if getattr(pack.input.meta, "fictional", False):
        return GENERATED_PACK_ID
    return None


NOT_SYNTHETIC_REASON = (
    "Claude only judges made-up data, and this run's data is not marked as made-up. No live call."
)


def _product_judge_adapter(scenario_id: str | None = None) -> LlmAdapter:
    """The judge picked on the Scorecards page, called through OpenRouter."""
    from payloq_llm.cloud_anthropic import build_product_cloud_adapter

    from payloq_api.config import get_settings
    from payloq_api.services.judge_config import race_judge_settings

    name, _instructions, provider = race_judge_settings(get_settings().artifact_dir)
    return build_product_cloud_adapter(model=name, provider_model=provider, scenario_id=scenario_id)


def _ask_probe(adapter: LlmAdapter, probe_id: str, question: str, summary: dict[str, Any]) -> str:
    if hasattr(adapter, "answer_numeric_probe"):
        return adapter.answer_numeric_probe(probe_id, question, summary)  # type: ignore[attr-defined]
    return adapter.interpret_figures(question, summary)


# Highest explanation score for an answer that had to be withheld.
WITHHELD_INTERPRETATION_CAP = 0.3

COMPOSITE_WEIGHTS: dict[str, float] = {
    "parameter_score": 0.25,
    "reading_score": 0.25,
    "mom_score": 0.15,
    "interpretation_score": 0.25,
    "fi_quality_score": 0.10,
}


def _composite(row: dict[str, Any]) -> float:
    """Weighted overall score.

    The parameter score is left out when it was not scored (None: the description
    stated no figures), and so is the Finnish score on an English prompt. The other
    weights are scaled up to fill their share.
    Other missing scores count as 0.
    """
    total = 0.0
    weight_sum = 0.0
    for field, weight in COMPOSITE_WEIGHTS.items():
        value = row.get(field)
        if value is None and field in ("parameter_score", "fi_quality_score"):
            continue
        total += float(value or 0.0) * weight
        weight_sum += weight
    return round(total / weight_sum, 4) if weight_sum else 0.0


def resource_use(loaded: dict[str, Any] | None, row: dict[str, Any]) -> dict[str, Any]:
    """Memory the model used (as the model server reports it) and the tokens it used."""
    out: dict[str, Any] = {"tokens_total": row.get("tokens_total")}
    if loaded:
        out["memory_gb"] = round(float(loaded.get("memory_bytes") or 0) / 1024**3, 2)
        out["gpu_memory_gb"] = round(float(loaded.get("gpu_memory_bytes") or 0) / 1024**3, 2)
    return out


def apply_judge_to_interpretation(row: dict[str, Any]) -> None:
    """Set the explanation score and the overall score from what is known about the answer.

    Work order: code checks the figures, the judge rates the explanation. When the
    judge scored the answer, its rating is the explanation score and the code check
    can only lower it (wrong or invented figures). A withheld answer is capped, and a
    flagged answer (empty, wrong language, timed out) scores 0.
    """
    code = row.get("interpretation_code_score")
    if code is None:
        code = row.get("interpretation_score")
    if code is None:
        return
    value = float(code)
    judge = row.get("judge_score")
    if judge is not None:
        value = min(value, float(judge))
        row["interpretation_source"] = "judge"
    else:
        row["interpretation_source"] = "code"
    if row.get("answer_rejected"):
        value = min(value, WITHHELD_INTERPRETATION_CAP)
    if row.get("answer_flag"):
        value = 0.0
    row["interpretation_score"] = coerce_score(value)
    row["composite_score"] = _composite(row)


def _stop_kind(exc: BaseException) -> str | None:
    """'timeout' or 'server' when asking the same model again is pointless."""
    text = str(exc)
    if isinstance(exc, TimeoutError) or is_timeout_text(text):
        return "timeout"
    if is_memory_text(text):
        return "memory"
    if "unavailable" in text.lower() or "connection refused" in text.lower():
        return "server"
    return None


_MEMORY_RE = re.compile(
    r"requires more system memory \(([\d.]+)\s*GiB\) than is available \(([\d.]+)\s*GiB\)",
    re.I,
)


def is_memory_text(text: str) -> bool:
    """True when Ollama said the model does not fit in memory."""
    low = (text or "").lower()
    return "more system memory" in low or "out of memory" in low or "insufficient memory" in low


def memory_numbers(text: str) -> tuple[float, float] | None:
    """(needed GiB, available GiB) from Ollama's memory error, when it gives them."""
    match = _MEMORY_RE.search(text or "")
    if not match:
        return None
    return float(match.group(1)), float(match.group(2))


def failure_reason(
    row: dict[str, Any], *, timeout_s: float | None = None
) -> tuple[str, str] | None:
    """A plain-language reason why a model's scores are empty, in English and Finnish."""
    stop = row.get("_stop_kind")
    if row.get("timeout") or stop == "timeout":
        if timeout_s:
            secs = round(float(timeout_s))
            return (
                (
                    f"The model did not answer within {secs} seconds, so it was stopped "
                    "and its remaining questions were skipped."
                ),
                (
                    f"Malli ei vastannut {secs} sekunnissa, joten se pysäytettiin eikä "
                    "sille esitetty loppuja kysymyksiä."
                ),
            )
        return (
            (
                "The model did not answer in time, so it was stopped and its remaining "
                "questions were skipped."
            ),
            (
                "Malli ei vastannut ajoissa, joten se pysäytettiin eikä sille esitetty "
                "loppuja kysymyksiä."
            ),
        )
    if stop == "memory":
        numbers = memory_numbers(str(row.get("notes") or ""))
        if numbers:
            need, have = numbers
            return (
                (
                    f"The model does not fit in memory: it needs about {need:.1f} GB and "
                    f"{have:.1f} GB was free. It was skipped."
                ),
                (
                    f"Malli ei mahdu muistiin: se tarvitsee noin {need:.1f} Gt ja vapaana oli "
                    f"{have:.1f} Gt. Se ohitettiin."
                ),
            )
        return (
            "The model does not fit in the memory that is free. It was skipped.",
            "Malli ei mahdu vapaana olevaan muistiin. Se ohitettiin.",
        )
    if stop == "server":
        return (
            (
                "The model server could not run this model (it may not be installed or "
                "may not fit in memory)."
            ),
            (
                "Mallipalvelin ei pystynyt ajamaan tätä mallia (se ei ehkä ole asennettu "
                "tai ei mahdu muistiin)."
            ),
        )
    flag = row.get("answer_flag")
    if flag == "empty":
        return (
            "The model returned an empty answer.",
            "Malli palautti tyhjän vastauksen.",
        )
    if flag == "wrong_language":
        return (
            "The model answered in the wrong language.",
            "Malli vastasi väärällä kielellä.",
        )
    return None


def score_model_on_pack(
    *,
    adapter: LlmAdapter,
    model: str,
    description_fi: str,
    description_en: str,
    options: dict[str, Any],
    parameter_key: dict[str, Any],
    pack_summary: dict[str, Any],
    language: str = "fi",
    judge_adapter: LlmAdapter | None = None,
    judge_model: str | None = None,
    judge_panel: list[tuple[str, LlmAdapter]] | None = None,
) -> dict[str, Any]:
    """Extract + read + interpret one model against the same code-owned pack."""
    notes: list[str] = []
    take_usage(adapter)  # count only this pack's calls
    t0 = time.perf_counter()
    predicted: dict[str, Any] = {}
    # After a timeout or a server error the model is not asked again: each further
    # call would only wait for the same limit and the run would take far longer.
    stopped: str | None = None
    try:
        predicted = adapter.extract_parameters(description_fi, description_en, options)
    except Exception as exc:  # noqa: BLE001
        notes.append(f"param extract failed: {exc}")
        predicted = {}
        stopped = _stop_kind(exc)

    _ = parameter_key  # the description itself is the answer key (read by code)
    param_grade = grade_understanding(
        predicted,
        description_fi=description_fi or "",
        description_en=description_en or "",
        options=options,
        language=language,
        extraction_error="; ".join(notes),
    )

    answers: dict[str, str] = {}
    for probe in DEFAULT_PROBES:
        q = probe.question_fi if language == "fi" else probe.question_en
        if stopped:
            answers[probe.id] = ""
            continue
        try:
            answers[probe.id] = _ask_probe(adapter, probe.id, q, pack_summary)
        except Exception as exc:  # noqa: BLE001
            answers[probe.id] = ""
            notes.append(f"probe {probe.id} failed: {exc}")
            stopped = _stop_kind(exc)

    probe_grade = grade_probes(answers, pack_summary)
    reading = float(probe_grade.per_field.get("_reading", probe_grade.score))
    mom = float(probe_grade.per_field.get("_mom", probe_grade.score))

    question = INTERPRET_QUESTION_FI if language == "fi" else INTERPRET_QUESTION_EN
    shown_figures = figures_for_answer(pack_summary, question)
    interpretation = ""
    if stopped:
        notes.append(f"remaining questions skipped after {stopped}")
    else:
        try:
            interpretation = adapter.interpret_figures(question, shown_figures)
        except Exception as exc:  # noqa: BLE001
            notes.append(f"interpret failed: {exc}")
            stopped = _stop_kind(exc)

    interp_grade = grade_interpretation(interpretation, pack_summary, language=language)
    fi_grade = grade_fi_quality(interpretation, expected_language=language)
    latency_ms = (time.perf_counter() - t0) * 1000
    early_notes = [part for part in notes if not str(part).startswith("judge ")]
    timed_out_answer = any(is_timeout_text(part) for part in early_notes)
    answer_flag = classify_answer_failure(
        interpretation,
        expected_language=language,
        timed_out=timed_out_answer,
    )

    wrong_params = [k for k, v in (param_grade.per_field or {}).items() if float(v) < 0.5]
    score_why: list[str] = []
    if param_grade.notes == NOTHING_TO_CHECK:
        score_why.append("parameters: not scored (the description gives nothing to check)")
    elif param_grade.notes:
        score_why.append(f"params: {param_grade.notes}")
    elif wrong_params:
        score_why.append("params wrong: " + ", ".join(wrong_params[:8]))
    if interp_grade.notes:
        score_why.append(f"interp (code): {interp_grade.notes}")
    if fi_grade.notes:
        score_why.append(f"FI: {fi_grade.notes}")

    panel_specs: list[tuple[str, LlmAdapter]] = list(judge_panel or [])
    if not panel_specs and judge_adapter is not None and judge_model:
        panel_specs = [(judge_model, judge_adapter)]

    panel_rows: list[dict[str, Any]] = []
    answer_cap = False
    if answer_flag is None and interpretation.strip():
        for j_tag, j_adapter in panel_specs:
            # The judge is the named cloud model, never a compared candidate.
            named = JUDGE_NAME if is_judge_model(j_tag) or not j_tag else j_tag
            if is_judge_model(model):
                continue
            try:
                jg = run_llm_judge(
                    j_adapter,
                    question=question,
                    answer=interpretation,
                    pack_summary=pack_summary,
                )
                if judge_call_failed(jg):
                    panel_rows.append(
                        {
                            "judge_model": named,
                            "score": 0.0,
                            "axes": {},
                            "notes": jg.notes or "judge failed",
                            "status": "failed",
                            "included_in_average": False,
                        }
                    )
                    notes.append(f"judge {named} failed")
                    continue
                j_score = jg.score
                j_notes = jg.notes or ""
                j_axes = {k: float(v) for k, v in (jg.per_field or {}).items() if k != "failed"}
                j_axes, cap_hit = cap_axes_for_ungrounded_figure(
                    interpretation, pack_summary, j_axes
                )
                if cap_hit:
                    answer_cap = True
                if (cap_hit or "ungrounded" in (interp_grade.notes or "")) and j_score is not None:
                    j_score = min(float(j_score), 0.45)
                    j_notes = (
                        (j_notes + "; ").lstrip("; ") + "capped: code found ungrounded amounts"
                    ).strip("; ")
                panel_rows.append(
                    {
                        "judge_model": named,
                        "score": coerce_score(j_score),
                        "axes": j_axes,
                        "notes": j_notes,
                        "status": "ok",
                        "included_in_average": True,
                    }
                )
                if j_notes:
                    score_why.append(f"judge[{named}]: {j_notes}")
            except Exception as exc:  # noqa: BLE001
                timed_out = is_timeout_text(str(exc)) or isinstance(exc, TimeoutError)
                notes.append(f"judge {named} failed: {exc}")
                panel_rows.append(
                    {
                        "judge_model": named,
                        "score": 0.0,
                        "axes": {},
                        "notes": f"failed: {exc}",
                        "status": "timeout" if timed_out else "failed",
                        "timeout": timed_out,
                        "included_in_average": False,
                    }
                )

    judge_stats = aggregate_judge_panel(panel_rows)
    judge_score = judge_stats["avg"]
    primary = next(
        (cell for cell in panel_rows if cell.get("included_in_average")),
        panel_rows[0] if panel_rows else None,
    )
    judge_model_out = JUDGE_NAME if panel_rows or judge_model else (judge_model or None)
    if panel_rows:
        judge_model_out = str(panel_rows[0]["judge_model"])
    elif judge_model:
        judge_model_out = JUDGE_NAME if is_judge_model(judge_model) else judge_model
    judge_notes = primary["notes"] if primary else ""
    judge_axes = dict(primary["axes"]) if primary else {}

    display, rejected = answer_for_display(interpretation, shown_figures)
    withheld_cap: float | None = None
    if rejected:
        notes.append("answer withheld: " + "; ".join(rejected))
        # An answer that cannot be shown (it does not match the figures) is not a
        # good explanation, however many correct numbers it also repeats.
        withheld_cap = WITHHELD_INTERPRETATION_CAP
        score_why.append("interp: answer withheld, it did not match the figures")

    row: dict[str, Any] = {
        "model": model,
        "parameter_score": param_grade.score,
        "reading_score": reading,
        "mom_score": mom,
        "interpretation_score": interp_grade.score,
        "interpretation_axes": {k: float(v) for k, v in (interp_grade.per_field or {}).items()},
        "fi_quality_score": fi_grade.score,
        "fi_band": fi_band_label(fi_grade.score),
        "latency_ms": whole_milliseconds(latency_ms),
        "interpretation_answer": display,
        "_interpretation_raw": interpretation,
        "_question": question,
        "answer_rejected": bool(rejected),
        "predicted_parameters": predicted,
        "probe_answers": answers,
        "parameter_field_scores": dict(param_grade.per_field or {}),
        "judge_model": judge_model_out,
        "judge_name": JUDGE_NAME,
        "judge_score": judge_score,
        "judge_axes": judge_axes,
        "judge_notes": judge_notes,
        "judge_panel": panel_rows,
        "failed_judge_count": judge_stats["failed_judge_count"],
        "judge_cap_count": 1 if answer_cap else 0,
        "flagged_answer_count": 1 if answer_flag is not None else 0,
        "failure_count": 1 if answer_flag is not None else 0,
        "answer_flag": answer_flag.reason if answer_flag is not None else None,
        "language_marker": answer_flag.marker if answer_flag is not None else None,
        "language_markers": (
            [answer_flag.marker] if answer_flag is not None and answer_flag.marker else []
        ),
        "score_rationale": "; ".join(score_why) if score_why else "",
        "notes": "; ".join(notes) if notes else "",
    }
    for score_key in (
        "parameter_score",
        "reading_score",
        "mom_score",
        "interpretation_score",
        "fi_quality_score",
    ):
        row[score_key] = coerce_score(row.get(score_key))
    row["interpretation_code_score"] = row["interpretation_score"]
    _ = withheld_cap  # applied in apply_judge_to_interpretation
    row["parameter_score"] = (
        None if param_grade.notes == NOTHING_TO_CHECK else coerce_score(param_grade.score)
    )
    model_notes = [part for part in notes if not str(part).startswith("judge ")]
    timed_out = any(is_timeout_text(part) for part in model_notes)
    if timed_out and answer_flag is None:
        answer_flag = classify_answer_failure(
            interpretation, expected_language=language, timed_out=True
        )
        row["flagged_answer_count"] = 1
        row["failure_count"] = 1
        row["answer_flag"] = answer_flag.reason
        row["language_marker"] = answer_flag.marker
        row["language_markers"] = []
    if answer_flag is not None:
        # The flag is about the written explanation. The reading and month-change
        # questions were asked and graded on their own, so they keep their scores.
        row["interpretation_score"] = 0.0
        row["fi_quality_score"] = 0.0
    if not fi_applicable(fi_grade):
        # English prompt: Finnish quality does not apply and is not counted.
        row["fi_quality_score"] = None
        row["fi_band"] = "n/a"
    if stopped in {"server", "memory"} and not timed_out:
        row["excluded_from_ranking"] = True
    usage = take_usage(adapter)
    tokens_in = int(usage.get("tokens_in") or 0)
    tokens_out = int(usage.get("tokens_out") or 0)
    row["tokens_in"] = tokens_in if usage.get("calls") else None
    row["tokens_out"] = tokens_out if usage.get("calls") else None
    row["tokens_total"] = tokens_in + tokens_out if usage.get("calls") else None
    row["model_calls"] = int(usage.get("calls") or 0)
    row["_stop_kind"] = stopped
    row["status"] = "timeout" if timed_out else ("failed" if stopped else "ok")
    row["timeout"] = timed_out
    row["excluded_from_ranking"] = timed_out or bool(row.get("excluded_from_ranking"))
    if timed_out and "timeout" not in row["notes"]:
        row["notes"] = (row["notes"] + "; timeout").strip("; ")
    apply_judge_to_interpretation(row)
    if stopped:
        # The model never finished: show no scores rather than zeros.
        for score_key in (*COMPOSITE_WEIGHTS, "composite_score"):
            row[score_key] = None
        row["fi_band"] = None
    return row


def run_model_comparison(
    *,
    pack: ScenarioPack,
    text: str,
    language: str,
    options: dict[str, Any],
    models: list[str],
    pack_model: str | None = None,
    host: str | None = None,
    timeout_s: float | None = None,
    out_dir: Path | None = None,
    on_progress: Any | None = None,
    judge_adapter: LlmAdapter | None = None,
    lineup: list[dict[str, Any]] | None = None,
    use_judge: bool | None = None,
) -> dict[str, Any]:
    """
    Score each model on the same code-built pack.

    ``use_judge`` is the choice made in the generate dialog for this run. ``None``
    follows the live-judging switch on the Scorecards page.

    Code grades the figures each model reads and works out. The judge then sees all
    interpretations side by side (without model names) in one call and scores and
    ranks them against each other.

    Parameter key = pack.input.parameters_from_language_model (stated + assumed).
    Figures = build_pack_summary(pack). Models only extract/interpret.
    """
    summary = attach_week_tables(build_pack_summary(pack), pack)
    key = pack.input.parameters_from_language_model.model_dump()
    desc_fi = pack.input.scenario_description.fi or text
    desc_en = pack.input.scenario_description.en or text
    if language == "fi":
        desc_fi = text or desc_fi
    else:
        desc_en = text or desc_en

    # The judge is named and is not scored as one of the compared models.
    models = [tag for tag in models if not is_judge_model(tag)]
    rows: list[dict[str, Any]] = []
    skipped: list[dict[str, str]] = []
    n = max(len(models), 1)

    judge_models_used = resolve_judge_models()
    judge_model_used = JUDGE_NAME
    judge_panel_adapters: list[tuple[str, LlmAdapter]] = []
    judge_skip: str | None = None
    if judge_adapter is not None:
        judge_panel_adapters = [(JUDGE_NAME, judge_adapter)]
    elif use_judge if use_judge is not None else product_judge_enabled():
        # Same rule as the Scorecards race: the in-app switch plus OPENROUTER_API_KEY.
        # PAYLOQ_CLOUD_BENCH is a command-line bench flag and is not needed here.
        sid = judge_scenario_id(pack)
        if sid is None:
            judge_skip = NOT_SYNTHETIC_REASON
        else:
            try:
                judge_panel_adapters = [(JUDGE_NAME, _product_judge_adapter(sid))]
            except Exception as exc:  # noqa: BLE001
                judge_skip = mask_secrets(f"judge {JUDGE_NAME} unavailable: {exc}")
    elif use_judge is False:
        judge_skip = JUDGE_NOT_CHOSEN_REASON
    else:
        # In-app switch only. PAYLOQ_CLOUD_BENCH must not open a live request.
        judge_skip = PRODUCT_JUDGE_OFF_REASON

    for i, tag in enumerate(models):
        if on_progress is not None:
            # Map compare phase into roughly 55–95%.
            pct = 55 + int(40 * i / n)
            on_progress(
                pct,
                "compare",
                f"Comparing model {i + 1}/{len(models)}: {tag}",
                f"Verrataan mallia {i + 1}/{len(models)}: {tag}",
            )
        try:
            adapter = get_adapter(
                "ollama",
                fallback_stub=False,
                model=tag,
                host=host or DEFAULT_OLLAMA_HOST,
                timeout_s=timeout_s,
                # One try per question: a retry after a timeout doubles the wait.
                http_timeout_retries=0,
            )
            row = score_model_on_pack(
                adapter=adapter,
                model=tag,
                description_fi=desc_fi,
                description_en=desc_en,
                options=options,
                parameter_key=key,
                pack_summary=summary,
                language=language,
                judge_model=judge_model_used,
            )
            server = host or DEFAULT_OLLAMA_HOST
            loaded = [m for m in ollama_loaded_models(server) if m["model"] == tag]
            row["resource_use"] = resource_use(loaded[0] if loaded else None, row)
            rows.append(row)
            # Free the memory before the next model loads.
            ollama_unload(server, tag)
        except Exception as exc:  # noqa: BLE001
            if is_timeout_text(str(exc)) or isinstance(exc, TimeoutError):
                rows.append(
                    {
                        "model": tag,
                        "status": "timeout",
                        "timeout": True,
                        "excluded_from_ranking": True,
                        "parameter_score": None,
                        "reading_score": None,
                        "mom_score": None,
                        "interpretation_score": None,
                        "fi_quality_score": None,
                        "judge_model": JUDGE_NAME,
                        "judge_name": JUDGE_NAME,
                        "judge_score": None,
                        "failed_judge_count": 0,
                        "notes": "timeout",
                        "composite_score": None,
                    }
                )
            else:
                skipped.append({"model": tag, "reason": str(exc)})

    if on_progress is not None and judge_panel_adapters:
        on_progress(
            96,
            "compare",
            "The judge compares the answers side by side",
            "Tuomari vertaa vastauksia rinnakkain",
        )
    side_by_side = _apply_side_by_side(
        rows,
        judge_adapter=judge_panel_adapters[0][1] if judge_panel_adapters else None,
        judge_skip=judge_skip,
        pack_summary=summary,
        language=language,
    )
    slots = {str(item.get("model")): item for item in lineup or []}
    for row in rows:
        reason = failure_reason(row, timeout_s=_effective_timeout(timeout_s))
        if reason:
            row["failure_reason_en"], row["failure_reason_fi"] = reason
        row.pop("_interpretation_raw", None)
        row.pop("_question", None)
        row.pop("_stop_kind", None)
        slot = slots.get(str(row.get("model")))
        if slot:
            row["slot"] = slot.get("slot")
            row["slot_label_en"] = slot.get("slot_label_en")
            row["slot_label_fi"] = slot.get("slot_label_fi")

    rankable = [row for row in rows if not excluded_from_ranking(row)]
    recommended = None
    if rankable:
        # Code scores first; where they tie, the judge's side-by-side order decides.
        recommended = max(
            rankable,
            key=lambda r: (
                float(r.get("composite_score") or 0.0),
                -int(r.get("side_by_side_rank") or 999),
            ),
        )["model"]

    judge_dashboard: list[dict[str, Any]] = []
    for j_tag in judge_models_used:
        cells = [
            cell
            for row in rows
            for cell in (row.get("judge_panel") or [])
            if cell.get("judge_model") == j_tag
        ]
        stats = aggregate_judge_panel(cells)
        judge_dashboard.append(
            {
                "judge_model": j_tag,
                "mean_score": stats["avg"],
                "n_scored": stats["n_scored"],
                "failed_judge_count": stats["failed_judge_count"],
                "is_primary": j_tag == judge_model_used,
            }
        )

    from payloq_api.services.hardware import machine_details

    gpu_used = any(
        float((row.get("resource_use") or {}).get("gpu_memory_gb") or 0) > 0 for row in rows
    )
    has_memory = any("memory_gb" in (row.get("resource_use") or {}) for row in rows)
    payload: dict[str, Any] = {
        "version": 5,
        "hardware": machine_details(
            host or DEFAULT_OLLAMA_HOST, gpu_used=gpu_used if has_memory else None
        ),
        "principle": "code calculates; models extract/interpret only",
        "pack_model": pack_model or DEFAULT_OLLAMA_MODEL,
        "judge_model": judge_model_used,
        "judge_name": JUDGE_NAME,
        "judge_in_comparison_set": False,
        "judge_models": judge_models_used,
        "judge_dashboard": judge_dashboard,
        "failed_judge_count": sum(
            int(row.get("failed_judge_count") or 0) for row in judge_dashboard
        ),
        "judge_role": (
            f"The only judge is {JUDGE_NAME}. It is named and is not in the comparison "
            "set. It reads all answers side by side, without model names, and ranks them "
            "against each other. Failed judges score 0 and are left out of the average; the failed "
            "count is reported. Timeouts are marked and left out of the ranking. "
            "The judge runs when live judging is switched on and the OpenRouter key is set."
        ),
        "judge_skipped": judge_skip,
        "side_by_side": side_by_side,
        "lineup": list(lineup or []),
        "models": rows,
        "skipped": skipped,
        "recommended_model": recommended,
        "shortlist_default": list(DEFAULT_COMPARE_MODELS),
        "judge_shortlist_default": [JUDGE_NAME],
        "fi_band_legend": {
            "high": "≥ 0.75",
            "mid": "0.40–0.75",
            "low": "< 0.40",
            "n/a": "skipped / EN-only prompt",
        },
        "score_weights": {
            "parameter": 0.25,
            "reading": 0.25,
            "mom": 0.15,
            "interpretation": 0.25,
            "fi_quality": 0.10,
        },
    }

    if out_dir is not None:
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "comparison.json").write_text(
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        answers_root = out_dir / "compare_answers"
        for row in rows:
            safe = str(row["model"]).replace(":", "_").replace("/", "_")
            d = answers_root / safe
            d.mkdir(parents=True, exist_ok=True)
            (d / "interpretation.txt").write_text(
                str(row.get("interpretation_answer") or ""), encoding="utf-8"
            )
            (d / "parameters.json").write_text(
                json.dumps(row.get("predicted_parameters") or {}, indent=2, ensure_ascii=False)
                + "\n",
                encoding="utf-8",
            )

    return payload


def load_comparison(artifact_dir: str | Path | None) -> dict[str, Any] | None:
    if not artifact_dir:
        return None
    path = Path(artifact_dir) / "comparison.json"
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None
