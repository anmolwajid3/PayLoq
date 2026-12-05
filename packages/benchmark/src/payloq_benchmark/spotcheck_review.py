"""Spot-check sample, blind rows, and agreement status.

The fixed set is every ready-made scenario at seeds 1, 2, 3, 42, and 99,
for each race model. The random set is 10 further answers per model. The
same sampling seed always selects the same random cases.

Agreement is the share of a model's interpretation reviews where the human
verdict matches the stored judge verdict, and only after 10 of those reviews.
Exact 80% ranks the model. 79% is below the threshold. This module does not
call a model, does not read an API key, and does not change a score.
"""

from __future__ import annotations

import json
import math
import random
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from payloq_llm.answer_checker import found_field_names
from payloq_schemas.broken import scenario_is_broken_on_purpose

from payloq_benchmark.config import BenchmarkConfig
from payloq_benchmark.graders import DEFAULT_PROBES, wrong_language_marker
from payloq_benchmark.ranking import (
    AGREEMENT_THRESHOLD,
    RACE_ON,
    STATUS_BELOW,
    STATUS_PENDING,
    STATUS_RANKED,
    STATUS_WITHHELD,
    agreement_status,
)

FIXED_SEEDS: tuple[int, ...] = (1, 2, 3, 42, 99)
RANDOM_PER_MODEL = 10
RANDOM_SAMPLE_SEED = 42
MIN_INTERPRETATION_REVIEWS = 10

# Plain labels for pack figures. The wire uses these words, not the code keys.
FIGURE_LABELS: dict[str, tuple[str, str]] = {
    "cash_end": ("Cash at period end", "Kassasaldo kauden lopussa"),
    "revenue_last": ("Revenue in the last month", "Viimeisimmän kuukauden liikevaihto"),
    "mom_revenue_change": (
        "Month-over-month revenue change",
        "Liikevaihdon muutos kuukaudesta",
    ),
    "first_negative_projection_week": (
        "First negative projection week",
        "Ensimmäinen negatiivinen ennusteviikko",
    ),
}

VERDICT_AGREE = "agree"
VERDICT_DISAGREE = "disagree"
VERDICT_UNSURE = "unsure"
VERDICTS = frozenset({VERDICT_AGREE, VERDICT_DISAGREE, VERDICT_UNSURE})

JUDGE_PASS = "pass"
JUDGE_FAIL = "fail"
JUDGE_VERDICTS = frozenset({JUDGE_PASS, JUDGE_FAIL})

DECISION_WITHHOLD = "withhold"
DECISION_CHANGE_JUDGE = "change_judge"
DECISIONS = frozenset({DECISION_WITHHOLD, DECISION_CHANGE_JUDGE})

# Scores and the judge verdict stay off the wire until the reviewer submits.
HIDDEN_BEFORE_SUBMIT = frozenset(
    {
        "judge_score",
        "auto_score",
        "judge_verdict",
        "code_interpretation_score",
        "interpretation_score",
        "fi_quality_score",
        "composite",
        "composite_score",
        "parameter_score",
        "reading_score",
        "mom_score",
        "avg_judge",
        "avg_parameter",
        "avg_reading",
        "avg_mom",
        "avg_interpretation",
    }
)

_HIDDEN_OVERLAY_KEYS = (
    "model_answer",
    "judge_verdict",
    "judge_score",
    "auto_score",
    "judge_note",
    "figures",
    "timeout",
    "language",
)


def ready_made_scenario_ids(root: Path) -> list[str]:
    """Preset directories that ship an input file and can score models.

    Sorted, so the sample is stable. Test scenarios broken on purpose are left out:
    their data is wrong by design, so it says nothing about how well a model reads.
    """
    base = Path(root) / "scenarios"
    if not base.is_dir():
        return []
    return sorted(
        path.name
        for path in base.iterdir()
        if path.is_dir()
        and (path / "input.json").is_file()
        and not scenario_is_broken_on_purpose(path)
    )


