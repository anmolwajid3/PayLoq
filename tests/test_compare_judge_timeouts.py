"""Generate-time comparison: judge switch, timeouts, and parameters that cannot be scored."""

from __future__ import annotations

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
