"""User changes to a ready-made scenario before it is generated again.

A change is keyed by a field's place in ``input.json`` (the field map's
``output_location``, e.g. ``options.company_size``), so every field the screens
show can be changed the same way. Nothing here knows about a particular scenario.
"""

from __future__ import annotations

import copy
import math
from typing import Any

from payloq_generator.consistency import ParameterConsistencyError, require_consistent
from payloq_generator.params_clamp import clamp_parameters
from payloq_schemas.company_size import parse_company_size, size_revenue_scale
from payloq_schemas.constants import MONTHS_MAX, MONTHS_MIN
from payloq_schemas.field_map import load_field_map
from payloq_schemas.models import GeneratorInput, ParametersFromLanguageModel

PARAMS = "parameters_from_language_model"
_EDITABLE_FORMATS = {"eur", "days", "percent", "text"}
# Options that are not in the field map but change the generated pack.
_EXTRA_FIELDS: dict[str, dict[str, Any]] = {
    "options.months": {
        "format": "months",
        "label": {"en": "Months of history", "fi": "Historian kuukaudet"},
    },
}


class OverrideError(ValueError):
    """A change that cannot be applied; the message is shown to the user."""


def editable_fields() -> dict[str, dict[str, Any]]:
    """Every field a user may change: its ``input.json`` path, format, labels, keys."""
    out: dict[str, dict[str, Any]] = {}
    for row in load_field_map():
        if row.format not in _EDITABLE_FORMATS:
            continue
        out[row.output_location] = {
            "format": row.format,
            "label": {"en": row.label("en"), "fi": row.label("fi")},
            "engine_keys": tuple(row.engine_keys),
        }
    for path, meta in _EXTRA_FIELDS.items():
        out[path] = {**meta, "engine_keys": ()}
    return out


def _get(data: dict[str, Any], path: str) -> Any:
    section, key = path.split(".", 1)
    return (data.get(section) or {}).get(key)


def _number(path: str, value: Any) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise OverrideError(f"{path}: '{value}' is not a number.") from exc
    if not math.isfinite(number):
        raise OverrideError(f"{path}: '{value}' is not a number.")
    return number


def _same(a: Any, b: Any) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(float(a) - float(b)) < 1e-9
    return a == b


def apply_overrides(
    input_json: dict[str, Any],
    overrides: dict[str, Any] | None,
    *,
    scale_money_to_size: bool = False,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Return the changed ``input.json`` and a list of what changed.

    Empty values (None or "") mean "keep". Raises ``OverrideError`` for an unknown
    field, a value of the wrong kind, or parameters that no longer fit together.
    """
    data = copy.deepcopy(input_json)
    data.setdefault("options", {})
    params = data.setdefault(PARAMS, {})
    sources = params.setdefault("field_sources", {}) or {}
    params["field_sources"] = sources
    fields = editable_fields()
    param_names = set(ParametersFromLanguageModel.model_fields)
    changes: list[dict[str, Any]] = []
    touched: set[str] = set()

    for path, raw in (overrides or {}).items():
        if raw is None or (isinstance(raw, str) and not raw.strip()):
            continue
        meta = fields.get(path)
        if meta is None:
            raise OverrideError(f"{path} cannot be changed here.")
        section, key = path.split(".", 1)
        before = _get(data, path)
        fmt = meta["format"]
        if fmt == "text":
            value: Any = str(raw).strip()
            if key == "company_size":
                try:
                    value = parse_company_size(value)
                except ValueError as exc:
                    raise OverrideError(str(exc)) from exc
        elif fmt == "months":
            value = int(_number(path, raw))
            if not MONTHS_MIN <= value <= MONTHS_MAX:
                raise OverrideError(
                    f"Months must be between {MONTHS_MIN} and {MONTHS_MAX}."
                )
        else:
            value = _number(path, raw)
            if fmt == "days" and value <= 0:
                raise OverrideError(f"{path}: days must be above zero.")
        if _same(before, value):
            continue
        data[section][key] = value
        touched.add(key)
        if section == PARAMS:
            sources[key] = "stated"
            if fmt == "percent":
                # A percent field may also drive a fraction key (5 % -> 0.05).
                for other in meta["engine_keys"]:
                    if other != key and other in param_names and "percent" not in other:
                        params[other] = value / 100.0
                        sources[other] = "stated"
                        touched.add(other)
        changes.append(
            {"path": path, "label": meta["label"], "format": fmt, "from": before, "to": value}
        )

    size_change = next((c for c in changes if c["path"] == "options.company_size"), None)
    if scale_money_to_size and size_change and size_change["from"]:
        try:
            factor = size_revenue_scale(size_change["from"], size_change["to"])
        except ValueError as exc:
            raise OverrideError(str(exc)) from exc
        if abs(factor - 1.0) > 1e-9:
            for key, value in list(params.items()):
                if key in touched or not key.endswith("_eur"):
                    continue
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    params[key] = round(float(value) * factor, 2)
            for event in params.get("one_off_events") or []:
                if isinstance(event, dict) and isinstance(event.get("amount_eur"), (int, float)):
                    event["amount_eur"] = round(float(event["amount_eur"]) * factor, 2)
            changes.append(
                {
                    "path": "scale_money_to_size",
                    "label": {
                        "en": "Money figures scaled to the new size",
                        "fi": "Rahamäärät skaalattu uuteen kokoon",
                    },
                    "format": "factor",
                    "from": 1,
                    "to": round(factor, 3),
                }
            )

    if changes:
        try:
            inp = GeneratorInput.model_validate(data)
            clamped, _clips = clamp_parameters(inp.parameters_from_language_model)
            require_consistent(clamped)
        except ParameterConsistencyError as exc:
            raise OverrideError(str(exc)) from exc
        except ValueError as exc:
            raise OverrideError(str(exc)) from exc
    return data, changes