def spotcheck_models() -> list[str]:
    """Race models the reviewer checks. The optional model and the judge are out."""
    return list(RACE_ON)


def interpretation_question() -> str:
    return BenchmarkConfig().interpretation_question_en


def probe_questions() -> list[tuple[str, str]]:
    return [(probe.id, probe.question_en) for probe in DEFAULT_PROBES]


def scenario_language(root: Path, scenario_id: str) -> str:
    """Language the ready-made scenario asks in. Missing files stay English."""
    path = Path(root) / "scenarios" / scenario_id / "input.json"
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return "en"
    options = raw.get("options") if isinstance(raw, dict) else None
    if isinstance(options, dict) and str(options.get("language") or "") == "fi":
        return "fi"
    return "en"


def classify_wrong_language(text: str, *, expected_language: str) -> str | None:
    """Same marker the scorecard classifier returns. Does not score."""
    return wrong_language_marker(text, expected_language=expected_language)


def make_row_id(
    set_name: str,
    model: str,
    scenario_id: str,
    seed: int,
    question_id: str,
) -> str:
    return "|".join((set_name, model, scenario_id, str(int(seed)), question_id))


def build_catalog(root: Path, *, random_seed: int = RANDOM_SAMPLE_SEED) -> list[dict[str, Any]]:
    """Fixed grid plus the random sample. Answers and judge scores are empty here."""
    scenarios = ready_made_scenario_ids(root)
    models = spotcheck_models()
    config = BenchmarkConfig()
    languages = {scenario_id: scenario_language(root, scenario_id) for scenario_id in scenarios}
    questions_en = dict(probe_questions())
    questions_fi = {probe.id: probe.question_fi for probe in DEFAULT_PROBES}
    rows: list[dict[str, Any]] = []
    for model in models:
        for scenario_id in scenarios:
            language = languages[scenario_id]
            question = (
                config.interpretation_question_fi
                if language == "fi"
                else config.interpretation_question_en
            )
            for seed in FIXED_SEEDS:
                rows.append(
                    _blank_row(
                        set_name="fixed",
                        model=model,
                        scenario_id=scenario_id,
                        seed=seed,
                        question_id="interpretation",
                        question=question,
                        language=language,
                    )
                )
    cases = random_cases(scenarios, probe_questions(), seed=random_seed, k=RANDOM_PER_MODEL)
    for model in models:
        for scenario_id, seed, question_id in cases:
            language = languages.get(scenario_id, "en")
            question = (
                questions_fi[question_id] if language == "fi" else questions_en[question_id]
            )
            rows.append(
                _blank_row(
                    set_name="random",
                    model=model,
                    scenario_id=scenario_id,
                    seed=seed,
                    question_id=question_id,
                    question=question,
                    language=language,
                )
            )
    rows.sort(key=_sort_key)
    return rows


def random_cases(
    scenarios: list[str],
    questions: list[tuple[str, str]],
    *,
    seed: int,
    k: int,
) -> list[tuple[str, int, str]]:
    """Same seed and same pool always return the same cases, in sorted order."""
    pool = sorted(
        (scenario_id, sample_seed, question_id)
        for scenario_id in scenarios
        for sample_seed in FIXED_SEEDS
        for question_id, _question in questions
    )
    if k >= len(pool):
        return pool
    if k < 1:
        return []
    picked = random.Random(int(seed)).sample(pool, k)
    picked.sort()
    return picked


def apply_hidden(
    rows: list[dict[str, Any]], hidden: dict[str, dict[str, Any]]
) -> list[dict[str, Any]]:
    """Copy only answer text and judge fields. Other hidden keys never join a row."""
    merged: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        extra = hidden.get(str(row.get("row_id") or ""))
        if isinstance(extra, dict):
            for key in _HIDDEN_OVERLAY_KEYS:
                if key in extra and extra[key] is not None:
                    item[key] = extra[key]
        merged.append(item)
    return merged


