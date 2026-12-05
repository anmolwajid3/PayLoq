"""Three compared models (small, mid-size, finance-tuned) and a judge that compares them."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from payloq_api.services.model_compare import JUDGE_NAME, run_model_comparison
from payloq_benchmark.judge import JUDGE_AXIS_CAP, parse_side_by_side, run_side_by_side_judge
from payloq_benchmark.lineup import choose_lineup, parameters_billion, slot_of
from payloq_generator.engine import generate_pack, load_input

ROOT = Path(__file__).resolve().parents[1]

INSTALLED = [
    {"name": "qwen2.5:3b", "parameter_size": "3.1B"},
    {"name": "phi3:mini", "parameter_size": "3.8B"},
    {"name": "qwen2.5:7b", "parameter_size": "7.6B"},
    {"name": "mistral:7b", "parameter_size": "7.2B"},
    {"name": "llama3.3:70b", "parameter_size": "70.6B"},
    {"name": "nomic-embed-text:latest", "parameter_size": "137M"},
    {"name": "FableForge-AI/nexus-finance:q4_k_m", "parameter_size": "8.0B"},
]


@pytest.mark.parametrize(
    ("name", "size", "slot"),
    [
        ("qwen2.5:3b", None, "small"),
        ("phi3:mini", None, "small"),
        ("qwen2.5:7b", "7.6B", "mid"),
        ("llama3.1:8b", None, "mid"),
        ("gemma2:9b", None, "mid"),
        ("llama3.3:70b", None, None),
        ("qwen2.5:0.5b", None, None),
        ("nomic-embed-text:latest", "137M", None),
        ("hf.co/gaianet/FinGPT-MT-Llama-3-8B-LoRA-GGUF:Q4_K_M", None, "finance"),
        ("FableForge-AI/nexus-finance:q4_k_m", "8.0B", "finance"),
        ("some-new-model:latest", "3B", "small"),
    ],
)
def test_models_are_placed_by_size_and_purpose(name, size, slot) -> None:
    assert slot_of(name, size) == slot


def test_reported_size_wins_over_the_tag() -> None:
    assert parameters_billion("custom:latest", "13.0B") == 13.0
    assert parameters_billion("qwen2.5:7b") == 7.0


def test_without_scores_the_preferred_defaults_are_used() -> None:
    lineup = choose_lineup(INSTALLED)
    assert [(item["slot"], item["model"]) for item in lineup] == [
        ("small", "qwen2.5:3b"),
        ("mid", "qwen2.5:7b"),
        ("finance", "FableForge-AI/nexus-finance:q4_k_m"),
    ]
    assert all(item["score"] is None for item in lineup)


def test_the_best_scorecard_result_wins_each_slot() -> None:
    board = [
        {"model": "phi3:mini", "composite": 0.71},
        {"model": "qwen2.5:3b", "composite": 0.64},
        {"model": "mistral:7b", "composite": 0.80},
        {"model": "qwen2.5:7b", "composite": 0.79},
        {"model": "llama3.3:70b", "composite": 0.99},
        {"model": "qwen2.5:7b:timeout", "composite": 1.0, "excluded_from_ranking": True},
    ]
    lineup = {item["slot"]: item for item in choose_lineup(INSTALLED, board)}
    assert lineup["small"]["model"] == "phi3:mini"
    assert lineup["mid"]["model"] == "mistral:7b"
    assert lineup["mid"]["score"] == pytest.approx(0.80)
    assert lineup["mid"]["reason_en"] == "best scorecard result"


def test_a_scored_model_that_is_not_installed_is_not_chosen() -> None:
    board = [{"model": "llama3.1:8b", "composite": 0.95}]
    lineup = {item["slot"]: item["model"] for item in choose_lineup(INSTALLED, board)}
    assert lineup["mid"] == "qwen2.5:7b"


def test_missing_slots_are_left_out_and_the_judge_is_never_chosen() -> None:
    lineup = choose_lineup(["qwen2.5:7b", "claude-sonnet-5-5"], exclude=["claude-sonnet-5-5"])
    assert [item["model"] for item in lineup] == ["qwen2.5:7b"]


class _Judge:
    def __init__(self, reply: str) -> None:
        self.reply = reply
        self.prompts: list[str] = []

    def chat(self, prompt: str, *, json_mode: bool = False) -> str:
        _ = json_mode
        self.prompts.append(prompt)
        return self.reply


SUMMARY = {"cash_end": 1000.0, "revenue_last": 5000.0}


def test_the_judge_sees_letters_not_model_names_and_ranks_them() -> None:
    reply = json.dumps(
        {
            "answers": {
                "A": {
                    "factual": 0.6,
                    "understandable": 0.9,
                    "no_invented_causes": 1,
                    "notes": "ok",
                },
                "B": {
                    "factual": 0.9,
                    "understandable": 0.9,
                    "no_invented_causes": 1,
                    "notes": "best",
                },
                "C": {
                    "factual": 0.2,
                    "understandable": 0.5,
                    "no_invented_causes": 0.3,
                    "notes": "weak",
                },
            },
            "ranking": ["B", "A", "C"],
            "reason": "B names the cash driver.",
        }
    )
    judge = _Judge(reply)
    result = run_side_by_side_judge(
        judge,
        question="Why does cash change?",
        answers={
            "small:3b": "Cash ends at 1000.",
            "mid:7b": "Cash ends at 1000 because of purchases.",
            "fin:8b": "A recession.",
        },
        findings={"small:3b": ["Figures read correctly: 100%"]},
        pack_summary=SUMMARY,
    )
    assert result["status"] == "ok"
    assert result["ranking"] == ["mid:7b", "small:3b", "fin:8b"]
    prompt = judge.prompts[0]
    assert "small:3b" not in prompt and "fin:8b" not in prompt
    assert "Answer A" in prompt and "Answer C" in prompt
    assert "Figures read correctly: 100%" in prompt
    assert len(judge.prompts) == 1


def test_code_caps_an_answer_that_cites_figures_not_in_the_pack() -> None:
    reply = json.dumps(
        {
            "answers": {
                "A": {"factual": 1, "understandable": 1, "no_invented_causes": 1},
                "B": {"factual": 0.7, "understandable": 0.7, "no_invented_causes": 0.7},
            },
            "ranking": ["A", "B"],
        }
    )
    result = run_side_by_side_judge(
        _Judge(reply),
        question="q",
        answers={"m1": "Cash fell by 987654 euros.", "m2": "Cash ends at 1000."},
        findings={},
        pack_summary=SUMMARY,
    )
    assert result["scores"]["m1"]["capped"] is True
    assert result["scores"]["m1"]["axes"]["factual"] == pytest.approx(JUDGE_AXIS_CAP)
    assert result["ranking"] == ["m2", "m1"]


def test_an_unreadable_reply_is_a_failed_judgement() -> None:
    assert parse_side_by_side("not json", ["A", "B"]) is None
    result = run_side_by_side_judge(
        _Judge("sorry"), question="q", answers={"m": "x"}, findings={}, pack_summary=SUMMARY
    )
    assert result["status"] == "failed"


def test_generate_comparison_uses_one_side_by_side_judgement(monkeypatch) -> None:
    inp = load_input(ROOT / "scenarios" / "good" / "input.json")
    pack = generate_pack(inp, seed=2)

    class Model:
        name = "ollama"

        def __init__(self, tag: str) -> None:
            self.model = tag

        def extract_parameters(self, *_args, **_kwargs):
            return {}

        def interpret_figures(self, *_args, **_kwargs):
            return f"Cash changes with the open invoices ({self.model})."

        def answer_numeric_probe(self, *_args, **_kwargs):
            return '{"value": null}'

    monkeypatch.setattr(
        "payloq_api.services.model_compare.get_adapter", lambda _n, **kw: Model(kw["model"])
    )
    reply = json.dumps(
        {
            "answers": {
                "A": {"factual": 0.5, "understandable": 0.5, "no_invented_causes": 1},
                "B": {"factual": 0.9, "understandable": 0.8, "no_invented_causes": 1},
                "C": {"factual": 0.7, "understandable": 0.7, "no_invented_causes": 1},
            },
            "ranking": ["B", "C", "A"],
            "reason": "B is clearest.",
        }
    )
    judge = _Judge(reply)
    lineup = choose_lineup(INSTALLED)
    payload = run_model_comparison(
        pack=pack,
        text=inp.scenario_description.en,
        language="en",
        options=inp.options.model_dump(),
        models=[item["model"] for item in lineup],
        judge_adapter=judge,
        lineup=lineup,
    )
    assert len(judge.prompts) == 1
    assert payload["side_by_side"]["status"] == "ok"
    assert payload["side_by_side"]["ranking"] == [
        "qwen2.5:7b",
        "FableForge-AI/nexus-finance:q4_k_m",
        "qwen2.5:3b",
    ]
    rows = {row["model"]: row for row in payload["models"]}
    assert rows["qwen2.5:7b"]["side_by_side_rank"] == 1
    assert rows["qwen2.5:3b"]["slot"] == "small"
    assert rows["qwen2.5:7b"]["judge_score"] > rows["qwen2.5:3b"]["judge_score"]
    # The judge's rating is the explanation score; it moves the overall score too.
    for row in rows.values():
        assert row["interpretation_source"] == "judge"
        assert row["interpretation_score"] <= row["judge_score"] + 1e-9
    assert rows["qwen2.5:7b"]["composite_score"] > rows["qwen2.5:3b"]["composite_score"]
    assert all("_interpretation_raw" not in row for row in payload["models"])
    assert payload["judge_name"] == JUDGE_NAME
    assert [item["slot"] for item in payload["lineup"]] == ["small", "mid", "finance"]


def test_judge_off_means_no_judge_call(monkeypatch) -> None:
    inp = load_input(ROOT / "scenarios" / "good" / "input.json")
    pack = generate_pack(inp, seed=2)

    class Model:
        name = "ollama"
        model = "qwen2.5:3b"

        def extract_parameters(self, *_args, **_kwargs):
            return {}

        def interpret_figures(self, *_args, **_kwargs):
            return "Cash changes with the open invoices."

        def answer_numeric_probe(self, *_args, **_kwargs):
            return '{"value": null}'

    monkeypatch.setattr("payloq_api.services.model_compare.get_adapter", lambda _n, **_kw: Model())
    monkeypatch.setattr("payloq_api.services.model_compare.product_judge_enabled", lambda: False)
    payload = run_model_comparison(
        pack=pack,
        text="x",
        language="en",
        options=inp.options.model_dump(),
        models=["qwen2.5:3b"],
    )
    assert payload["side_by_side"]["status"] == "skipped"
    assert payload["models"][0]["judge_score"] is None


def test_the_reason_names_models_instead_of_letters() -> None:
    reply = json.dumps(
        {
            "answers": {
                "A": {
                    "factual": 0.9,
                    "understandable": 0.9,
                    "no_invented_causes": 1,
                    "notes": "Better than B.",
                },
                "B": {"factual": 0.3, "understandable": 0.6, "no_invented_causes": 0},
            },
            "ranking": ["A", "B"],
            "reason": "Answer A names the cash driver; B invents a recession.",
        }
    )
    result = run_side_by_side_judge(
        _Judge(reply),
        question="q",
        answers={"good:7b": "Cash ends at 1000.", "weak:3b": "A recession."},
        findings={},
        pack_summary=SUMMARY,
    )
    assert result["reason"] == "good:7b names the cash driver; weak:3b invents a recession."
    assert result["scores"]["good:7b"]["notes"] == "Better than weak:3b."
