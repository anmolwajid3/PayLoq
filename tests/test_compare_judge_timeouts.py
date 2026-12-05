"""Generate-time comparison: judge switch, timeouts, and parameters that cannot be scored."""

from __future__ import annotations

from itertools import pairwise
from pathlib import Path

import pytest
from payloq_api.services import model_compare as mc
from payloq_generator.engine import generate_pack, load_input

ROOT = Path(__file__).resolve().parents[1]


def _pack():
    inp = load_input(ROOT / "scenarios" / "good" / "input.json")
    return inp, generate_pack(inp, seed=2)


class _Slow:
    """Times out on its first question and counts how often it was asked."""

    name = "ollama"

    def __init__(self, tag: str, error: str = "Ollama timed out after 600s at host.") -> None:
        self.model = tag
        self.calls = 0
        self.error = error

    def extract_parameters(self, *_args, **_kwargs):
        self.calls += 1
        raise RuntimeError(self.error)

    def interpret_figures(self, *_args, **_kwargs):
        self.calls += 1
        raise RuntimeError(self.error)

    def answer_numeric_probe(self, *_args, **_kwargs):
        self.calls += 1
        raise RuntimeError(self.error)


def test_a_model_is_not_asked_again_after_a_timeout(monkeypatch) -> None:
    inp, pack = _pack()
    made: list[_Slow] = []
    seen_kwargs: list[dict] = []

    def fake(_name, **kw):
        seen_kwargs.append(kw)
        made.append(_Slow(kw["model"]))
        return made[-1]

    monkeypatch.setattr(mc, "get_adapter", fake)
    monkeypatch.setattr(mc, "product_judge_enabled", lambda: False)
    payload = mc.run_model_comparison(
        pack=pack,
        text="x",
        language="en",
        options=inp.options.model_dump(),
        models=["slow:7b"],
        timeout_s=120,
    )
    assert made[0].calls == 1
    assert seen_kwargs[0]["http_timeout_retries"] == 0
    row = payload["models"][0]
    assert row["timeout"] is True
    assert row["excluded_from_ranking"] is True
    assert "120 seconds" in row["failure_reason_en"]
    assert "120 sekunnissa" in row["failure_reason_fi"]
    assert "_stop_kind" not in row


def test_a_server_error_stops_the_model_with_a_plain_reason(monkeypatch) -> None:
    inp, pack = _pack()
    made: list[_Slow] = []

    def fake(_name, **kw):
        made.append(_Slow(kw["model"], error="Ollama unavailable at host (model=x)."))
        return made[-1]

    monkeypatch.setattr(mc, "get_adapter", fake)
    monkeypatch.setattr(mc, "product_judge_enabled", lambda: False)
    payload = mc.run_model_comparison(
        pack=pack, text="x", language="en", options=inp.options.model_dump(), models=["big:8b"]
    )
    row = payload["models"][0]
    assert made[0].calls == 1
    assert row["status"] == "failed"
    assert row["excluded_from_ranking"] is True
    assert "could not run this model" in row["failure_reason_en"]


def test_composite_leaves_out_a_parameter_score_that_was_not_scored() -> None:
    scores = {
        "reading_score": 1.0,
        "mom_score": 1.0,
        "interpretation_score": 1.0,
        "fi_quality_score": 1.0,
    }
    assert mc._composite({**scores, "parameter_score": None}) == pytest.approx(1.0)
    assert mc._composite({**scores, "parameter_score": 0.0}) == pytest.approx(0.75)