def apply_verdicts(rows: list[dict[str, Any]], verdicts: dict[str, str]) -> list[dict[str, Any]]:
    merged: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        verdict = verdicts.get(str(row.get("row_id") or ""))
        if verdict in VERDICTS:
            item["verdict"] = verdict
        merged.append(item)
    return merged


def project_row(row: dict[str, Any], *, reveal: bool) -> dict[str, Any]:
    """Public row. Judge and automatic scores stay off until ``reveal``."""
    public: dict[str, Any] = {
        "row_id": str(row.get("row_id") or ""),
        "set": str(row.get("set") or ""),
        "model": str(row.get("model") or ""),
        "scenario_id": str(row.get("scenario_id") or ""),
        "seed": int(row.get("seed") or 0),
        "question_id": str(row.get("question_id") or ""),
        "question": str(row.get("question") or ""),
        "model_answer": str(row.get("model_answer") or ""),
        "review_list": (
            "interpretation" if str(row.get("question_id") or "") == "interpretation" else "factual"
        ),
    }
    names = row_field_names(public["model_answer"], row.get("figures"))
    if names:
        public["field_names"] = names
    shown = public_figures(row)
    if shown:
        public["figures"] = shown
    elif str(row.get("model_answer") or "").strip():
        public["figures_missing"] = True
    verdict = row.get("verdict")
    if verdict in VERDICTS:
        public["verdict"] = verdict
    note = str(row.get("note") or "").strip()
    if note:
        public["note"] = note
    if reveal:
        judge_verdict = row.get("judge_verdict")
        if judge_verdict in JUDGE_VERDICTS:
            public["judge_verdict"] = judge_verdict
        for key in ("judge_score", "auto_score"):
            value = _finite_number(row.get(key))
            if value is not None:
                public[key] = value
        judge_note = str(row.get("judge_note") or "").strip()
        if judge_note:
            public["judge_note"] = judge_note
    return public


def strip_hidden_scores(value: Any) -> Any:
    """Drop score keys anywhere in a not-yet-submitted payload."""
    if isinstance(value, dict):
        return {
            key: strip_hidden_scores(inner)
            for key, inner in value.items()
            if key not in HIDDEN_BEFORE_SUBMIT
        }
    if isinstance(value, list):
        return [strip_hidden_scores(inner) for inner in value]
    return value


def verdicts_match(human: str, judge_verdict: str) -> bool:
    """Agree matches a passing judge. Disagree matches a failing judge. Unsure does not."""
    if human == VERDICT_AGREE and judge_verdict == JUDGE_PASS:
        return True
    return human == VERDICT_DISAGREE and judge_verdict == JUDGE_FAIL


def agreement_ratio(pairs: list[tuple[str, str]]) -> float | None:
    """Share of pairs that match. An empty list has no agreement yet."""
    if not pairs:
        return None
    matches = sum(1 for human, judge in pairs if verdicts_match(human, judge))
    return matches / len(pairs)


def agreement_for_rows(rows: list[dict[str, Any]]) -> float | None:
    """Agreement over interpretation reviews, after at least 10 of them.

    Factual rows and automatic failures stay out of the ratio. No judge
    verdicts at all means the judge has not been scored, so agreement stays
    unknown instead of dropping the model below the threshold.
    """
    reviewed = [
        row
        for row in rows
        if str(row.get("question_id") or "") == "interpretation"
        and row.get("verdict") in VERDICTS
        and classify_automatic_failure(row) is None
    ]
    if len(reviewed) < MIN_INTERPRETATION_REVIEWS:
        return None
    judged = [row for row in reviewed if row.get("judge_verdict") in JUDGE_VERDICTS]
    if not judged:
        return None
    pairs = [(str(row.get("verdict")), str(row.get("judge_verdict") or "")) for row in reviewed]
    return agreement_ratio(pairs)


