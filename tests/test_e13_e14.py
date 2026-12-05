"""ERROR_LOG E-13 and E-14. Figures here are synthetic, not a past run."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from payloq_api.services.chat import chat_on_run, resolve_run_chat_llm
from payloq_api.services.model_compare import (
    JUDGE_NAME,
    run_model_comparison,
    score_model_on_pack,
)
from payloq_benchmark.graders import (
    classify_answer_failure,
    coerce_score,
    grade_numeric_reading,
    grade_parameters_binary,
    parse_unified_number,
)
from payloq_benchmark.judge import (
    DEFAULT_JUDGE_INSTRUCTIONS,
    JUDGE_AXIS_CAP,
    cap_axes_for_ungrounded_figure,
    parse_judge_response,
)
from payloq_benchmark.scorecard import local_recommendation_candidates
from payloq_benchmark.store import MetricsStore
from payloq_generator.engine import generate_pack, load_input
from payloq_llm.answer_model import ModelUnavailable
from payloq_llm.chat_demo import ChatDemoResult

ROOT = Path(__file__).resolve().parents[1]
STATED = "Monthly revenue 21000 euro. Growth 1% per month. DSO 11 days."


def _key() -> dict:
    return {
        "monthly_revenue_start_eur": 21000,
        "monthly_revenue_growth": 0.01,
        "days_sales_outstanding": 11,
        "days_payables_outstanding": 40,
        "special_investment_eur": 999,
    }


def test_score_field_only_when_the_description_states_it() -> None:
    predicted = dict(_key())
    predicted["days_payables_outstanding"] = 1
    predicted["special_investment_eur"] = 2
    graded = grade_parameters_binary(predicted, _key(), description=STATED)
    assert set(graded.per_field) == {
        "monthly_revenue_start_eur",
        "monthly_revenue_growth",
        "days_sales_outstanding",
    }
    assert graded.score == pytest.approx(1.0)

    empty = grade_parameters_binary({}, _key(), description=STATED)
    assert empty.score == pytest.approx(0.0)
    assert all(value == 0.0 for value in empty.per_field.values())


def test_decimal_formats_are_one_value() -> None:
    assert parse_unified_number("1,5") == parse_unified_number("1.5") == 1.5
    assert parse_unified_number("1.234,56") == parse_unified_number("1,234.56") == 1234.56
    assert parse_unified_number("210.000") == 210000
    assert grade_numeric_reading("arvo 1,50", 1.5).score == pytest.approx(1.0)
    assert grade_numeric_reading("value 1.50", 1.5).score == pytest.approx(1.0)
    parsed = parse_judge_response(
        '{"factual":"0,80","understandable":"0.80","no_invented_causes":0.8,"overall":"0,80"}'
    )
    assert parsed.score == pytest.approx(0.8)
    assert coerce_score("") == 0.0
    assert coerce_score("failed") == 0.0
    assert coerce_score(None) == 0.0


def test_failed_judges_are_out_of_the_average_and_counted(tmp_path: Path) -> None:
    root = ROOT
    inp = load_input(root / "scenarios" / "good" / "input.json")
    pack = generate_pack(inp, seed=1)
    summary = {
        "cash_end": 10.0,
        "revenue_last": 20.0,
        "mom_revenue_change": 1.0,
        "first_negative_projection_week": None,
    }

    class Answerer:
        def extract_parameters(self, *_args, **_kwargs):
            return {}

        def interpret_figures(self, *_args, **_kwargs):
            return "Cash at period end is 10."

        def answer_numeric_probe(self, probe_id, _question, _summary):
            values = {
                "cash_end": '{"value": 10}',
                "revenue_last": '{"value": 20}',
                "mom_revenue_change": '{"value": 1}',
                "first_negative_projection_week": '{"value": null}',
            }
            return values[probe_id]

    class OkJudge:
        def chat(self, _prompt, json_mode=False):
            _ = json_mode
            return (
                '{"factual":0.8,"understandable":0.8,'
                '"no_invented_causes":0.8,"overall":"0,80","notes":"ok"}'
            )

    class FailedJudge:
        def chat(self, _prompt, json_mode=False):
            _ = json_mode
            raise TimeoutError("judge timed out")

    row = score_model_on_pack(
        adapter=Answerer(),
        model="candidate",
        description_fi=inp.scenario_description.fi,
        description_en=STATED,
        options=inp.options.model_dump(),
        parameter_key=pack.input.parameters_from_language_model.model_dump(),
        pack_summary=summary,
        language="en",
        judge_panel=[(JUDGE_NAME, OkJudge()), ("other-judge", FailedJudge())],
    )
    assert row["judge_score"] == pytest.approx(0.8)
    assert row["failed_judge_count"] == 1
    failed = [cell for cell in row["judge_panel"] if cell["status"] != "ok"]
    assert failed[0]["score"] == 0.0
    assert failed[0]["included_in_average"] is False
    assert failed[0]["timeout"] is True

    store = MetricsStore(tmp_path / "metrics.sqlite")
    store.insert_run(
        batch_id="batch",
        model="candidate",
        scenario_id="one",
        judge_score=0.8,
        judge_failed=0,
    )
    store.insert_run(
        batch_id="batch",
        model="candidate",
        scenario_id="two",
        judge_score=None,
        judge_failed=1,
    )
    summary_row = store.summary_by_model("batch")[0]
    assert summary_row["avg_judge"] == pytest.approx(0.8)
    assert summary_row["failed_judge_count"] == 1


def test_stated_fields_are_the_only_parameter_denominator() -> None:
    """Two stated fields score. The other nine, including cost shares, stay out."""
    key = {
        "monthly_revenue_start_eur": 21000,
        "monthly_revenue_growth": 0.02,
        "days_sales_outstanding": 20,
        "days_payables_outstanding": 40,
        "target_cash_at_end_eur": 5000,
        "special_investment_eur": 999,
        "cost_shares_of_revenue": {
            "materials": 0.1,
            "services": 0.2,
            "personnel": 0.3,
            "other": 0.4,
        },
        "partly_fixed_costs": True,
    }
    description = (
        "Monthly revenue 21000 euro. DSO 20 days. "
        "Materials, services, personnel, and other cost shares are partly fixed."
    )
    predicted = {
        "monthly_revenue_start_eur": 21000,
        "monthly_revenue_growth": 0.9,
        "days_sales_outstanding": 20,
        "days_payables_outstanding": 1,
        "target_cash_at_end_eur": 1,
        "special_investment_eur": 1,
        "cost_shares_of_revenue": {
            "materials": 0.9,
            "services": 0.9,
            "personnel": 0.9,
            "other": 0.9,
        },
        "partly_fixed_costs": False,
    }
    graded = grade_parameters_binary(predicted, key, description=description)
    assert set(graded.per_field) == {
        "monthly_revenue_start_eur",
        "days_sales_outstanding",
    }
    assert graded.score == pytest.approx(1.0)
    predicted["days_sales_outstanding"] = 99
    flipped = grade_parameters_binary(predicted, key, description=description)
    assert set(flipped.per_field) == set(graded.per_field)
    assert flipped.score == pytest.approx(0.5)
    assert "cost_shares.materials" not in flipped.per_field
    assert "partly_fixed_costs" not in flipped.per_field


def test_ungrounded_figure_caps_two_judge_axes_and_is_counted() -> None:
    assert JUDGE_AXIS_CAP == 0.4
    assert "at most 0.4" in DEFAULT_JUDGE_INSTRUCTIONS
    pack = {"cash_end": 500}
    invented = "The cash balance is 2500."
    capped, hit = cap_axes_for_ungrounded_figure(
        invented,
        pack,
        {"factual": 1.0, "no_invented_causes": 1.0, "understandable": 1.0, "overall": 1.0},
    )
    assert hit is True
    assert capped["factual"] == 0.4
    assert capped["no_invented_causes"] == 0.4
    assert capped["overall"] == 1.0
    grounded, miss = cap_axes_for_ungrounded_figure(
        "The cash balance is 500.",
        pack,
        {"factual": 1.0, "no_invented_causes": 1.0},
    )
    assert miss is False
    assert grounded["factual"] == 1.0
    assert grounded["no_invented_causes"] == 1.0

    class Answerer:
        def __init__(self, text: str) -> None:
            self.text = text

        def extract_parameters(self, *_args, **_kwargs):
            return {}

        def interpret_figures(self, *_args, **_kwargs):
            return self.text

        def answer_numeric_probe(self, probe_id, _question, _summary):
            values = {
                "cash_end": '{"value": 500}',
                "revenue_last": '{"value": 500}',
                "mom_revenue_change": '{"value": 1}',
                "first_negative_projection_week": '{"value": null}',
            }
            return values[probe_id]

    class PerfectJudge:
        def chat(self, _prompt, json_mode=False):
            _ = json_mode
            return (
                '{"factual":1,"understandable":1,'
                '"no_invented_causes":1,"overall":1,"notes":"ok"}'
            )

    summary = {
        "cash_end": 500.0,
        "revenue_last": 500.0,
        "mom_revenue_change": 1.0,
        "first_negative_projection_week": None,
    }
    invented_row = score_model_on_pack(
        adapter=Answerer(invented),
        model="candidate",
        description_fi="Monthly revenue 18000 euro.",
        description_en="Monthly revenue 18000 euro. DSO 20 days.",
        options={},
        parameter_key={"monthly_revenue_start_eur": 18000, "days_sales_outstanding": 20},
        pack_summary=summary,
        language="en",
        judge_panel=[(JUDGE_NAME, PerfectJudge())],
    )
    assert invented_row["judge_axes"]["factual"] == pytest.approx(0.4)
    assert invented_row["judge_axes"]["no_invented_causes"] == pytest.approx(0.4)
    assert invented_row["judge_score"] == pytest.approx(0.45)
    assert invented_row["judge_cap_count"] == 1
    assert invented_row["failed_judge_count"] == 0

    grounded_row = score_model_on_pack(
        adapter=Answerer("The cash balance is 500."),
        model="candidate",
        description_fi="Monthly revenue 18000 euro.",
        description_en="Monthly revenue 18000 euro. DSO 20 days.",
        options={},
        parameter_key={"monthly_revenue_start_eur": 18000, "days_sales_outstanding": 20},
        pack_summary=summary,
        language="en",
        judge_panel=[(JUDGE_NAME, PerfectJudge())],
    )
    assert grounded_row["judge_axes"]["factual"] == pytest.approx(1.0)
    assert grounded_row["judge_cap_count"] == 0
    assert grounded_row["judge_score"] == pytest.approx(1.0)


def test_one_finnish_word_in_english_is_not_zeroed() -> None:
    one = classify_answer_failure(
        "The cash balance is 500. kassa stays in the sentence.",
        expected_language="en",
    )
    assert one is None
    # A few Finnish terms in an English answer are fine; "EUR" and company
    # names ("Pakkaus ja Tarvike Oy") never count as Finnish.
    assert (
        classify_answer_failure(
            "The cash balance mentions kassa and liikevaihto, 500 EUR to Kaarna Koneistus Oy.",
            expected_language="en",
        )
        is None
    )
    two = classify_answer_failure(
        "Kassa muuttuu, koska liikevaihto ja laskut kasvavat.",
        expected_language="en",
    )
    assert two is not None
    assert two.reason == "wrong_language"
    assert two.marker is not None
    assert "kassa" in two.marker
    assert "liikevaihto" in two.marker
    english_on_finnish = classify_answer_failure(
        "The cash balance and the revenue projection",
        expected_language="fi",
    )
    assert english_on_finnish is not None
    assert english_on_finnish.marker == "the"

    class Answerer:
        def __init__(self, text: str) -> None:
            self.text = text

        def extract_parameters(self, *_args, **_kwargs):
            return {"monthly_revenue_start_eur": 21000}

        def interpret_figures(self, *_args, **_kwargs):
            return self.text

        def answer_numeric_probe(self, probe_id, _question, _summary):
            values = {
                "cash_end": '{"value": 500}',
                "revenue_last": '{"value": 500}',
                "mom_revenue_change": '{"value": 1}',
                "first_negative_projection_week": '{"value": null}',
            }
            return values[probe_id]

    summary = {
        "cash_end": 500.0,
        "revenue_last": 500.0,
        "mom_revenue_change": 1.0,
        "first_negative_projection_week": None,
    }
    kept = score_model_on_pack(
        adapter=Answerer("The cash balance is 500. kassa stays."),
        model="candidate",
        description_fi="Monthly revenue 21000 euro.",
        description_en="Monthly revenue 21000 euro.",
        options={},
        parameter_key={"monthly_revenue_start_eur": 21000},
        pack_summary=summary,
        language="en",
    )
    assert kept["flagged_answer_count"] == 0
    assert kept["language_marker"] is None
    assert kept["interpretation_score"] > 0
    assert kept["parameter_score"] > 0

    flagged = score_model_on_pack(
        adapter=Answerer("Kassa muuttuu, koska liikevaihto ja laskut kasvavat."),
        model="candidate",
        description_fi="Monthly revenue 21000 euro.",
        description_en="Monthly revenue 21000 euro.",
        options={},
        parameter_key={"monthly_revenue_start_eur": 21000},
        pack_summary=summary,
        language="en",
    )
    # The written answer is in the wrong language, so the explanation scores 0.
    # Reading and month-change questions are graded on their own answers.
    assert flagged["interpretation_score"] == 0.0
    # English question: the Finnish score does not apply at all.
    assert flagged["fi_quality_score"] is None
    assert flagged["flagged_answer_count"] == 1
    assert flagged["failure_count"] == 1
    assert flagged["language_marker"] is not None
    assert "kassa" in flagged["language_marker"]
    assert flagged["judge_score"] is None

    blank = score_model_on_pack(
        adapter=Answerer("   "),
        model="candidate",
        description_fi="Monthly revenue 21000 euro.",
        description_en="Monthly revenue 21000 euro.",
        options={},
        parameter_key={"monthly_revenue_start_eur": 21000},
        pack_summary=summary,
        language="en",
    )
    assert blank["answer_flag"] == "empty"
    # Parameters were read correctly in their own step; an empty explanation
    # does not wipe that out.
    assert blank["parameter_score"] == 1.0
    assert blank["interpretation_score"] == 0.0
    assert blank["flagged_answer_count"] == 1


def test_timeout_is_marked_and_left_out_of_ranking(monkeypatch: pytest.MonkeyPatch) -> None:
    inp = load_input(ROOT / "scenarios" / "good" / "input.json")
    pack = generate_pack(inp, seed=2)

    class Slow:
        name = "ollama"
        model = "slow-model"

        def extract_parameters(self, *_args, **_kwargs):
            raise TimeoutError("Ollama timed out after 1s")

        def interpret_figures(self, *_args, **_kwargs):
            raise TimeoutError("timed out")

        def answer_numeric_probe(self, *_args, **_kwargs):
            raise TimeoutError("timed out")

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
        _ = name
        if kwargs.get("model") == "slow-model":
            return Slow()
        return Steady()

    monkeypatch.setattr("payloq_api.services.model_compare.get_adapter", fake_adapter)
    monkeypatch.setattr(
        "payloq_api.services.model_compare.product_judge_enabled", lambda: False
    )
    payload = run_model_comparison(
        pack=pack,
        text=inp.scenario_description.en,
        language="en",
        options=inp.options.model_dump(),
        models=["slow-model", "steady-model", JUDGE_NAME],
        pack_model="steady-model",
    )
    by_name = {row["model"]: row for row in payload["models"]}
    assert JUDGE_NAME not in by_name
    assert payload["judge_name"] == JUDGE_NAME
    assert payload["judge_in_comparison_set"] is False
    assert by_name["slow-model"]["timeout"] is True
    assert by_name["slow-model"]["excluded_from_ranking"] is True
    # A model that never finished shows no scores ("—"), not zeros.
    assert by_name["slow-model"]["parameter_score"] is None
    assert by_name["slow-model"]["composite_score"] is None
    assert payload["recommended_model"] == "steady-model"
    ranked = local_recommendation_candidates(payload["models"])
    assert [row["model"] for row in ranked] == ["steady-model"]


def test_chat_uses_recommendation_and_shows_override(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    (tmp_path / "comparison.json").write_text(
        json.dumps({"recommended_model": "listed-model"}),
        encoding="utf-8",
    )
    run = SimpleNamespace(
        artifact_dir=str(tmp_path),
        llm_adapter="ollama",
        llm_model="generate-time-model",
    )
    settings = SimpleNamespace(ollama_host="http://unused", ollama_timeout=1, ollama_model="other")
    choice = resolve_run_chat_llm(run, settings)
    assert (choice.adapter, choice.model) == ("ollama", "listed-model")
    assert choice.source == "recommendation"
    assert choice.override is False

    override = resolve_run_chat_llm(run, settings, ollama_model_override="picked-model")
    assert override.model == "picked-model"
    assert override.override is True
    assert override.source == "override"
    assert override.recommended_model == "listed-model"

    bare = SimpleNamespace(artifact_dir=None, llm_adapter="ollama", llm_model="generate-time-model")
    with pytest.raises(ModelUnavailable):
        resolve_run_chat_llm(bare, settings)

    seen: dict = {}

    def fake_demo(_pack, **kwargs):
        seen.update(kwargs)
        return ChatDemoResult(
            question="q",
            answer="ok",
            figures={},
            preset=None,
            llm_adapter=kwargs["llm"],
            llm_model=kwargs["ollama_model"],
            fallback_note=None,
            metrics=None,
        )

    monkeypatch.setattr("payloq_api.services.chat.load_pack_from_run", lambda _run: object())
    monkeypatch.setattr("payloq_api.services.chat.run_chat_demo", fake_demo)
    result = chat_on_run(run, settings, question="Why?", language="en")
    assert seen["ollama_model"] == "listed-model"
    assert seen["llm"] == "ollama"
    assert seen["no_fallback_stub"] is True
    assert result.model_source == "recommendation"
    assert result.model_override is False
    assert result.llm_model == "listed-model"

    def wrong_model(_pack, **kwargs):
        _ = kwargs
        return ChatDemoResult(
            question="q",
            answer="template",
            figures={},
            preset=None,
            llm_adapter="stub",
            llm_model="stub",
            fallback_note="fell back to stub",
            metrics=None,
        )

    monkeypatch.setattr("payloq_api.services.chat.run_chat_demo", wrong_model)
    with pytest.raises(ModelUnavailable):
        chat_on_run(run, settings, question="Why?", language="en")