def test_judge_on_generate_needs_only_the_switch_and_the_key(monkeypatch) -> None:
    inp, pack = _pack()

    class Model:
        name = "ollama"

        def __init__(self, tag: str) -> None:
            self.model = tag

        def extract_parameters(self, *_args, **_kwargs):
            return {}

        def interpret_figures(self, *_args, **_kwargs):
            return "Cash changes with the open invoices."

        def answer_numeric_probe(self, *_args, **_kwargs):
            return '{"value": null}'

    built: list[tuple] = []

    def fake_product_adapter(*, model=None, scenario_id=None, provider_model=None):
        _ = scenario_id
        built.append((model, provider_model))
        raise RuntimeError("no network in tests")

    monkeypatch.delenv("PAYLOQ_CLOUD_BENCH", raising=False)
    monkeypatch.setattr(mc, "get_adapter", lambda _n, **kw: Model(kw["model"]))
    monkeypatch.setattr(mc, "product_judge_enabled", lambda: True)
    monkeypatch.setattr(
        "payloq_llm.cloud_anthropic.build_product_cloud_adapter", fake_product_adapter
    )
    payload = mc.run_model_comparison(
        pack=pack, text="x", language="en", options=inp.options.model_dump(), models=["m:3b"]
    )
    assert len(built) == 1
    assert "Cloud reference is off" not in (payload["judge_skipped"] or "")


def test_dates_and_years_are_not_counted_as_invented_amounts() -> None:
    from payloq_benchmark.graders import extract_money_like_numbers

    text = "Cash is -87,960 € in week 3 (2026-11-21, i.e. 21.11.2026) in 2026."
    assert extract_money_like_numbers(text) == [-87960.0]
    assert extract_money_like_numbers("a 2026 € fee") == [2026.0]


def test_finnish_score_does_not_apply_to_an_english_prompt() -> None:
    from payloq_benchmark.pack_summary import build_pack_summary
    from payloq_llm.adapters import StubLlmAdapter

    inp, pack = _pack()
    row = mc.score_model_on_pack(
        adapter=StubLlmAdapter(preset=pack.input.parameters_from_language_model),
        model="stub",
        description_fi=inp.scenario_description.fi,
        description_en=inp.scenario_description.en,
        options=inp.options.model_dump(),
        parameter_key=pack.input.parameters_from_language_model.model_dump(),
        pack_summary=build_pack_summary(pack),
        language="en",
    )
    assert row["fi_quality_score"] is None
    assert row["fi_band"] == "n/a"
    scores = {"reading_score": 1.0, "mom_score": 1.0, "interpretation_score": 1.0}
    assert mc._composite({**scores, "fi_quality_score": None}) == pytest.approx(
        mc._composite({**scores, "fi_quality_score": 1.0})
    )


def test_a_timed_out_model_shows_no_scores(monkeypatch) -> None:
    inp, pack = _pack()
    monkeypatch.setattr(mc, "get_adapter", lambda _n, **kw: _Slow(kw["model"]))
    monkeypatch.setattr(mc, "product_judge_enabled", lambda: False)
    payload = mc.run_model_comparison(
        pack=pack, text="x", language="en", options=inp.options.model_dump(), models=["s:7b"]
    )
    row = payload["models"][0]
    for key in ("parameter_score", "reading_score", "mom_score", "composite_score"):
        assert row[key] is None
    assert row["fi_band"] is None


@pytest.mark.parametrize("seed", [1, 7, 39, 99])
def test_cash_critical_last_month_keeps_loans_on_their_path(seed: int) -> None:
    inp = load_input(ROOT / "scenarios" / "cash_critical" / "input.json")
    pack = generate_pack(inp, seed=seed)
    months = pack.monthly_reports.months
    loans = [m.balance_sheet.equity_and_liabilities.loans for m in months]
    steps = [round(a - b, 2) for a, b in pairwise(loans)]
    # Loans only fall by the regular repayment (or not at all near the floor).
    assert max(steps) <= max(steps[:-1]) + 0.01
    for m in months:
        bs = m.balance_sheet
        assets = bs.assets
        el = bs.equity_and_liabilities
        assert (
            abs(
                assets.fixed_assets
                + assets.inventory
                + assets.receivables
                + assets.cash
                - assets.total_assets
            )
            < 0.02
        )
        assert abs(assets.total_assets - el.total_equity_and_liabilities) < 0.02