def agreements_by_model(rows: list[dict[str, Any]]) -> dict[str, float | None]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        grouped.setdefault(str(row.get("model") or ""), []).append(row)
    return {model: agreement_for_rows(items) for model, items in grouped.items()}


def status_from_agreement(
    agreement: float | None,
    *,
    decision: str | None = None,
) -> str:
    """Map agreement to a ranking status. Withhold overrides the share.

    ``agreement_status`` ranks exact 80% and marks 79% below threshold.
    """
    if decision == DECISION_WITHHOLD:
        return STATUS_WITHHELD
    if agreement is None:
        return STATUS_PENDING
    return agreement_status(float(agreement))


def decision_pending(status: str, decision: str | None) -> bool:
    """Below threshold, and the reviewer has not chosen withhold or change judge."""
    return status == STATUS_BELOW and decision is None


def answer_overlays_for_runs(
    *,
    model: str,
    seed: int,
    runs: Iterable[Any],
    scenario_ids: Iterable[str] | None = None,
) -> dict[str, dict[str, str]]:
    """Map one seed's bench answers onto Spot-check row ids.

    The fixed row for a scenario keeps the interpretation text. Each probe
    answer is stored under the random-sample id for that probe. Blank text is
    omitted. Scores are not copied; the race must not invent them.
    """
    allowed = None if scenario_ids is None else {str(item) for item in scenario_ids}
    overlays: dict[str, dict[str, str]] = {}
    for run in runs:
        scenario_id, detail = _scenario_and_detail(run)
        if not scenario_id or (allowed is not None and scenario_id not in allowed):
            continue
        interpretation = str(detail.get("interpretation_answer") or "").strip()
        if interpretation:
            row_id = make_row_id("fixed", model, scenario_id, seed, "interpretation")
            overlays[row_id] = _overlay_from_detail(detail, interpretation)
        probes = detail.get("probe_answers") or {}
        if not isinstance(probes, dict):
            continue
        for probe_id, text in probes.items():
            body = str(text or "").strip()
            probe = str(probe_id or "").strip()
            if not body or not probe:
                continue
            row_id = make_row_id("random", model, scenario_id, seed, probe)
            overlays[row_id] = _overlay_from_detail(detail, body)
    return overlays


def _overlay_from_detail(detail: dict[str, Any], answer: str) -> dict[str, Any]:
    """Answer text plus figures and timeout. Scores stay off the overlay."""
    extra: dict[str, Any] = {"model_answer": answer}
    if detail.get("timeout") is True:
        extra["timeout"] = True
    language = str(detail.get("language") or "").strip()
    if language:
        extra["language"] = language
    figures = detail.get("figures")
    if isinstance(figures, dict) and figures:
        extra["figures"] = {
            str(key): value
            for key, value in figures.items()
            if str(key) not in {"allowed_facts", "scenario_id"}
        }
    judge_note = _judge_note(detail)
    if judge_note:
        extra["judge_note"] = judge_note
    return extra


def _judge_note(detail: dict[str, Any]) -> str:
    """Stored judge comment only. Empty and placeholder notes stay off the row."""
    judge = detail.get("judge")
    if not isinstance(judge, dict):
        return ""
    note = str(judge.get("notes") or "").strip()
    if note.lower() in {"", "llm-judge", "judge parse fallback", "judge empty", "judge failed"}:
        return ""
    return note


