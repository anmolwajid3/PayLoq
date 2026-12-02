"""T20 top-3 selection and T21 stored-number justification.

Figures in this file are synthetic. They are not copied from a benchmark run.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from payloq_api.services.judge_toggle import (
    product_judge_enabled,
    reset_judge_toggle,
    set_live_judging,
    snapshot,
)
from payloq_api.services.model_compare import run_model_comparison
from payloq_benchmark.ranking import (
    FINGPT_TAG,
    agreement_status,
    build_scorecard_view,
    justification_uses_stored_numbers,
    select_top_ranked,
)
from payloq_generator.engine import generate_pack, load_input

ROOT = Path(__file__).resolve().parents[1]
FAKE_OR = "sk-or-v1-fake-OPENROUTER-not-real"
FAKE_ANT = "sk-ant-fake-TESTKEY-not-real"


def _row(
    model: str,
    composite: float,
    latency_ms: float,
    *,
    status: str = "ranked",
    agreement: float | None = None,
    timeout: bool = False,
    resource_use: str = "cpu",
) -> dict:
    item = {
        "model": model,
        "status": status,
        "composite": composite,
        "latency_ms": latency_ms,
        "parameter_score": composite,
        "reading_score": composite,
        "mom_score": composite,
        "interpretation_score": composite,
        "judge_score": composite,
        "resource_use": resource_use,
        "spot_check_status": status,
    }
    if agreement is not None:
        item["agreement"] = agreement
    if timeout:
        item["timeout"] = True
    return item


def test_t20_top_three_composite_then_latency() -> None:
    rows = [
        _row("llama3.1:8b", 4, 30),
        _row("phi3:mini", 4, 10),
        _row("mistral:7b", 5, 40),
        _row("gemma2:2b", 3, 5),
    ]
    view = build_scorecard_view(rows)
    assert [row["model"] for row in view["top"]] == [
        "mistral:7b",
        "phi3:mini",
        "llama3.1:8b",
    ]
    assert view["top_count"] == 3
    assert view["top_limit"] == 3
    outside = next(row for row in view["others"] if row["model"] == "gemma2:2b")
    assert outside["exclusion_reason"] == "Ranked, outside the shown set."
    assert [row["model"] for row in select_top_ranked(rows)] == [
        "mistral:7b",
        "phi3:mini",
        "llama3.1:8b",
    ]


def test_t20_fewer_than_three_ranked_reports_the_count() -> None:
    """Agreement stays on the card. It does not shrink the best three."""
    rows = [
        _row("mistral:7b", 2, 15, agreement=0.80),
        _row("phi3:mini", 9, 1, status="below_threshold", agreement=0.79),
        _row("gemma2:2b", 8, 1, status="withheld"),
        _row("llama3.1:8b", 7, 1, status="decision_pending"),
    ]
    view = build_scorecard_view(rows)
    assert view["top_count"] == 3
    assert [row["model"] for row in view["top"]] == [
        "phi3:mini",
        "llama3.1:8b",
        "mistral:7b",
    ]
    assert "Showing 3 ranked models" in view["why"]["en"]
    reasons = {row["model"]: row["exclusion_reason"] for row in view["others"]}
    assert reasons["gemma2:2b"] == "Human withheld this model."
    assert "phi3:mini" not in reasons
    assert view["top"][0]["spot_check_status"] == "below_threshold"
    assert view["top"][0]["composite"] == 9
    assert view["top"][2]["judge_score"] == 2


def test_t20_agreement_threshold_and_blocks_non_ranked() -> None:
    assert agreement_status(0.80) == "ranked"
    assert agreement_status(0.79) == "below_threshold"
    assert agreement_status(None) == "decision_pending"
    assert agreement_status(1.0, withheld=True) == "withheld"
    rows = [
        {"model": "mistral:7b", "agreement": 0.80, "composite": 2, "latency_ms": 12},
        {"model": "phi3:mini", "agreement": 0.79, "composite": 9, "latency_ms": 1},
        {
            "model": "gemma2:2b",
            "status": "withheld",
            "agreement": 1.0,
            "composite": 8,
            "latency_ms": 1,
        },
        {
            "model": "llama3.1:8b",
            "status": "ranked",
            "timeout": True,
            "composite": 7,
            "latency_ms": 1,
        },
    ]
    view = build_scorecard_view(rows)
    assert [row["model"] for row in view["top"]] == ["phi3:mini", "mistral:7b"]
    reasons = {row["model"]: row["exclusion_reason"] for row in view["others"]}
    assert "phi3:mini" not in reasons
    assert view["top"][0]["spot_check_status"] == "below_threshold"
    assert reasons["gemma2:2b"] == "Human withheld this model."
    assert reasons["llama3.1:8b"] == "Timed out."


def test_t20_race_list_includes_verified_fingpt_and_optional_gemma() -> None:
    view = build_scorecard_view([])
    race = {row["model"]: row for row in view["race"]}
    assert race["mistral:7b"]["availability"] == "on"
    assert race["phi3:mini"]["availability"] == "on"
    assert race["gemma2:2b"]["availability"] == "on"
    assert race["llama3.1:8b"]["availability"] == "on"
    assert race[FINGPT_TAG]["availability"] == "on"
    assert race[FINGPT_TAG]["included"] is True
    assert race["gemma2:9b"]["availability"] == "off"
    assert race["gemma2:9b"]["optional"] is True
    assert race["gemma2:9b"]["included"] is False
    assert view["fingpt"]["model"] == FINGPT_TAG
    assert view["fingpt"]["availability"] == "on"
    assert view["fingpt"]["message"] is None
    assert "unavailable" not in json.dumps(view["fingpt"])
    reasons = {row["model"]: row["exclusion_reason"] for row in view["others"]}
    assert reasons[FINGPT_TAG] == "No stored scorecard yet."
    assert reasons["gemma2:9b"] == "Optional model, off."


def test_t20_verified_fingpt_can_rank_optional_gemma_cannot() -> None:
    rows = [
        _row("FinGPT", 6, 50),
        _row("mistral:7b", 5, 10),
        _row("gemma2:9b", 9, 1),
        _row("phi3:mini", 4, 20),
        _row("gemma2:2b", 1, 5, status="below_threshold"),
    ]
    view = build_scorecard_view(rows)
    assert [row["model"] for row in view["top"]] == [
        FINGPT_TAG,
        "mistral:7b",
        "phi3:mini",
    ]
    reasons = {row["model"]: row["exclusion_reason"] for row in view["others"]}
    assert reasons["gemma2:9b"] == "Optional model, off."
    assert view["top_count"] == 3


def test_t21_justification_uses_only_stored_numbers() -> None:
    rows = [
        _row("mistral:7b", 5, 40),
        _row("phi3:mini", 4, 10),
        _row("llama3.1:8b", 4, 30),
        _row("gemma2:2b", 3, 5),
        _row("FinGPT", 1, 70, status="below_threshold"),
    ]
    view = build_scorecard_view(rows)
    selected = view["top"]
    for sentence in (view["why"]["en"], view["why"]["fi"]):
        assert justification_uses_stored_numbers(sentence, selected)
        assert not justification_uses_stored_numbers(f"{sentence} gap 63", selected)
    assert "63" not in view["why"]["en"]
    assert "1.24" not in view["why"]["en"]
    assert "0.83" not in view["why"]["en"]
    # 70 is stored only on the model left out of the sentence.
    assert not justification_uses_stored_numbers(view["why"]["en"] + " extra 70", selected)
    assert "Showing 3 ranked models" in view["why"]["en"]
    assert FINGPT_TAG not in view["why"]["en"]


def test_t21_fingpt_tag_digits_are_the_model_name() -> None:
    rows = [_row("FinGPT", 2, 15)]
    view = build_scorecard_view(rows)
    sentence = view["why"]["en"]
    assert FINGPT_TAG in sentence
    assert justification_uses_stored_numbers(sentence, view["top"])
    assert justification_uses_stored_numbers(view["why"]["fi"], view["top"])
    assert not justification_uses_stored_numbers(sentence + " plus 63", view["top"])


def test_t21_empty_board_has_no_invented_score() -> None:
    view = build_scorecard_view(None)
    assert view["top_count"] == 0
    assert view["why"]["en"] == "No ranked models to show."
    assert justification_uses_stored_numbers(view["why"]["en"], [])
    assert justification_uses_stored_numbers(view["why"]["fi"], [])


def test_shell_flag_does_not_arm_product_judge(monkeypatch: pytest.MonkeyPatch) -> None:
    reset_judge_toggle()
    try:
        _assert_shell_does_not_arm(monkeypatch)
    finally:
        reset_judge_toggle()


def _assert_shell_does_not_arm(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PAYLOQ_CLOUD_BENCH", "1")
    monkeypatch.setenv("OPENROUTER_API_KEY", FAKE_OR)
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_ANT)
    calls = {"n": 0}

    def boom(*_args, **_kwargs):
        calls["n"] += 1
        raise AssertionError("product path must not build a judge")

    class Steady:
        name = "ollama"
        model = "steady-model"

        def extract_parameters(self, *_args, **_kwargs):
            return {}

        def interpret_figures(self, *_args, **_kwargs):
            return "The figures stay within the supplied pack."

        def answer_numeric_probe(self, probe_id, _question, summary):
            _ = (probe_id, summary)
            return '{"value": null}'

    def fake_adapter(name, **kwargs):
        _ = (name, kwargs)
        return Steady()

    monkeypatch.setattr("payloq_api.services.model_compare.build_cloud_adapter", boom)
    monkeypatch.setattr("payloq_api.services.model_compare.get_adapter", fake_adapter)
    assert product_judge_enabled() is False
    snap = snapshot()
    assert snap["enabled"] is False
    assert snap["armed_by_shell"] is False
    assert FAKE_OR not in json.dumps(snap)
    assert FAKE_ANT not in json.dumps(snap)

    inp = load_input(ROOT / "scenarios" / "good" / "input.json")
    pack = generate_pack(inp, seed=2)
    payload = run_model_comparison(
        pack=pack,
        text=inp.scenario_description.en,
        language="en",
        options=inp.options.model_dump(),
        models=["steady-model"],
        pack_model="steady-model",
    )
    assert calls["n"] == 0
    skipped = payload.get("judge_skipped") or ""
    assert "Live judging is off" in skipped
    assert "No live call" in skipped
    assert "ANTHROPIC_API_KEY" not in skipped
    blob = json.dumps(payload)
    assert FAKE_OR not in blob
    assert FAKE_ANT not in blob


def test_judge_toggle_starts_off_and_reset_clears_it(monkeypatch: pytest.MonkeyPatch) -> None:
    reset_judge_toggle()
    try:
        monkeypatch.setenv("PAYLOQ_CLOUD_BENCH", "1")
        monkeypatch.setenv("OPENROUTER_API_KEY", FAKE_OR)
        assert product_judge_enabled() is False
        turned = set_live_judging(True, username="payloq")
        assert turned["enabled"] is True
        assert turned["updated_by"] == "payloq"
        assert FAKE_OR not in json.dumps(turned)
    finally:
        reset_judge_toggle()
    assert product_judge_enabled() is False
    assert snapshot()["armed_by_shell"] is False
