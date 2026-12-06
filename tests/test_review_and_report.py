"""Human spot checks on samples and the results report."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from payloq_api.services import benchmark as bm
from payloq_api.services import review as rv
from payloq_api.services.report import build_report
from payloq_api.services.scorecards import board_path
from payloq_llm.adapters import StubLlmAdapter

ROOT = Path(__file__).resolve().parents[1]


class _Model(StubLlmAdapter):
    def __init__(self, tag: str) -> None:
        super().__init__()
        self.model = tag


class _Judge:
    name = "cloud"

    def interpret_figures(self, question, figures):
        _ = figures
        letters = [
            line.split()[1].strip(":")
            for line in question.splitlines()
            if line.startswith("Answer ")
        ] or ["A"]
        return json.dumps(
            {
                "answers": {
                    x: {"factual": 0.8, "understandable": 0.8, "no_invented_causes": 1.0}
                    for x in letters
                },
                "ranking": letters,
                "reason": "both read the figures",
            }
        )


@pytest.fixture
def finished(tmp_path: Path) -> Path:
    result = bm.run_matrix(
        repo_root=ROOT,
        models=["a:3b", "b:7b"],
        host="http://unused",
        seeds=bm.QUICK_SEEDS,
        use_judge=True,
        adapter_factory=_Model,
        judge_factory=lambda _pack: _Judge(),
    )
    bm.save_answers(tmp_path, result, {"depth": "quick", "hardware": {"cpu_cores": 4}})
    rows = []
    for row in result["by_model"]:
        rows.append({**row, "race_included": True})
    board_path(tmp_path).parent.mkdir(parents=True, exist_ok=True)
    board_path(tmp_path).write_text(
        json.dumps({"rows": rows, "by_scenario": result["by_scenario"]}), encoding="utf-8"
    )
    return tmp_path


def test_answer_samples_are_blind_until_rated(finished: Path) -> None:
    payload = rv.review_payload(finished, ROOT)
    cards = payload["answers"]
    assert {card["model"] for card in cards} == {"a:3b", "b:7b"}
    assert len([c for c in cards if c["model"] == "a:3b"]) == rv.ANSWERS_PER_MODEL
    first = cards[0]
    assert "judge_score" not in first and "code_score" not in first
    rv.save_answer_review(
        finished,
        card_id=first["id"],
        reviewer="payloq",
        ratings={"factual": "yes", "understandable": "partly", "no_invented_causes": "yes"},
    )
    again = rv.review_payload(finished, ROOT)
    rated = next(c for c in again["answers"] if c["id"] == first["id"])
    assert rated["judge_score"] is not None
    assert rated["review"]["ratings"]["understandable"] == "partly"
    assert again["summary"]["answers_reviewed"] == 1
    assert again["summary"]["agreement_with_judge"] == 1.0


def test_the_sample_is_the_same_every_time(finished: Path) -> None:
    one = [c["id"] for c in rv.review_payload(finished, ROOT)["answers"]]
    two = [c["id"] for c in rv.review_payload(finished, ROOT)["answers"]]
    assert one == two


def test_incomplete_ratings_are_refused(finished: Path) -> None:
    card = rv.review_payload(finished, ROOT)["answers"][0]
    with pytest.raises(rv.ReviewError):
        rv.save_answer_review(
            finished, card_id=card["id"], reviewer="p", ratings={"factual": "yes"}
        )


def test_generated_data_samples_cover_every_dataset_kind(finished: Path) -> None:
    cards = rv.review_payload(finished, ROOT)["data"]
    kinds = {card["kind"] for card in cards}
    assert kinds == {"month", "invoices", "projection", "history"}
    card = next(c for c in cards if c["kind"] == "invoices")
    rv.save_data_review(finished, card_id=card["id"], reviewer="p", verdict="credible")
    other = next(c for c in cards if c["kind"] == "projection")
    rv.save_data_review(
        finished, card_id=other["id"], reviewer="p", verdict="not_credible", note="too flat"
    )
    summary = rv.review_payload(finished, ROOT)["summary"]
    assert summary["data_reviewed"] == 2
    assert summary["data_credible_share"] == 0.5
    assert summary["data_notes"][0]["note"] == "too flat"
    with pytest.raises(rv.ReviewError):
        rv.save_data_review(finished, card_id=card["id"], reviewer="p", verdict="maybe")


def test_the_report_ranks_by_score_and_lists_method_findings_and_limits(finished: Path) -> None:
    report = build_report(finished)
    assert report["has_results"] is True
    assert "synthetic" in report["disclaimer_en"]
    assert len(report["method_en"]) == len(report["method_fi"])
    places = [m.get("place") for m in report["models"] if m["finished"]]
    assert places == list(range(1, len(places) + 1))
    assert report["findings"]["best_overall"] in {"a:3b", "b:7b"}
    assert report["hardware"] == {"cpu_cores": 4}
    assert report["judge_used"] is True
    assert any("one dataset" in line for line in report["limitations_en"])
    assert report["judge_notes"]


def test_an_empty_report_says_there_are_no_results(tmp_path: Path) -> None:
    report = build_report(tmp_path)
    assert report["has_results"] is False
    assert report["models"] == []


def test_the_report_says_when_finnish_was_not_run_separately(finished: Path) -> None:
    report = build_report(finished)
    assert report["languages"] == "scenario"
    assert any("own language" in line for line in report["limitations_en"])
    assert all("overall_fi" in model for model in report["models"])


def test_the_report_shows_the_cloud_reference_apart_from_the_ranking(tmp_path: Path) -> None:
    result = bm.run_matrix(
        repo_root=ROOT,
        models=["a:3b"],
        host="http://unused",
        seeds=bm.QUICK_SEEDS,
        use_judge=False,
        adapter_factory=_Model,
        reference=True,
        reference_factory=lambda: _Model("cloud-ref"),
    )
    bm.save_answers(tmp_path, result, {"depth": "quick"})
    board_path(tmp_path).parent.mkdir(parents=True, exist_ok=True)
    board_path(tmp_path).write_text(
        json.dumps({"rows": [{**row, "race_included": True} for row in result["by_model"]]}),
        encoding="utf-8",
    )
    report = build_report(tmp_path)
    assert report["reference"]["model"] == "cloud-ref"
    assert report["reference"]["overall"] is not None
    assert [m["model"] for m in report["models"]] == ["a:3b"]


def test_a_partly_answered_model_is_not_ranked_and_says_why(finished: Path) -> None:
    # A model that answered some question sets before the model server stopped.
    path = bm.answers_path(finished)
    saved = json.loads(path.read_text(encoding="utf-8"))
    mine = [row for row in saved["rows"] if row["model"] == "a:3b"]
    mine[0]["status"] = "failed"
    mine[0]["failure_reason_en"] = "The model server could not run this model."
    mine[0]["failure_reason_fi"] = "Mallipalvelin ei pystynyt ajamaan tätä mallia."
    path.write_text(json.dumps(saved), encoding="utf-8")
    board = json.loads(board_path(finished).read_text(encoding="utf-8"))
    for row in board["rows"]:
        if row["model"] == "a:3b":
            row["excluded_from_ranking"] = True
            row["error"] = "The model server could not run this model."
    board_path(finished).write_text(json.dumps(board), encoding="utf-8")

    report = build_report(finished)
    partly = next(m for m in report["models"] if m["model"] == "a:3b")
    assert partly["finished"] is False and "place" not in partly
    total = len(mine)
    assert partly["reason"].startswith(f"Answered only {total - 1} of {total} question sets")
    assert partly["reason_fi"].startswith(f"Vastasi vain {total - 1}/{total}")
    assert report["findings"]["best_overall"] == "b:7b"


def test_best_value_is_left_out_when_every_cost_is_zero(finished: Path) -> None:
    from payloq_benchmark.costs import save_settings

    assert build_report(finished)["findings"]["best_value"] is not None
    save_settings(
        finished,
        {
            "hardware_price_eur": 0,
            "power_watts": 0,
            "electricity_eur_per_kwh": 0,
            "upkeep_hours_per_year": 0,
            "upkeep_eur_per_hour": 0,
        },
    )
    assert build_report(finished)["findings"]["best_value"] is None
