"""Hard asserts for E-08 … E-12. Each row uses that scenario's own figures."""

from __future__ import annotations

from payloq_llm.answer_checker import (
    AnswerRejected,
    check_answer,
    date_balance_problems,
    field_name_problems,
    figures_for_answer,
    ungrounded_number_problems,
    within_rounding,
)
from payloq_llm.answer_model import ModelUnavailable, require_named_model
from payloq_llm.chat_demo import build_chat_figures, run_chat_demo

from cross_scenario.checks_b import _require_pack
from cross_scenario.suite import Case


def _figures(case: Case):
    pack = _require_pack(case)
    return pack, figures_for_answer(build_chat_figures(pack), "Why did cash drop?")


def _absent_number(figures: dict) -> float:
    candidate = 1_000_000.0
    for _ in range(10_000):
        if ungrounded_number_problems(f"{candidate:.2f}", figures):
            return candidate
        candidate += 1_000_000.0
    raise AssertionError("no number was outside the figures and their derived values")


def check_e08(case: Case, check_id: str) -> None:
    _ = check_id
    pack = _require_pack(case)

    class Recording:
        name = "ollama"
        model = "listed-model"
        questions: list[str]

        def __init__(self) -> None:
            self.questions = []

        def interpret_figures(self, question: str, figures: dict) -> str:
            self.questions.append(question)
            table = figures.get("week_table") or []
            row = table[-1]
            return f"On {row['date']} the balance was {float(row['balance']):.2f} EUR."

    recorder = Recording()
    preset = run_chat_demo(
        pack, preset="cash_drop", language="en", adapter=recorder, llm="ollama"
    )
    free = run_chat_demo(
        pack,
        question="What is the ending cash?",
        language="en",
        adapter=recorder,
        llm="ollama",
    )
    assert preset.llm_adapter == free.llm_adapter == "ollama"
    assert preset.llm_model == free.llm_model == "listed-model"
    assert preset.llm_adapter.lower() != "none"
    assert preset.llm_model.lower() != "none"
    assert len(recorder.questions) == 2
    assert recorder.questions[0] != recorder.questions[1]
    for adapter_name, model_name in (("none", "listed-model"), ("ollama", None), ("ollama", "none")):
        try:
            require_named_model(adapter_name, model_name)
        except ModelUnavailable:
            continue
        raise AssertionError(f"{adapter_name}/{model_name} was accepted")


def check_e09(case: Case, check_id: str) -> None:
    _ = check_id
    pack, figures = _figures(case)
    table = figures["week_table"]
    assert len(table) >= 2
    first = table[0]
    ok = f"On {first['date']} the balance was {float(first['balance']):.2f} EUR."
    other = next(
        (
            row
            for row in table[1:]
            if not within_rounding(float(row["balance"]), float(first["balance"]))
        ),
        None,
    )
    if other is None:
        bad = f"On 1999-01-01 the balance was {float(first['balance']):.2f} EUR."
    else:
        bad = f"On {first['date']} the balance was {float(other['balance']):.2f} EUR."
    assert not date_balance_problems(ok, figures)
    assert date_balance_problems(bad, figures)
    answered = run_chat_demo(pack, preset="cash_drop", language="en", llm="stub")
    assert not date_balance_problems(answered.answer, answered.figures)


def check_e10(case: Case, check_id: str) -> None:
    _ = check_id
    _pack, figures = _figures(case)
    cash = figures.get("cash_end")
    assert isinstance(cash, (int, float))
    grounded = f"Cash at period end is {float(cash):.2f} EUR."
    assert not ungrounded_number_problems(grounded, figures)
    invented = _absent_number(figures)
    assert ungrounded_number_problems(
        f"Cash at period end is {invented:.2f} EUR.",
        figures,
    )


def check_e11(case: Case, check_id: str) -> None:
    _ = check_id
    _pack, figures = _figures(case)
    cash = figures.get("cash_end")
    assert isinstance(cash, (int, float))
    plain = f"Cash at period end is {float(cash):.2f} EUR."
    assert not field_name_problems(plain, figures)
    assert field_name_problems(f"The cash_end is {float(cash):.2f} EUR.", figures)


def check_e12(case: Case, check_id: str) -> None:
    _ = check_id
    pack, figures = _figures(case)

    class Bad:
        name = "ollama"
        model = "listed-model"

        def interpret_figures(self, question: str, pack_summary: dict) -> str:
            _ = (question, pack_summary)
            return "The cash_end was not taken from the week table."

    try:
        run_chat_demo(
            pack,
            question="What is the ending cash?",
            language="en",
            adapter=Bad(),
            llm="ollama",
        )
    except AnswerRejected:
        pass
    else:
        raise AssertionError("a failing answer was returned for display")
    shown = run_chat_demo(
        pack, question="What is the ending cash?", language="en", llm="stub"
    )
    assert check_answer(shown.answer, shown.figures) == []
    assert check_answer("The cash_end is missing.", figures)


CHECKS_E08_E12 = {
    "E-08": check_e08,
    "E-09": check_e09,
    "E-10": check_e10,
    "E-11": check_e11,
    "E-12": check_e12,
}

from cross_scenario import suite as _suite

_suite.CHECKS.update(CHECKS_E08_E12)
