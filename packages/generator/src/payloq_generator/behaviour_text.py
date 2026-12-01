"""Plain-language behaviour of a preset, from the generator's own paths.

The profile is whatever ``_infer_profile`` returns (the same call ``generate_pack``
makes). The sentences are ``expectation_lines`` for that profile (the same
strings the validator uses). Figures are field-map labels and
``format_field_value``, plus one-off events from ``_collect_one_off_events``.
The stored scenario blurb is not read.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from payloq_schemas.behaviour_expectations import expectation_lines
from payloq_schemas.field_map import (
    build_field_summary_rows,
    field_map_by_input_name,
    format_field_value,
)
from payloq_schemas.models import GeneratorInput

from payloq_generator.engine import _collect_one_off_events, _infer_profile

# Field-map rows that name the inputs the cash generator actually branches on.
_DRIVER_FIELDS: tuple[str, ...] = (
    "revenue_monthly_eur",
    "starting_cash_eur",
    "dso_days",
    "dpo_days",
)


def _sentence(text: str) -> str:
    cleaned = " ".join(text.split())
    if not cleaned:
        return ""
    if cleaned[-1] not in ".!?":
        return cleaned + "."
    return cleaned


def _fact(label: str, display: str, lang: str) -> str:
    if lang == "fi":
        return f"{label} on {display}."
    return f"{label} is {display}."


def _growth_fact(params: dict[str, Any], lang: str) -> str | None:
    row = field_map_by_input_name()["growth_per_month_percent"]
    raw = params.get("growth_per_month_percent")
    fmt_row = row
    if raw is None:
        fraction = params.get("monthly_revenue_growth")
        if fraction is None:
            return None
        raw = fraction
        # monthly_revenue_growth is a fraction. The field map's percent format
        # expects already-percent numbers, so use the fraction formatter.
        fmt_row = replace(row, format="fraction")
    display = format_field_value(fmt_row, raw, lang=lang)
    if display in {"", "—"}:
        return None
    return _fact(row.label(lang), display, lang)


def _one_off_fact(inp: GeneratorInput, lang: str) -> str | None:
    events = _collect_one_off_events(inp.parameters_from_language_model)
    if not events:
        return None
    payload = [
        {
            "amount_eur": event.amount_eur,
            "month_index": event.month_index,
            "direction": event.direction,
        }
        for event in events
    ]
    row = field_map_by_input_name()["one_off_events"]
    display = format_field_value(row, payload, lang=lang)
    if display in {"", "—"}:
        return None
    return _fact(row.label(lang), display, lang)


def _driver_facts(inp: GeneratorInput, lang: str) -> list[str]:
    params = inp.parameters_from_language_model.model_dump()
    options = inp.options.model_dump()
    by_name = {
        row["input_name"]: row
        for row in build_field_summary_rows(params=params, options=options, lang=lang)
    }
    facts: list[str] = []
    revenue = by_name.get("revenue_monthly_eur")
    if revenue and revenue.get("value") is not None and revenue.get("display") not in {None, "—"}:
        facts.append(_fact(str(revenue["label"]), str(revenue["display"]), lang))
    growth = _growth_fact(params, lang)
    if growth:
        facts.append(growth)
    for name in _DRIVER_FIELDS:
        if name == "revenue_monthly_eur":
            continue
        row = by_name.get(name)
        if not row or row.get("value") is None or row.get("display") in {None, "—"}:
            continue
        facts.append(_fact(str(row["label"]), str(row["display"]), lang))
    one_off = _one_off_fact(inp, lang)
    if one_off:
        facts.append(one_off)
    return facts


def describe_behaviour(inp: GeneratorInput) -> dict[str, Any]:
    """Behaviour text for a generator input. Does not read ``scenario_description``."""
    profile = _infer_profile(inp)
    lines_en = [_sentence(line) for line in expectation_lines(profile, "en")]
    lines_fi = [_sentence(line) for line in expectation_lines(profile, "fi")]
    lines_en.extend(_driver_facts(inp, "en"))
    lines_fi.extend(_driver_facts(inp, "fi"))
    return {
        "profile": profile,
        "lines_en": lines_en,
        "lines_fi": lines_fi,
        "description_en": " ".join(lines_en),
        "description_fi": " ".join(lines_fi),
    }
