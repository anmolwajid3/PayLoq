"""The full benchmark uses the same scoring and side-by-side judge as Generate."""

from __future__ import annotations

import json
from pathlib import Path

from payloq_api.services import benchmark as bm
from payloq_api.services.model_compare import failure_reason
from payloq_llm.adapters import StubLlmAdapter, take_usage

ROOT = Path(__file__).resolve().parents[1]


class _Good(StubLlmAdapter):
    """Correct answers (the stub reads the figures) and some token counts."""

    def __init__(self, tag: str) -> None:
        super().__init__()
        self.model = tag

    def answer_numeric_probe(self, probe_id, question, pack_summary):
        out = super().answer_numeric_probe(probe_id, question, pack_summary)
        from payloq_llm.adapters import add_usage

        add_usage(self, {"tokens_in": 100, "tokens_out": 10, "latency_ms": 5})
        return out


class _NoMemory:
    name = "ollama"

    def __init__(self, tag: str) -> None:
        self.model = tag
        self.calls = 0

    def _boom(self, *_a, **_k):
        self.calls += 1
        raise RuntimeError(
            "Ollama unavailable at http://ollama:11434 (model=big). Underlying error: HTTP Error "
            "500 (model requires more system memory (12.4 GiB) than is available (7.1 GiB))"
        )

    extract_parameters = interpret_figures = answer_numeric_probe = _boom


class _Judge:
    name = "cloud"

    def __init__(self) -> None:
        self.prompts: list[str] = []

    def interpret_figures(self, question, figures):
        _ = figures
        self.prompts.append(question)
        letters = [line.split()[1] for line in question.splitlines() if line.startswith("Answer ")]
        letters = [x.strip(":") for x in letters] or ["A", "B"]
        return json.dumps(
            {
                "answers": {
                    x: {"factual": 0.6, "understandable": 0.6, "no_invented_causes": 1.0}
                    for x in letters
                },
                "ranking": letters,
                "reason": "similar",
            }
        )


def _run(models, factory, *, judge=False):
    return bm.run_matrix(
        repo_root=ROOT,
        models=models,
        host="http://unused",
        seeds=bm.QUICK_SEEDS,
        use_judge=judge,
        adapter_factory=factory,
        judge_factory=(lambda _pack: _Judge()) if judge else None,
    )


def test_every_ready_made_scenario_is_scored_once_per_seed() -> None:
    result = _run(["a:3b", "b:7b"], _Good)
    scenarios = result["scenarios"]
    assert scenarios and "invoices_out_of_balance" not in scenarios
    assert len(result["rows"]) == 2 * len(scenarios)
    by_model = {row["model"]: row for row in result["by_model"]}
    assert by_model["a:3b"]["runs"] == len(scenarios)
    assert by_model["a:3b"]["reading_score"] == 1.0
    assert by_model["a:3b"]["mom_score"] == 1.0
    assert by_model["a:3b"]["tokens_total"] > 0
    assert by_model["a:3b"]["composite"] is not None
    assert {cell["scenario_id"] for cell in result["by_scenario"]} == set(scenarios)


def test_the_judge_compares_each_scenario_side_by_side_and_sets_the_explanation_score() -> None:
    result = _run(["a:3b", "b:7b"], _Good, judge=True)
    assert len(result["side_by_side"]) == len(result["scenarios"])
    for row in result["rows"]:
        assert row["interpretation_source"] == "judge"
        assert row["interpretation_score"] <= row["judge_score"] + 1e-9


def test_a_model_that_does_not_fit_in_memory_is_skipped_with_a_plain_reason() -> None:
    made: list[_NoMemory] = []

    def factory(tag):
        if tag == "big:70b":
            made.append(_NoMemory(tag))
            return made[-1]
        return _Good(tag)

    result = _run(["big:70b", "a:3b"], factory)
    assert made[0].calls == 1  # not asked again after the first refusal
    big = next(row for row in result["by_model"] if row["model"] == "big:70b")
    assert big["excluded_from_ranking"] is True
    assert "does not fit in memory" in big["error"]
    assert "12.4 GB" in big["error"]
    small = next(row for row in result["by_model"] if row["model"] == "a:3b")
    assert not small.get("excluded_from_ranking")


