"""Unit coverage for ERROR_LOG E-08 … E-12. Figures are synthetic, not a past run."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from payloq_api.services.chat import resolve_run_chat_llm
from payloq_generator.engine import generate_pack, load_input
from payloq_llm.answer_checker import (
    WITHHELD_ANSWER,
    AnswerRejected,
    answer_for_display,
    check_answer,
    field_name_problems,
    require_displayable_answer,
    ungrounded_number_problems,
)
from payloq_llm.answer_model import (
    ModelUnavailable,
    require_named_model,
    resolve_configured_model,
)
from payloq_llm.chat_demo import run_chat_demo

ROOT = Path(__file__).resolve().parents[1]

FIGURES = {
    "cash_end": 10.2,
    "currency": "EUR",
    "week_table": [
        {"date": "2020-01-01", "balance": 10.0, "week": 1},
        {"date": "2020-01-08", "balance": 20.0, "week": 2},
    ],
    "history_week_table": [
        {"date": "2020-01-01", "balance": 10.0, "week": 1},
        {"date": "2020-01-08", "balance": 20.0, "week": 2},
    ],
}


def test_named_model_rejects_missing_and_none() -> None:
    assert require_named_model("ollama", "listed-model") == ("ollama", "listed-model")
    with pytest.raises(ModelUnavailable):
        require_named_model("none", "listed-model")
    with pytest.raises(ModelUnavailable):
        require_named_model("ollama", None)
    with pytest.raises(ModelUnavailable):
        require_named_model("ollama", "none")
    with pytest.raises(ModelUnavailable):
        require_named_model("", "listed-model")


def test_ollama_up_stores_a_listed_tag(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "payloq_llm.adapters.list_ollama_models",
        lambda host=None: {"available": True, "models": [{"name": "listed-model"}]},
    )
    settings = SimpleNamespace(ollama_model="other-tag", ollama_host="http://unused")
    assert resolve_configured_model(settings) == ("ollama", "listed-model")


def test_host_down_keeps_the_configured_name(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "payloq_llm.adapters.list_ollama_models",
        lambda host=None: {"available": False, "models": []},
    )
    settings = SimpleNamespace(ollama_model="configured-tag", ollama_host="http://unused")
    assert resolve_configured_model(settings) == ("ollama", "configured-tag")
    settings.ollama_model = "none"
    with pytest.raises(ModelUnavailable):
        resolve_configured_model(settings)


def test_preset_and_freeform_resolve_the_same_names() -> None:
    run = SimpleNamespace(llm_adapter="ollama", llm_model="listed-model", artifact_dir=None)
    settings = SimpleNamespace(ollama_model="other-tag", ollama_host="http://unused")
    # No recommendation and no override is an error, for either question kind.
    with pytest.raises(ModelUnavailable):
        resolve_run_chat_llm(run, settings)
    stub = resolve_run_chat_llm(run, settings, llm_override="stub")
    assert (stub.adapter, stub.model) == ("stub", "stub")
    assert stub.override is True


def test_date_balance_pair_must_match_one_table() -> None:
    ok = "On 2020-01-08 the balance was 20.00 EUR."
    swapped = "On 2020-01-08 the balance was 10.00 EUR."
    assert check_answer(ok, FIGURES) == []
    problems = check_answer(swapped, FIGURES)
    assert problems
    assert any("2020-01-08" in item for item in problems)


def test_ungrounded_number_is_rejected_within_rounding() -> None:
    assert ungrounded_number_problems("Cash at period end is 10 EUR.", FIGURES) == []
    assert ungrounded_number_problems("Cash at period end is 10.4 EUR.", FIGURES) == []
    assert ungrounded_number_problems("Cash at period end is 12 EUR.", FIGURES)


def test_field_names_are_rejected() -> None:
    assert field_name_problems("Cash at period end is 10.20 EUR.", FIGURES) == []
    assert field_name_problems("The cash_end is 10.20 EUR.", FIGURES)


def test_checker_runs_before_display() -> None:
    shown, problems = answer_for_display(
        "On 2020-01-01 the balance was 20.00 EUR.",
        FIGURES,
    )
    assert problems
    assert shown == WITHHELD_ANSWER
    assert check_answer(WITHHELD_ANSWER, FIGURES) == []
    kept, clean = answer_for_display("On 2020-01-01 the balance was 10.00 EUR.", FIGURES)
    assert clean == []
    assert kept.startswith("On 2020-01-01")

    pack = generate_pack(load_input(ROOT / "scenarios" / "good" / "input.json"), seed=1)

    class Bad:
        name = "ollama"
        model = "listed-model"

        def interpret_figures(self, question: str, figures: dict) -> str:
            _ = (question, figures)
            return "The cash_end is not plain language."

    with pytest.raises(AnswerRejected):
        run_chat_demo(
            pack,
            question="What is the ending cash?",
            language="en",
            adapter=Bad(),
            llm="ollama",
        )
    answer = require_displayable_answer("On 2020-01-08 the balance was 20.00 EUR.", FIGURES)
    assert "20.00" in answer