def _scenario_and_detail(run: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(run, dict):
        scenario_id = str(run.get("scenario_id") or "")
        detail = run.get("detail") or {}
    else:
        scenario_id = str(getattr(run, "scenario_id", "") or "")
        detail = getattr(run, "detail", None) or {}
    if not isinstance(detail, dict):
        detail = {}
    return scenario_id, detail


def fixed_case_pairs(rows: list[dict[str, Any]]) -> set[tuple[str, int]]:
    return {
        (str(row["scenario_id"]), int(row["seed"])) for row in rows if row.get("set") == "fixed"
    }


def classify_automatic_failure(row: dict[str, Any]) -> dict[str, str] | None:
    """Empty, timed out, or English-only on a Finnish prompt. Not a score."""
    answer = str(row.get("model_answer") or "").strip()
    if not answer:
        return {"reason": "empty"}
    if row.get("timeout") is True:
        return {"reason": "timed_out"}
    marker = classify_wrong_language(
        answer, expected_language=str(row.get("language") or "en")
    )
    if marker:
        return {"reason": "wrong_language", "marker": marker}
    return None


def row_field_names(answer: str, figures: Any) -> list[str]:
    """E-11 tokens in the answer. Figure keys are checked, then dropped from the wire."""
    probe: dict[str, Any] = {key: 0 for key in FIGURE_LABELS}
    if isinstance(figures, dict):
        for key, value in figures.items():
            if isinstance(key, str) and "_" in key:
                probe[key] = value
    if not str(answer or "").strip():
        return []
    return found_field_names(answer, probe)


def public_figures(row: dict[str, Any]) -> list[dict[str, Any]]:
    """Labeled numbers. A factual row shows the one figure its probe asks about."""
    raw = row.get("figures")
    if not isinstance(raw, dict):
        return []
    question_id = str(row.get("question_id") or "")
    if question_id == "interpretation":
        keys = [key for key in FIGURE_LABELS if key in raw]
    elif question_id in FIGURE_LABELS and question_id in raw:
        keys = [question_id]
    else:
        keys = [key for key in FIGURE_LABELS if key in raw]
    shown: list[dict[str, Any]] = []
    for key in keys:
        value = raw.get(key)
        if isinstance(value, bool) or (value is not None and not isinstance(value, (int, float))):
            continue
        label_en, label_fi = FIGURE_LABELS[key]
        shown.append({"label_en": label_en, "label_fi": label_fi, "value": value})
    return shown


def _blank_row(
    *,
    set_name: str,
    model: str,
    scenario_id: str,
    seed: int,
    question_id: str,
    question: str,
    language: str = "en",
) -> dict[str, Any]:
    return {
        "row_id": make_row_id(set_name, model, scenario_id, seed, question_id),
        "set": set_name,
        "model": model,
        "scenario_id": scenario_id,
        "seed": int(seed),
        "question_id": question_id,
        "question": question,
        "language": language,
        "model_answer": "",
    }


def _sort_key(row: dict[str, Any]) -> tuple[str, str, str, int, str]:
    return (
        str(row.get("set") or ""),
        str(row.get("model") or ""),
        str(row.get("scenario_id") or ""),
        int(row.get("seed") or 0),
        str(row.get("question_id") or ""),
    )


def _finite_number(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        number = float(value)
        if math.isfinite(number):
            return number
    return None


__all__ = [
    "AGREEMENT_THRESHOLD",
    "DECISION_CHANGE_JUDGE",
    "DECISION_WITHHOLD",
    "FIXED_SEEDS",
    "HIDDEN_BEFORE_SUBMIT",
    "MIN_INTERPRETATION_REVIEWS",
    "RANDOM_PER_MODEL",
    "RANDOM_SAMPLE_SEED",
    "STATUS_BELOW",
    "STATUS_PENDING",
    "STATUS_RANKED",
    "STATUS_WITHHELD",
    "agreement_for_rows",
    "agreement_ratio",
    "agreements_by_model",
    "answer_overlays_for_runs",
    "apply_hidden",
    "apply_verdicts",
    "build_catalog",
    "classify_automatic_failure",
    "classify_wrong_language",
    "decision_pending",
    "fixed_case_pairs",
    "project_row",
    "ready_made_scenario_ids",
    "status_from_agreement",
    "strip_hidden_scores",
]
