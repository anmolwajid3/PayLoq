"""Scorecard selection for the signed-in Scorecards view.

A recommendation is models whose status is ranked (agreement at least 80%).
Provisional rows stay visible and are not a recommendation. Latency is quoted
as whole milliseconds. The why-sentence is a fixed template filled from each
model's own stored numbers. This module does not call a model.
"""

from __future__ import annotations

import math
import re
from typing import Any

AGREEMENT_THRESHOLD = 0.80
TOP_LIMIT = 3

COST_FIELDS_NOTE = "cost fields not counted: parser does not read them."
FINGPT_WARNING_EN = (
    "FinGPT is unverified. It stays out of the ranking until a Mac pull of this tag is verified."
)
FINGPT_WARNING_FI = (
    "FinGPT on vahvistamatta. Se ei ole rankingissa, ennen kuin tämän tagin "
    "Mac-lataus on vahvistettu."
)

STATUS_RANKED = "ranked"
STATUS_BELOW = "below_threshold"
STATUS_PENDING = "decision_pending"
STATUS_WITHHELD = "withheld"
STATUS_UNAVAILABLE = "unavailable"
STATUS_TIMED_OUT = "timed_out"
RANKING_STATUSES = frozenset(
    {STATUS_RANKED, STATUS_BELOW, STATUS_PENDING, STATUS_WITHHELD}
)

JUDGE_NAME = "claude-sonnet-5-5"
JUDGE_WIRE = "anthropic/claude-sonnet-5.5"

# Verified on the Mac: this Ollama tag is in the race, not an unavailable cell.
FINGPT_TAG = "hf.co/gaianet/FinGPT-MT-Llama-3-8B-LoRA-GGUF:Q4_K_M"
RACE_ON: tuple[str, ...] = (
    "mistral:7b",
    "phi3:mini",
    "gemma2:2b",
    "llama3.1:8b",
    FINGPT_TAG,
)
OPTIONAL_OFF: tuple[str, ...] = ("gemma2:9b",)
_FINGPT_ALIASES = frozenset({FINGPT_TAG, "FinGPT", "fingpt"})

_NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")
_SECRET_FIELDS = frozenset(
    {
        "api_key",
        "apikey",
        "openrouter_api_key",
        "anthropic_api_key",
        "authorization",
        "access_token",
        "token",
        "password",
        "secret",
    }
)
_SCORE_FIELDS: dict[str, tuple[str, ...]] = {
    "parameter_score": ("parameter_score", "avg_parameter"),
    "reading_score": ("reading_score", "avg_reading"),
    "mom_score": ("mom_score", "avg_mom"),
    "interpretation_score": ("interpretation_score", "avg_interpretation"),
    "judge_score": ("judge_score", "avg_judge"),
}


def agreement_status(agreement: float | None, *, withheld: bool = False) -> str:
    """Map a stored agreement share to a ranking status.

    Exact 80% is ranked. Anything lower is below threshold. A withheld
    decision overrides the share. A missing share is still awaiting a human.
    """
    if withheld:
        return STATUS_WITHHELD
    if agreement is None:
        return STATUS_PENDING
    if float(agreement) >= AGREEMENT_THRESHOLD:
        return STATUS_RANKED
    return STATUS_BELOW


def resolve_status(row: dict[str, Any]) -> str:
    """Stored status wins. Agreement is used only when status was not stored."""
    if row.get("withheld") is True or str(row.get("human_decision") or "") == "withheld":
        return STATUS_WITHHELD
    explicit = row.get("status")
    if explicit in RANKING_STATUSES:
        return str(explicit)
    if "agreement" in row:
        raw = row.get("agreement")
        if raw is None:
            return STATUS_PENDING
        return agreement_status(float(raw))
    return STATUS_PENDING


def whole_milliseconds(value: float) -> int:
    """Latency as a whole millisecond count. Not seconds, not a long float."""
    return int(round(float(value)))


def _with_whole_latency(row: dict[str, Any]) -> dict[str, Any]:
    copied = dict(row)
    latency = _number(copied, ("latency_ms", "avg_latency_ms"))
    if latency is not None:
        copied["latency_ms"] = whole_milliseconds(latency)
    return copied


