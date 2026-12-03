"""C2: scenario behaviour text comes from the generator and the validator's lines."""

from __future__ import annotations

import inspect
import json
from pathlib import Path

from payloq_generator.behaviour_text import describe_behaviour
from payloq_generator.engine import _infer_profile
from payloq_schemas.behaviour_expectations import expectation_lines
from payloq_schemas.field_map import field_map_by_input_name, format_field_value
from payloq_schemas.models import GeneratorInput
from payloq_validate import checks

ROOT = Path(__file__).resolve().parents[1] / "scenarios"

GOOD_EN = (
    "This healthy case is expected to make a profit across the months. "
    "This healthy case is expected to keep cash at or above zero. "
    "Monthly revenue is 205 000.00 €. "
    "Growth per month is 0.8%. "
    "Starting cash is 228 000.00 €. "
    "DSO is 38 days. "
    "DPO is 31 days."
)
GOOD_FI = (
    "Tämän terveen tapauksen odotetaan tuottavan voittoa koko jakson aikana. "
    "Tämän terveen tapauksen odotetaan pitävän kassan nollassa tai sen yläpuolella. "
    "Kuukausiliikevaihto on 205 000.00 €. "
    "Kasvu / kk on 0.8%. "
    "Alkukassa on 228 000.00 €. "
    "DSO on 38 pv. "
    "DPO on 31 pv."
)


def _input(slug: str) -> GeneratorInput:
    raw = json.loads((ROOT / slug / "input.json").read_text(encoding="utf-8"))
    return GeneratorInput.model_validate(raw)


def test_good_preset_snapshot_matches_generator_paths():
    inp = _input("good")
    text = describe_behaviour(inp)
    assert text["profile"] == _infer_profile(inp) == "good"
    assert text["description_en"] == GOOD_EN
    assert text["description_fi"] == GOOD_FI
    for line in expectation_lines("good", "en"):
        assert line in text["description_en"]
    revenue = field_map_by_input_name()["revenue_monthly_eur"]
    display = format_field_value(revenue, 205_000, lang="en")
    assert display in text["description_en"]
    # Stored marketing blurb is not the page text.
    assert "machine shop" not in text["description_en"].lower()
    assert "konepaja" not in text["description_fi"].lower()
    assert inp.scenario_description.en not in text["description_en"]
    assert inp.scenario_description.fi not in text["description_fi"]


def test_cash_critical_one_off_uses_generator_events():
    inp = _input("cash_critical")
    text = describe_behaviour(inp)
    assert text["profile"] == "cash_critical"
    row = field_map_by_input_name()["one_off_events"]
    display = format_field_value(
        row,
        [{"amount_eur": 80_000, "month_index": 9, "direction": "outflow"}],
        lang="en",
    )
    assert display in text["description_en"]
    assert expectation_lines("cash_critical", "en")[0] in text["description_en"]
    assert "machine shop" not in text["description_en"].lower()


def test_description_follows_infer_profile(monkeypatch):
    def forced(_inp):
        return "weak"

    monkeypatch.setattr("payloq_generator.behaviour_text._infer_profile", forced)
    text = describe_behaviour(_input("good"))
    assert text["profile"] == "weak"
    assert expectation_lines("weak", "en")[0] in text["description_en"]
    assert "make a profit" not in text["description_en"]


def test_validator_failures_use_the_same_expectation_lines():
    """VR-20 messages are the shared sentences plus how the pack missed them."""
    good = expectation_lines("good", "en")
    weak = expectation_lines("weak", "en")
    crit = expectation_lines("cash_critical", "en")
    later = expectation_lines("cash_turning_critical_later", "en")
    assert good[0] + ", and it does not." == (
        "This healthy case is expected to make a profit across the months, and it does not."
    )
    assert weak[1] + ", and cash grew." == (
        "This weak case is expected to end with less cash than it started with, and cash grew."
    )
    assert crit[1] == "For a tight-cash case, that usually happens in the first few weeks."
    assert later[1] == (
        "Cash is expected to fall month after month, so that at the recent pace "
        "it runs out in about three to eight months"
    )
    source = inspect.getsource(checks._check_behaviour)
    assert "expectation_lines(" in source
