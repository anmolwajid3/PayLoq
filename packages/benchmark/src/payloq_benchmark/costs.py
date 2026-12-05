"""What running a model locally costs, and how much quality that money buys.

Work order B asks for cost-effectiveness, including a paid model that still runs
on the company's own machines. Every input is a setting people can change; none
is tied to a particular model or machine.

One *run* is one full check of a scenario: the parameters from the description,
the reading and change questions, and the written interpretation.

    yearly fixed costs = hardware price / years in use
                       + upkeep hours per year x hourly rate
                       + the model's licence fee per year (0 for open models)
    cost per run       = yearly fixed costs / runs per year
                       + power (kW) x run time (hours) x electricity price
    cost per 1k tokens = cost per run / (tokens per run / 1000)
    cost per quality   = cost per run / composite score (lower is better)
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any

SETTINGS_FILE = "cost_settings.json"


@dataclass
class CostSettings:
    hardware_price_eur: float = 3000.0
    hardware_years: float = 4.0
    power_watts: float = 350.0
    electricity_eur_per_kwh: float = 0.15
    upkeep_hours_per_year: float = 20.0
    upkeep_eur_per_hour: float = 60.0
    runs_per_year: float = 10_000.0
    # Model name -> licence fee per year (EUR). Missing models are free to use.
    licence_eur_per_year: dict[str, float] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


# Lower bounds for each number: a price may be 0, a divisor must be above 0.
_POSITIVE = {"hardware_years", "runs_per_year"}


class CostSettingsError(ValueError):
    """A cost setting is missing, not a number, or out of range."""


def _number(name: str, value: Any) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise CostSettingsError(f"{name} must be a number.") from exc
    if not math.isfinite(number):
        raise CostSettingsError(f"{name} must be a number.")
    if name in _POSITIVE and number <= 0:
        raise CostSettingsError(f"{name} must be above zero.")
    if number < 0:
        raise CostSettingsError(f"{name} cannot be negative.")
    return number


def settings_from_dict(
    data: dict[str, Any] | None, base: CostSettings | None = None
) -> CostSettings:
    """Settings from user input; fields left out keep the ``base`` (or default) values."""
    current = (base or CostSettings()).as_dict()
    for item in fields(CostSettings):
        if not data or item.name not in data or data[item.name] is None:
            continue
        if item.name == "licence_eur_per_year":
            raw = data[item.name]
            if not isinstance(raw, dict):
                raise CostSettingsError("licence_eur_per_year must map model names to yearly fees.")
            current[item.name] = {
                str(model).strip(): _number(f"Licence fee for {model}", fee)
                for model, fee in raw.items()
                if str(model).strip() and fee not in (None, "")
            }
        else:
            current[item.name] = _number(item.name, data[item.name])
    return CostSettings(**current)


def settings_path(artifact_dir: Path) -> Path:
    return Path(artifact_dir) / "scorecards" / SETTINGS_FILE


def load_settings(artifact_dir: Path) -> CostSettings:
    try:
        raw = json.loads(settings_path(artifact_dir).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return CostSettings()
    try:
        return settings_from_dict(raw if isinstance(raw, dict) else None)
    except CostSettingsError:
        return CostSettings()


def save_settings(artifact_dir: Path, data: dict[str, Any]) -> CostSettings:
    settings = settings_from_dict(data, load_settings(artifact_dir))
    path = settings_path(artifact_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(
        json.dumps(settings.as_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    tmp.replace(path)
    return settings


def _float(row: dict[str, Any], key: str) -> float | None:
    value = row.get(key)
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def row_cost(row: dict[str, Any], settings: CostSettings) -> dict[str, Any]:
    """Cost figures for one scorecard row. Unknown inputs leave a figure empty."""
    licence = float(settings.licence_eur_per_year.get(str(row.get("model") or ""), 0.0))
    hardware_year = settings.hardware_price_eur / settings.hardware_years
    upkeep_year = settings.upkeep_hours_per_year * settings.upkeep_eur_per_hour
    fixed_per_run = (hardware_year + upkeep_year + licence) / settings.runs_per_year

    latency_ms = _float(row, "latency_ms")
    electricity = None
    per_run = None
    if latency_ms is not None:
        hours = max(latency_ms, 0.0) / 3_600_000.0
        electricity = settings.power_watts / 1000.0 * hours * settings.electricity_eur_per_kwh
        per_run = fixed_per_run + electricity

    runs = _float(row, "runs")
    tokens_total = _float(row, "tokens_total")
    per_1k = None
    if per_run is not None and runs and tokens_total:
        tokens_per_run = tokens_total / runs
        if tokens_per_run > 0:
            per_1k = per_run / (tokens_per_run / 1000.0)

    composite = _float(row, "composite")
    per_quality = (
        per_run / composite if per_run is not None and composite and composite > 0 else None
    )

    def _round(value: float | None) -> float | None:
        return None if value is None else round(value, 6)

    return {
        "cost_per_run_eur": _round(per_run),
        "cost_per_1k_tokens_eur": _round(per_1k),
        "cost_per_quality_eur": _round(per_quality),
        "licence_eur_per_year": licence,
        "paid_licence": licence > 0,
        "breakdown": {
            "hardware_eur": _round(hardware_year / settings.runs_per_year),
            "upkeep_eur": _round(upkeep_year / settings.runs_per_year),
            "licence_eur": _round(licence / settings.runs_per_year),
            "electricity_eur": _round(electricity),
        },
    }
