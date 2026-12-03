"""Scorecard clarity: advisory ranking, judge catalog, months, staged board.

Figures here are synthetic. They are not copied from a benchmark run.
"""

from __future__ import annotations

import json

import pytest
from payloq_api.schemas import GenerateFromTextRequest
from payloq_api.services.judge_config import race_judge_settings, save_config
from payloq_api.services.race import _commit_partial, _store_outcome
from payloq_api.services.scorecards import board_path, scorecard_payload
from payloq_benchmark.judge import DEFAULT_JUDGE_INSTRUCTIONS, resolve_judge
from payloq_benchmark.ranking import best_by_scenario


def test_best_scenario_picks_composite_then_latency() -> None:
    winners = best_by_scenario(
        [
            {"scenario_id": "weak", "model": "phi3:mini", "composite": 0.4, "latency_ms": 10},
            {"scenario_id": "good", "model": "mistral:7b", "composite": 0.5, "latency_ms": 30},
            {"scenario_id": "good", "model": "llama3.1:8b", "composite": 0.5, "latency_ms": 12},
            {
                "scenario_id": "cash_critical",
                "model": "gemma2:2b",
                "composite": 0.2,
                "latency_ms": 8,
            },
        ]
    )
    by_scenario = {row["scenario_id"]: row["model"] for row in winners}
    assert by_scenario == {
        "cash_critical": "gemma2:2b",
        "good": "llama3.1:8b",
        "weak": "phi3:mini",
    }


def test_judge_catalog_rejects_a_race_model() -> None:
    assert resolve_judge(None)["wire_model"] == "anthropic/claude-sonnet-5.5"
    assert resolve_judge("Claude Opus 4.5")["wire_model"] == "anthropic/claude-opus-4.5"
    with pytest.raises(ValueError):
        resolve_judge("mistral:7b")


def test_custom_prompt_is_what_the_next_race_uses(tmp_path) -> None:
    save_config(
        tmp_path,
        wire_model="google/gemini-2.5-pro",
        prompt="Weigh invented causes.",
        prompt_set=True,
    )
    name, instructions, provider = race_judge_settings(
        tmp_path, ["invented a market crash", "wrong week for the negative projection"]
    )
    assert name == "gemini-2.5-pro"
    assert provider == "google/gemini-2.5-pro"
    assert instructions is not None
    assert instructions.startswith("Weigh invented causes.")
    assert "invented a market crash" in instructions
    assert "OPENROUTER" not in instructions
    save_config(tmp_path, reset_prompt=True)
    _name, reset_instructions, _provider = race_judge_settings(tmp_path, [])
    assert reset_instructions is None
    assert DEFAULT_JUDGE_INSTRUCTIONS.startswith("You are scoring")


def test_months_accept_1_and_60_and_reject_the_edges() -> None:
    low = GenerateFromTextRequest(text="Regional bakery", company_size="large", months=1, seed=7)
    high = GenerateFromTextRequest(text="Regional bakery", company_size="420", months=60)
    assert low.months == 1
    assert high.months == 60
    assert high.company_size.startswith("420")
    with pytest.raises(ValueError):
        GenerateFromTextRequest(text="Regional bakery", company_size="small", months=0)
    with pytest.raises(ValueError):
        GenerateFromTextRequest(text="Regional bakery", company_size="small", months=61)


def test_finished_race_replaces_the_board_only_after_commit(tmp_path) -> None:
    path = board_path(tmp_path)
    path.parent.mkdir(parents=True)
    path.write_text(
        json.dumps(
            {
                "rows": [
                    {
                        "model": "mistral:7b",
                        "status": "ranked",
                        "composite": 3,
                        "latency_ms": 10,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    _store_outcome(
        tmp_path,
        {
            "model": "phi3:mini",
            "composite": 8,
            "latency_ms": 4,
            "parameter_score": 8,
            "by_scenario": [
                {
                    "scenario_id": "good",
                    "model": "phi3:mini",
                    "composite": 0.8,
                    "latency_ms": 4,
                }
            ],
        },
    )
    before = scorecard_payload(tmp_path)
    assert [row["model"] for row in before["top"]] == ["mistral:7b"]
    assert before["by_scenario"] == []
    _commit_partial(tmp_path)
    after = scorecard_payload(tmp_path)
    assert after["top"] == []
    assert after["recommendation_ready"] is False
    provisional = {row["model"]: row for row in after["provisional"]}
    assert provisional["phi3:mini"]["composite"] == 8
    assert after["by_scenario"][0]["scenario_id"] == "good"
    assert after["by_scenario"][0]["model"] == "phi3:mini"
    assert after["ranking_advisory"] is True