def _name_spans(text: str, names: list[str]) -> list[tuple[int, int, str]]:
    used: list[tuple[int, int]] = []
    found: list[tuple[int, int, str]] = []
    for name in sorted({name for name in names if name}, key=len, reverse=True):
        start = 0
        while True:
            idx = text.find(name, start)
            if idx < 0:
                break
            end = idx + len(name)
            if any(not (end <= left or idx >= right) for left, right in used):
                start = idx + 1
                continue
            used.append((idx, end))
            found.append((idx, end, name))
            start = end
    found.sort()
    return found


def justification_uses_stored_numbers(text: str, rows: list[dict[str, Any]]) -> bool:
    """True when each number sits on the model whose clause contains it.

    Digits inside a model name are not scores. A count of models is not stored
    on a model, so a set-size digit fails. A number stored only on another
    model fails.
    """
    spans = _name_spans(text, [str(row.get("model") or "") for row in rows])
    if not spans:
        return _NUMBER_RE.search(text) is None
    if _NUMBER_RE.search(text[: spans[0][0]]):
        return False
    by_name = {str(row.get("model") or ""): row for row in rows if row.get("model")}
    for index, (_start, end, name) in enumerate(spans):
        next_start = spans[index + 1][0] if index + 1 < len(spans) else len(text)
        clause = text[end:next_start].replace(name, " ")
        allowed = _stored_numbers([by_name.get(name, {})])
        for match in _NUMBER_RE.findall(clause):
            value = float(match)
            if not any(math.isclose(value, known, rel_tol=0.0, abs_tol=1e-9) for known in allowed):
                return False
    return True


def why_these(selected: list[dict[str, Any]]) -> dict[str, str]:
    """Fixed bilingual template. Each clause uses that model's stored numbers.

    Latency is the whole-millisecond integer already stored on the row.
    """
    if not selected:
        return {"en": "", "fi": ""}
    parts_en: list[str] = []
    parts_fi: list[str] = []
    for row in selected:
        model = str(row.get("model") or "")
        composite = _format_num(_required_number(row, ("composite", "composite_score")))
        latency = _number(row, ("latency_ms", "avg_latency_ms"))
        if latency is None:
            parts_en.append(f"{model} composite {composite}")
            parts_fi.append(f"{model} yhdistelmä {composite}")
        else:
            lat = _format_num(float(whole_milliseconds(latency)))
            parts_en.append(f"{model} composite {composite} latency {lat} ms")
            parts_fi.append(f"{model} yhdistelmä {composite} viive {lat} ms")
    joined_en = "; ".join(parts_en)
    joined_fi = "; ".join(parts_fi)
    sentences = {
        "en": f"Ranked by composite score then latency: {joined_en}.",
        "fi": f"Rankattu yhdistelmäpisteen ja viiveen mukaan: {joined_fi}.",
    }
    quoted = [_with_whole_latency(row) for row in selected]
    for sentence in sentences.values():
        if not justification_uses_stored_numbers(sentence, quoted):
            raise RuntimeError("justification included a number that is not stored")
    return sentences


def select_top_ranked(
    rows: list[dict[str, Any]],
    *,
    limit: int | None = None,
    fingpt_verified: bool = False,
) -> list[dict[str, Any]]:
    """Ranked rows only, composite descending, latency ascending on ties.

    ``limit`` is optional. The scorecard view does not pass one.
    """
    eligible = [row for row in rows if _eligible(row, fingpt_verified=fingpt_verified)]

    def sort_key(row: dict[str, Any]) -> tuple[float, float, str]:
        composite = _required_number(row, ("composite", "composite_score"))
        latency = _number(row, ("latency_ms", "avg_latency_ms"))
        lat_key = latency if latency is not None else math.inf
        return (-composite, lat_key, str(row.get("model") or ""))

    eligible.sort(key=sort_key)
    if limit is None:
        return eligible
    return eligible[:limit]


def canonical_model(model: str) -> str:
    """Race tag for a stored name. FinGPT aliases share one tag."""
    if model in _FINGPT_ALIASES:
        return FINGPT_TAG
    return model