def test_memory_reason_reads_ollamas_numbers() -> None:
    row = {
        "_stop_kind": "memory",
        "notes": "model requires more system memory (5.5 GiB) than is available (3.0 GiB)",
    }
    en, fi = failure_reason(row)
    assert "5.5 GB" in en and "3.0 GB" in en
    assert "muistiin" in fi


def test_answers_are_saved_for_spot_check_and_the_report(tmp_path: Path) -> None:
    result = _run(["a:3b"], _Good)
    bm.save_answers(tmp_path, result, {"depth": "quick"})
    saved = bm.load_answers(tmp_path)
    assert saved["depth"] == "quick"
    assert len(saved["rows"]) == len(result["rows"])
    first = saved["rows"][0]
    assert first["interpretation_answer"]
    assert first["probe_answers"]


def test_usage_is_counted_per_answer_set() -> None:
    adapter = _Good("a:3b")
    from payloq_llm.adapters import add_usage

    add_usage(adapter, {"tokens_in": 3, "tokens_out": 2, "latency_ms": 1})
    assert take_usage(adapter)["tokens_in"] == 3
    assert take_usage(adapter)["calls"] == 0


def test_both_languages_give_a_separate_finnish_score() -> None:
    result = bm.run_matrix(
        repo_root=ROOT,
        models=["a:3b"],
        host="http://unused",
        seeds=bm.QUICK_SEEDS,
        use_judge=True,
        adapter_factory=_Good,
        judge_factory=lambda _pack: _Judge(),
        languages="both",
    )
    scenarios = result["scenarios"]
    assert result["languages"] == "both"
    assert len(result["rows"]) == 2 * len(scenarios)
    assert {row["language"] for row in result["rows"]} == {"fi", "en"}
    # The judge compares each language's answers on their own.
    assert len(result["side_by_side"]) == 2 * len(scenarios)
    row = result["by_model"][0]
    assert row["runs_fi"] == row["runs_en"] == len(scenarios)
    assert row["composite_fi"] is not None and row["composite_en"] is not None
    assert row["fi_quality_score"] is not None


class _Cloud(_Good):
    def __init__(self) -> None:
        super().__init__("cloud-ref")
        self.bound: list[str] = []
        self.cost_eur_total = 0.0

    def bind_scenario(self, scenario_id: str | None) -> None:
        self.bound.append(str(scenario_id))

    def interpret_figures(self, question, figures):
        self.cost_eur_total += 0.01
        return super().interpret_figures(question, figures)


def test_the_cloud_reference_answers_too_but_is_never_ranked(monkeypatch) -> None:
    cloud = _Cloud()
    monkeypatch.setattr(bm.mc, "_product_judge_adapter", lambda _sid: _Judge())
    result = bm.run_matrix(
        repo_root=ROOT,
        models=["a:3b"],
        host="http://unused",
        seeds=bm.QUICK_SEEDS,
        use_judge=True,
        adapter_factory=_Good,
        judge_factory=lambda _pack: _Judge(),
        reference=True,
        reference_factory=lambda: cloud,
    )
    assert [row["model"] for row in result["by_model"]] == ["a:3b"]
    assert all(row["model"] == "a:3b" for row in result["rows"])
    ref = result["reference"]
    assert ref["reference"] is True and ref["status"] == "ok"
    assert ref["runs"] == len(result["scenarios"])
    assert ref["composite"] is not None
    assert ref["cost_eur"] > 0
    # Only the ready-made synthetic scenarios are sent to the cloud.
    assert set(cloud.bound) <= set(result["scenarios"])


def test_without_a_key_the_reference_is_reported_as_unavailable() -> None:
    def no_key():
        raise RuntimeError("OPENROUTER_API_KEY is not set")

    result = bm.run_matrix(
        repo_root=ROOT,
        models=["a:3b"],
        host="http://unused",
        seeds=bm.QUICK_SEEDS,
        use_judge=False,
        adapter_factory=_Good,
        reference=True,
        reference_factory=no_key,
    )
    assert result["by_model"][0]["composite"] is not None
    assert result["reference"]["status"] == "unavailable"
    assert "could not be used" in result["reference"]["reason"]
