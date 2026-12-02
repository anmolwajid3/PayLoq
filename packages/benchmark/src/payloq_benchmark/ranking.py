"""Scorecard selection for the signed-in Scorecards view.

The best three are models with a stored composite, ordered by that score
(descending) and stored latency (ascending). Spot-check agreement is advisory
and does not remove a finished result. An explicit human withhold still does.
The why-sentence is a fixed template filled from those stored numbers. This
module does not call a model.
"""

from __future__ import annotations

import math
import re
from typing import Any

AGREEMENT_THRESHOLD = 0.80
TOP_LIMIT = 3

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


def justification_uses_stored_numbers(text: str, rows: list[dict[str, Any]]) -> bool:
    """True when every number left after the model names is stored on ``rows``.

    The count of ``rows`` is a stored fact. Digits that are part of a model
    name are not scores.
    """
    allowed = _stored_numbers(rows)
    allowed.add(float(len(rows)))
    scrubbed = text
    names = sorted(
        {str(row.get("model") or "") for row in rows if row.get("model")},
        key=len,
        reverse=True,
    )
    for name in names:
        scrubbed = scrubbed.replace(name, " ")
    for match in _NUMBER_RE.findall(scrubbed):
        value = float(match)
        if not any(math.isclose(value, known, rel_tol=0.0, abs_tol=1e-9) for known in allowed):
            return False
    return True


def why_these(selected: list[dict[str, Any]]) -> dict[str, str]:
    """Fixed bilingual template. Numbers come from ``selected`` only."""
    if not selected:
        return {
            "en": "No ranked models to show.",
            "fi": "Ei rankattuja malleja näytettäväksi.",
        }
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
            lat = _format_num(latency)
            parts_en.append(f"{model} composite {composite} latency {lat} ms")
            parts_fi.append(f"{model} yhdistelmä {composite} viive {lat} ms")
    n_text = _format_num(float(len(selected)))
    joined_en = "; ".join(parts_en)
    joined_fi = "; ".join(parts_fi)
    if len(selected) == 1:
        sentences = {
            "en": (
                f"Showing {n_text} ranked model by composite score then latency: "
                f"{joined_en}."
            ),
            "fi": (
                f"Näytetään {n_text} rankattu malli yhdistelmäpisteen ja viiveen mukaan: "
                f"{joined_fi}."
            ),
        }
    else:
        sentences = {
            "en": (
                f"Showing {n_text} ranked models by composite score then latency: "
                f"{joined_en}."
            ),
            "fi": (
                f"Näytetään {n_text} rankattua mallia yhdistelmäpisteen ja viiveen mukaan: "
                f"{joined_fi}."
            ),
        }
    for sentence in sentences.values():
        if not justification_uses_stored_numbers(sentence, selected):
            raise RuntimeError("justification included a number that is not stored")
    return sentences


def select_top_ranked(
    rows: list[dict[str, Any]], *, limit: int = TOP_LIMIT
) -> list[dict[str, Any]]:
    """Ranked rows only, composite descending, latency ascending on ties."""
    eligible = [row for row in rows if _eligible(row)]

    def sort_key(row: dict[str, Any]) -> tuple[float, float, str]:
        composite = _required_number(row, ("composite", "composite_score"))
        latency = _number(row, ("latency_ms", "avg_latency_ms"))
        lat_key = latency if latency is not None else math.inf
        return (-composite, lat_key, str(row.get("model") or ""))

    eligible.sort(key=sort_key)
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


def race_catalog() -> list[dict[str, Any]]:
    """Models the race may run, plus the optional entry that stays off."""
    entries: list[dict[str, Any]] = []
    for model in RACE_ON:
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


def build_scorecard_view(rows: list[dict[str, Any]] | None) -> dict[str, Any]:
    """Read-model for Scorecards. Missing rows stay out of the best three."""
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

    selected = select_top_ranked(display)
    selected_names = {str(row.get("model") or "") for row in selected}
    why = why_these(selected)
    top = [_card(row, reason=None) for row in selected]
    others = [
        _card(row, reason=exclusion_reason(row, selected_names))
        for row in display
        if str(row.get("model") or "") not in selected_names
    ]
    race = apply_run_availability(race_catalog(), stored)
    fingpt = next(item for item in race if item["model"] == FINGPT_TAG)
    return {
        "judge": {
            "name": JUDGE_NAME,
            "wire_model": JUDGE_WIRE,
            "provider": "openrouter",
        },
        "agreement_threshold": AGREEMENT_THRESHOLD,
        "top_limit": TOP_LIMIT,
        "top_count": len(top),
        "top": top,
        "why": why,
        "others": others,
        "race": race,
        "fingpt": dict(fingpt),
    }


def exclusion_reason(row: dict[str, Any], selected_names: set[str]) -> str | None:
    """Why a model is outside the shown ranked set. None when it is inside."""
    model = str(row.get("model") or "")
    if model in selected_names:
        return None
    if row.get("stored") is False:
        if _is_optional_off(model):
            return "Optional model, off."
        return "No stored scorecard yet."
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
    if _number(row, ("composite", "composite_score")) is None:
        return "No stored composite score."
    return "Ranked, outside the shown set."


def _eligible(row: dict[str, Any]) -> bool:
    model = str(row.get("model") or "")
    if not model or row.get("stored") is False:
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
    # Agreement below 80% and a missing spot-check stay on the card as advice.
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
    card: dict[str, Any] = {
        "model": str(row.get("model") or ""),
        "status": status,
        "composite": _number(row, ("composite", "composite_score")),
        "latency_ms": _number(row, ("latency_ms", "avg_latency_ms")),
        "resource_use": resource if stored else None,
        "spot_check_status": spot,
        "agreement": _number(row, ("agreement",)) if stored else None,
        "exclusion_reason": reason,
    }
    for public, keys in _SCORE_FIELDS.items():
        card[public] = _number(row, keys) if stored else None
    return card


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