def apply_run_availability(
    entries: list[dict[str, Any]], rows: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Mark a configured race model unavailable when the stored row says so.

    The optional model stays off until a run includes it. A missing row does
    not change the catalog.
    """
    by_model: dict[str, dict[str, Any]] = {}
    for row in rows:
        if row.get("stored") is False:
            continue
        model = canonical_model(str(row.get("model") or ""))
        if model and model not in by_model:
            by_model[model] = row
    updated: list[dict[str, Any]] = []
    for entry in entries:
        item = dict(entry)
        row = by_model.get(str(item.get("model") or ""))
        if row is not None and _unavailable_row(row):
            item["availability"] = STATUS_UNAVAILABLE
            item["message"] = None
            item["message_fi"] = None
        elif item.get("optional") and row is not None and row.get("race_included") is True:
            item["availability"] = "on"
            item["included"] = True
        updated.append(item)
    return updated


def race_catalog(*, fingpt_verified: bool = False) -> list[dict[str, Any]]:
    """Models the race may run, plus the optional entry that stays off.

    FinGPT stays unverified until a Mac pull probe records the tag.
    """
    entries: list[dict[str, Any]] = []
    for model in RACE_ON:
        if model == FINGPT_TAG and not fingpt_verified:
            entries.append(
                {
                    "model": model,
                    "included": False,
                    "optional": False,
                    "availability": "unverified",
                    "message": FINGPT_WARNING_EN,
                    "message_fi": FINGPT_WARNING_FI,
                }
            )
            continue
        entries.append(
            {
                "model": model,
                "included": True,
                "optional": False,
                "availability": "on",
                "message": None,
            }
        )
    for model in OPTIONAL_OFF:
        entries.append(
            {
                "model": model,
                "included": False,
                "optional": True,
                "availability": "off",
                "message": None,
            }
        )
    return entries


def build_scorecard_view(
    rows: list[dict[str, Any]] | None, *, fingpt_verified: bool = False
) -> dict[str, Any]:
    """Read-model for Scorecards. Only ranked models are a recommendation."""
    stored = [_clean_row(row) for row in (rows or [])]
    by_model: dict[str, dict[str, Any]] = {}
    for row in stored:
        model = str(row.get("model") or "")
        if model and model not in by_model:
            by_model[model] = row

    display: list[dict[str, Any]] = []
    catalog_names = [*RACE_ON, *OPTIONAL_OFF]
    for name in catalog_names:
        if name in by_model:
            display.append(by_model[name])
        else:
            display.append({"model": name, "stored": False})
    for model, row in by_model.items():
        if model not in catalog_names:
            display.append(row)

    selected = [
        _with_whole_latency(row)
        for row in select_top_ranked(display, fingpt_verified=fingpt_verified)
    ]
    selected_names = {str(row.get("model") or "") for row in selected}
    why = why_these(selected)
    top = [_card(row, reason=None) for row in selected]
    others = [
        _card(row, reason=exclusion_reason(row, selected_names, fingpt_verified=fingpt_verified))
        for row in display
        if str(row.get("model") or "") not in selected_names
    ]
    provisional = [
        card
        for card in others
        if card.get("composite") is not None
        or card.get("judge_score") is not None
        or card.get("parameter_score") is not None
    ]
    race = apply_run_availability(race_catalog(fingpt_verified=fingpt_verified), stored)
    fingpt = next(item for item in race if item["model"] == FINGPT_TAG)
    return {
        "judge": {
            "name": JUDGE_NAME,
            "wire_model": JUDGE_WIRE,
            "provider": "openrouter",
        },
        "agreement_threshold": AGREEMENT_THRESHOLD,
        "top_limit": len(top),
        "top_count": len(top),
        "top": top,
        "why": why,
        "others": others,
        "provisional": provisional,
        "recommendation_ready": len(top) > 0,
        "ranking_advisory": True,
        "cost_fields_note": COST_FIELDS_NOTE,
        "fingpt_warning": None if fingpt_verified else FINGPT_WARNING_EN,
        "fingpt_warning_fi": None if fingpt_verified else FINGPT_WARNING_FI,
        "race": race,
        "fingpt": dict(fingpt),
    }


def exclusion_reason(
    row: dict[str, Any], selected_names: set[str], *, fingpt_verified: bool = False
) -> str | None:
    """Why a model is outside the recommendation. None when it is inside."""
    model = str(row.get("model") or "")
    if model in selected_names:
        return None
    if row.get("stored") is False:
        if _is_optional_off(model):
            return "Optional model, off."
        if model == FINGPT_TAG and not fingpt_verified:
            return "FinGPT is unverified."
        return "No stored scorecard yet."
    if model == FINGPT_TAG and not fingpt_verified:
        return "FinGPT is unverified."
    if _unavailable_row(row):
        return "Unavailable."
    if _timed_out(row):
        return "Timed out."
    if _is_optional_off(model) and row.get("race_included") is not True:
        return "Optional model, off."
    if _is_judge(row):
        return "Judge is not a compare candidate."
    if row.get("excluded_from_ranking") is True or row.get(
        "excluded_from_local_recommendation"
    ) is True:
        return "Excluded from ranking."
    if _withheld(row):
        return "Human withheld this model."
    status = resolve_status(row)
    if status == STATUS_BELOW:
        return "Agreement is below the ranking threshold."
    if status == STATUS_PENDING:
        return "Spot-check is required before a recommendation."
    if _number(row, ("composite", "composite_score")) is None:
        return "No stored composite score."
    return "Ranked, outside the shown set."


def _eligible(row: dict[str, Any], *, fingpt_verified: bool = False) -> bool:
    model = str(row.get("model") or "")
    if not model or row.get("stored") is False:
        return False
    if model == FINGPT_TAG and not fingpt_verified:
        return False
    if _is_optional_off(model) and row.get("race_included") is not True:
        return False
    if _is_judge(row):
        return False
    if _unavailable_row(row) or _timed_out(row):
        return False
    if row.get("excluded_from_ranking") is True or row.get(
        "excluded_from_local_recommendation"
    ) is True:
        return False
    if _withheld(row):
        return False
    if resolve_status(row) != STATUS_RANKED:
        return False
    return _number(row, ("composite", "composite_score")) is not None


def _card(row: dict[str, Any], *, reason: str | None) -> dict[str, Any]:
    stored = row.get("stored") is not False
    status = operational_status(row) if stored else None
    if status is None and stored:
        status = resolve_status(row)
    spot = row.get("spot_check_status")
    if status in {STATUS_UNAVAILABLE, STATUS_TIMED_OUT}:
        spot = status
    elif spot not in RANKING_STATUSES:
        spot = status if status in RANKING_STATUSES else None
    resource = row.get("resource_use", row.get("resource"))
    latency = _number(row, ("latency_ms", "avg_latency_ms")) if stored else None
    if latency is not None:
        latency = float(whole_milliseconds(latency))
    markers = row.get("language_markers") if stored else None
    if not isinstance(markers, list):
        markers = []
    single = row.get("language_marker") if stored else None
    if single and str(single) not in {str(item) for item in markers}:
        markers = [str(single), *[str(item) for item in markers]]
    else:
        markers = [str(item) for item in markers if item]
    card: dict[str, Any] = {
        "model": str(row.get("model") or ""),
        "status": status,
        "composite": _number(row, ("composite", "composite_score")),
        "latency_ms": latency,
        "resource_use": resource if stored else None,
        "spot_check_status": spot,
        "agreement": _number(row, ("agreement",)) if stored else None,
        "exclusion_reason": reason,
        "judge_cap_count": _count(row, "judge_cap_count") if stored else 0,
        "failed_judge_count": _count(row, "failed_judge_count") if stored else 0,
        "flagged_answer_count": _count(row, "flagged_answer_count") if stored else 0,
        "tokens_in": _count_or_none(row, "tokens_in") if stored else None,
        "tokens_out": _count_or_none(row, "tokens_out") if stored else None,
        "tokens_total": _count_or_none(row, "tokens_total") if stored else None,
        "runs": _count_or_none(row, "runs") if stored else None,
        "language_markers": markers if stored else [],
    }
    for public, keys in _SCORE_FIELDS.items():
        card[public] = _number(row, keys) if stored else None
    return card


def _count(row: dict[str, Any], key: str) -> int:
    value = row.get(key)
    if isinstance(value, bool) or value is None:
        return 0
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _count_or_none(row: dict[str, Any], key: str) -> int | None:
    value = row.get(key)
    if isinstance(value, bool) or value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _clean_row(row: dict[str, Any]) -> dict[str, Any]:
    model = _canonical_model(str(row.get("model") or "").strip())
    cleaned: dict[str, Any] = {"model": model, "stored": True}
    for key, value in row.items():
        if str(key).lower() in _SECRET_FIELDS:
            continue
        if isinstance(value, dict):
            cleaned[key] = {
                inner_key: inner_value
                for inner_key, inner_value in value.items()
                if str(inner_key).lower() not in _SECRET_FIELDS
            }
        else:
            cleaned[key] = value
    cleaned["model"] = model
    cleaned["stored"] = True
    return cleaned


def _canonical_model(model: str) -> str:
    return canonical_model(model)


def operational_status(row: dict[str, Any]) -> str | None:
    """Run outcome that keeps a model out of the ranked set."""
    if _unavailable_row(row):
        return STATUS_UNAVAILABLE
    if _timed_out(row):
        return STATUS_TIMED_OUT
    return None


def _unavailable_row(row: dict[str, Any]) -> bool:
    if row.get("unavailable") is True:
        return True
    if str(row.get("run_status") or "") == STATUS_UNAVAILABLE:
        return True
    return str(row.get("status") or "") == STATUS_UNAVAILABLE


def best_by_scenario(cells: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """One winner per scenario: higher composite, then lower latency."""
    grouped: dict[str, list[dict[str, Any]]] = {}
    for cell in cells or []:
        if not isinstance(cell, dict):
            continue
        scenario_id = str(cell.get("scenario_id") or "").strip()
        model = str(cell.get("model") or "").strip()
        if not scenario_id or not model:
            continue
        if _number(cell, ("composite", "composite_score")) is None:
            continue
        grouped.setdefault(scenario_id, []).append(cell)
    winners: list[dict[str, Any]] = []
    for scenario_id in sorted(grouped):
        rows = grouped[scenario_id]

        def sort_key(row: dict[str, Any]) -> tuple[float, float, str]:
            composite = _required_number(row, ("composite", "composite_score"))
            latency = _number(row, ("latency_ms", "avg_latency_ms"))
            late = latency if latency is not None else math.inf
            return (-composite, late, str(row.get("model") or ""))

        rows.sort(key=sort_key)
        winner = rows[0]
        winners.append(
            {
                "scenario_id": scenario_id,
                "model": str(winner.get("model") or ""),
                "composite": _number(winner, ("composite", "composite_score")),
                "latency_ms": _number(winner, ("latency_ms", "avg_latency_ms")),
            }
        )
    return winners


def _withheld(row: dict[str, Any]) -> bool:
    if row.get("withheld") is True or str(row.get("human_decision") or "") == "withheld":
        return True
    return str(row.get("status") or "") == STATUS_WITHHELD


def _is_optional_off(model: str) -> bool:
    return model in OPTIONAL_OFF


def _is_judge(row: dict[str, Any]) -> bool:
    model = str(row.get("model") or "")
    if model in {JUDGE_NAME, JUDGE_WIRE} or model.startswith("cloud:"):
        return True
    return row.get("role") == "cloud_reference" or row.get("label") == "cloud reference"


def _timed_out(row: dict[str, Any]) -> bool:
    if row.get("timeout") is True:
        return True
    if str(row.get("status") or "") == STATUS_TIMED_OUT:
        return True
    return str(row.get("run_status") or "") in {"timeout", "timed_out"}


def _number(row: dict[str, Any], keys: tuple[str, ...]) -> float | None:
    for key in keys:
        value = row.get(key)
        if isinstance(value, bool) or value is None:
            continue
        if isinstance(value, (int, float)) and math.isfinite(float(value)):
            return float(value)
    return None


def _required_number(row: dict[str, Any], keys: tuple[str, ...]) -> float:
    value = _number(row, keys)
    if value is None:
        raise RuntimeError("ranked row is missing a stored number")
    return value


def _format_num(value: float) -> str:
    if math.isfinite(value) and float(value).is_integer():
        return str(int(value))
    return format(value, ".12f").rstrip("0").rstrip(".")


def _stored_numbers(rows: list[dict[str, Any]]) -> set[float]:
    found: set[float] = set()

    def walk(value: Any) -> None:
        if isinstance(value, bool) or value is None:
            return
        if isinstance(value, (int, float)):
            number = float(value)
            if math.isfinite(number):
                found.add(number)
            return
        if isinstance(value, dict):
            for inner in value.values():
                walk(inner)
            return
        if isinstance(value, list):
            for inner in value:
                walk(inner)

    for row in rows:
        walk(row)
    return found