def _steady_models(monkeypatch) -> None:
    class Model:
        name = "ollama"

        def __init__(self, tag: str) -> None:
            self.model = tag

        def extract_parameters(self, *_args, **_kwargs):
            return {}

        def interpret_figures(self, *_args, **_kwargs):
            return "Cash changes with the open invoices."

        def answer_numeric_probe(self, *_args, **_kwargs):
            return '{"value": null}'

    monkeypatch.setattr(mc, "get_adapter", lambda _n, **kw: Model(kw["model"]))


def test_judge_ticked_at_generate_runs_even_when_the_switch_is_off(monkeypatch) -> None:
    inp, pack = _pack()
    _steady_models(monkeypatch)
    built: list[int] = []

    def fake_judge(*_args):
        built.append(1)
        raise RuntimeError("no network in tests")

    monkeypatch.setattr(mc, "product_judge_enabled", lambda: False)
    monkeypatch.setattr(mc, "_product_judge_adapter", fake_judge)
    payload = mc.run_model_comparison(
        pack=pack,
        text="x",
        language="en",
        options=inp.options.model_dump(),
        models=["m:3b"],
        use_judge=True,
    )
    assert built == [1]
    assert "Live judging is off" not in (payload["judge_skipped"] or "")


def test_judge_unticked_at_generate_makes_no_call(monkeypatch) -> None:
    inp, pack = _pack()
    _steady_models(monkeypatch)

    def boom(*_args):
        raise AssertionError("must not build a judge")

    monkeypatch.setattr(mc, "product_judge_enabled", lambda: True)
    monkeypatch.setattr(mc, "_product_judge_adapter", boom)
    payload = mc.run_model_comparison(
        pack=pack,
        text="x",
        language="en",
        options=inp.options.model_dump(),
        models=["m:3b"],
        use_judge=False,
    )
    assert payload["side_by_side"]["status"] == "skipped"
    assert "not chosen" in payload["judge_skipped"]


def test_the_judge_is_told_the_data_is_made_up_so_it_is_not_refused(monkeypatch) -> None:
    from payloq_llm.cloud_anthropic import GENERATED_PACK_ID

    _inp, pack = _pack()
    assert mc.judge_scenario_id(pack) == "good"
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test-not-real")
    adapter = mc._product_judge_adapter(mc.judge_scenario_id(pack))
    adapter._assert_synthetic(adapter.scenario_id)  # raises when refused

    custom = pack.model_copy(deep=True)
    custom.input.options.scenario_id = "boutique_hotel"
    custom.input.meta.scenario = None
    assert mc.judge_scenario_id(custom) == GENERATED_PACK_ID
    custom.input.meta.fictional = False
    assert mc.judge_scenario_id(custom) is None


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        ("judge call failed: HTTP Error 401: Unauthorized", "did not accept the key"),
        ("judge call failed: HTTP Error 402: Payment Required", "no credit"),
        ("judge call failed: Cloud reference refuses non-synthetic input", "made-up"),
        ("judge reply could not be read", "expected format"),
        ("something new", "could not judge"),
    ],
)
def test_judge_failures_are_explained_in_plain_words(error, expected) -> None:
    en, fi = mc.judge_failure_text(error)
    assert expected in en
    assert fi


def test_local_answers_have_a_length_cap(monkeypatch) -> None:
    from payloq_llm.adapters import ollama_max_reply_tokens

    monkeypatch.delenv("PAYLOQ_OLLAMA_MAX_REPLY_TOKENS", raising=False)
    assert ollama_max_reply_tokens() == 1536
    monkeypatch.setenv("PAYLOQ_OLLAMA_MAX_REPLY_TOKENS", "800")
    assert ollama_max_reply_tokens() == 800
    monkeypatch.setenv("PAYLOQ_OLLAMA_MAX_REPLY_TOKENS", "nonsense")
    assert ollama_max_reply_tokens() == 1536
