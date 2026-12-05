"""Cost-effectiveness: settings people can change, including paid local models."""

from __future__ import annotations

import pytest
from payloq_benchmark.costs import (
    CostSettings,
    CostSettingsError,
    load_settings,
    row_cost,
    save_settings,
    settings_from_dict,
)


def _settings(**changes) -> CostSettings:
    base = {
        "hardware_price_eur": 4000.0,
        "hardware_years": 4.0,
        "power_watts": 400.0,
        "electricity_eur_per_kwh": 0.20,
        "upkeep_hours_per_year": 10.0,
        "upkeep_eur_per_hour": 50.0,
        "runs_per_year": 1000.0,
    }
    base.update(changes)
    return CostSettings(**base)


def test_cost_per_run_adds_fixed_costs_and_electricity() -> None:
    row = {
        "model": "m",
        "latency_ms": 36_000.0,
        "composite": 0.5,
        "tokens_total": 20_000,
        "runs": 10,
    }
    cost = row_cost(row, _settings())
    # Fixed: (4000/4 + 10*50) / 1000 = 1.5; electricity: 0.4 kW * 0.01 h * 0.20 = 0.0008
    assert cost["cost_per_run_eur"] == pytest.approx(1.5008)
    assert cost["breakdown"]["electricity_eur"] == pytest.approx(0.0008)
    assert cost["cost_per_1k_tokens_eur"] == pytest.approx(1.5008 / 2.0)
    assert cost["cost_per_quality_eur"] == pytest.approx(1.5008 / 0.5)
    assert cost["paid_licence"] is False


def test_a_paid_local_model_carries_its_licence_fee() -> None:
    settings = _settings(licence_eur_per_year={"paid-model:7b": 2000.0})
    free = row_cost({"model": "open:7b", "latency_ms": 1000.0, "composite": 0.8}, settings)
    paid = row_cost({"model": "paid-model:7b", "latency_ms": 1000.0, "composite": 0.8}, settings)
    assert paid["cost_per_run_eur"] - free["cost_per_run_eur"] == pytest.approx(2.0)
    assert paid["paid_licence"] is True
    assert paid["breakdown"]["licence_eur"] == pytest.approx(2.0)


def test_missing_figures_leave_costs_empty() -> None:
    cost = row_cost({"model": "m"}, _settings())
    assert cost["cost_per_run_eur"] is None
    assert cost["cost_per_quality_eur"] is None
    assert cost["cost_per_1k_tokens_eur"] is None


@pytest.mark.parametrize(
    "bad",
    [
        {"runs_per_year": 0},
        {"hardware_years": -1},
        {"power_watts": "lots"},
        {"licence_eur_per_year": {"m": -5}},
    ],
)
def test_bad_settings_are_refused(bad) -> None:
    with pytest.raises(CostSettingsError):
        settings_from_dict(bad)


def test_settings_are_saved_and_merged(tmp_path) -> None:
    assert load_settings(tmp_path) == CostSettings()
    save_settings(tmp_path, {"power_watts": 120, "licence_eur_per_year": {"x:1b": 99}})
    save_settings(tmp_path, {"electricity_eur_per_kwh": 0.3})
    loaded = load_settings(tmp_path)
    assert loaded.power_watts == 120
    assert loaded.electricity_eur_per_kwh == 0.3
    assert loaded.licence_eur_per_year == {"x:1b": 99.0}
