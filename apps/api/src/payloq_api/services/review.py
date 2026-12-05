"""Human spot check on samples (work order: evaluation method).

Two kinds of sample, both picked by code so anyone can repeat them:

* **Generated data** – a few items from the generated packs (one month's
  statements, some open invoices, the cash forecast, the balance history).
  A person marks each "looks credible", "does not look credible" or "not sure".
* **Model answers** – a few explanations from the latest benchmark, without any
  scores. A person rates them on the judge's three points (factual,
  understandable, no invented causes). After rating, the judge's and code's
  scores are shown, and agreement between the person and the judge is counted.

The results are research findings for the report. They do not gate anything.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from statistics import mean
from typing import Any

from payloq_benchmark.spotcheck_review import ready_made_scenario_ids
from payloq_generator.engine import generate_pack, load_input
from payloq_schemas.models import (
    CashAndInvoices,
    GeneratorInput,
    MonthlyReports,
    ScenarioPack,
)

from payloq_api.services.benchmark import load_answers

SAMPLE_SEED = "payloq-review-1"
ANSWERS_PER_MODEL = 3
RECENT_RUNS = 5
DATA_VERDICTS = ("credible", "not_credible", "unsure")
AXES = ("factual", "understandable", "no_invented_causes")
RATING_VALUES = {"yes": 1.0, "partly": 0.5, "no": 0.0}
# A rating or a judge score at or above this counts as a good answer when the
# person and the judge are compared.
GOOD_ANSWER = 0.5


class ReviewError(ValueError):
    pass


def state_path(artifact_dir: Path) -> Path:
    return Path(artifact_dir) / "scorecards" / "review_state.json"


def _order(card_id: str) -> str:
    return hashlib.sha256(f"{SAMPLE_SEED}|{card_id}".encode()).hexdigest()


def _load_state(artifact_dir: Path) -> dict[str, Any]:
    path = state_path(artifact_dir)
    if not path.is_file():
        return {"answers": {}, "data": {}}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"answers": {}, "data": {}}
    if not isinstance(raw, dict):
        return {"answers": {}, "data": {}}
    raw.setdefault("answers", {})
    raw.setdefault("data", {})
    return raw


def _save_state(artifact_dir: Path, state: dict[str, Any]) -> None:
    path = state_path(artifact_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


# ---------------------------------------------------------------- answers


def answer_id(row: dict[str, Any]) -> str:
    return (
        f"a|{row.get('model')}|{row.get('scenario_id')}|{row.get('seed')}|{row.get('language')}"
    )


def sample_answers(
    answers: dict[str, Any], per_model: int = ANSWERS_PER_MODEL
) -> list[dict[str, Any]]:
    """A few finished answers per model, spread over different scenarios."""
    rows = [
        row
        for row in answers.get("rows") or []
        if row.get("status") == "ok" and str(row.get("interpretation_answer") or "").strip()
    ]
    picked: list[dict[str, Any]] = []
    for model in sorted({str(row.get("model")) for row in rows}):
        mine = sorted(
            (r for r in rows if r.get("model") == model), key=lambda r: _order(answer_id(r))
        )
        chosen: list[dict[str, Any]] = []
        seen: set[str] = set()
        for row in mine:  # one per scenario first
            if row.get("scenario_id") not in seen:
                chosen.append(row)
                seen.add(str(row.get("scenario_id")))
            if len(chosen) == per_model:
                break
        for row in mine:  # then fill up
            if len(chosen) == per_model:
                break
            if row not in chosen:
                chosen.append(row)
        picked.extend(chosen)
    return picked


def _answer_card(row: dict[str, Any], review: dict[str, Any] | None) -> dict[str, Any]:
    card = {
        "id": answer_id(row),
        "model": row.get("model"),
        "scenario_id": row.get("scenario_id"),
        "seed": row.get("seed"),
        "language": row.get("language"),
        "question": row.get("question"),
        "answer": row.get("interpretation_answer"),
        "withheld": bool(row.get("answer_rejected")),
        "reviewed": review is not None,
    }
    if review is not None:
        # Scores are shown only after the person has rated, so they do not lead.
        card["review"] = review
        card["judge_score"] = row.get("judge_score")
        card["judge_notes"] = row.get("judge_notes")
        card["code_score"] = row.get("interpretation_code_score")
        card["score_rationale"] = row.get("score_rationale")
    return card


def human_score(review: dict[str, Any]) -> float | None:
    values = [RATING_VALUES.get(str((review.get("ratings") or {}).get(axis))) for axis in AXES]
    numbers = [v for v in values if v is not None]
    return round(mean(numbers), 4) if numbers else None


# ---------------------------------------------------------------- generated data


def _run_packs(artifact_dir: Path, limit: int = RECENT_RUNS) -> list[tuple[str, ScenarioPack]]:
    """The most recent generated runs that have their files on disk."""
    found: list[tuple[float, str, Path]] = []
    for path in Path(artifact_dir).glob("run_*"):
        files = [
            path / name for name in ("input.json", "monthly_reports.json", "cash_and_invoices.json")
        ]
        if all(f.is_file() for f in files):
            found.append((files[1].stat().st_mtime, path.name, path))
    packs: list[tuple[str, ScenarioPack]] = []
    for _mtime, name, path in sorted(found, reverse=True)[:limit]:
        try:
            pack = ScenarioPack(
                input=GeneratorInput.model_validate_json((path / "input.json").read_text("utf-8")),
                monthly_reports=MonthlyReports.model_validate_json(
                    (path / "monthly_reports.json").read_text("utf-8")
                ),
                cash_and_invoices=CashAndInvoices.model_validate_json(
                    (path / "cash_and_invoices.json").read_text("utf-8")
                ),
            )
        except Exception:  # noqa: BLE001, S112 - a run folder with missing or old files is skipped
            continue
        packs.append((name.replace("_", " "), pack))
    return packs


def _ready_made_packs(repo_root: Path) -> list[tuple[str, ScenarioPack]]:
    packs: list[tuple[str, ScenarioPack]] = []
    for scenario_id in ready_made_scenario_ids(Path(repo_root)):
        inp = load_input(Path(repo_root) / "scenarios" / scenario_id / "input.json")
        packs.append((scenario_id, generate_pack(inp, seed=42)))
    return packs


def _round(value: Any) -> Any:
    return round(float(value), 2) if isinstance(value, (int, float)) else value


def data_items(source: str, pack: ScenarioPack) -> list[dict[str, Any]]:
    """Four items a person can judge at a glance, chosen by code from one pack."""
    months = pack.monthly_reports.months
    cash = pack.cash_and_invoices
    pick = int(_order(f"{source}|month")[:8], 16) % len(months)
    month = months[pick]
    description = pack.input.scenario_description
    context = {
        "description_en": description.en,
        "description_fi": description.fi,
        "industry": pack.input.options.industry,
        "company_size": pack.input.options.company_size,
    }
    invoices = sorted(cash.open_invoices, key=lambda inv: _order(f"{source}|{inv.id}"))[:4]
    return [
        {
            "id": f"d|{source}|month",
            "source": source,
            "kind": "month",
            "context": context,
            "content": {
                "month": month.month,
                "income_statement": {
                    k: _round(v) for k, v in month.income_statement.model_dump().items()
                },
                "balance_sheet": json.loads(
                    json.dumps(month.balance_sheet.model_dump(), default=str)
                ),
            },
        },
        {
            "id": f"d|{source}|invoices",
            "source": source,
            "kind": "invoices",
            "context": context,
            "content": [json.loads(json.dumps(inv.model_dump(), default=str)) for inv in invoices],
        },
        {
            "id": f"d|{source}|projection",
            "source": source,
            "kind": "projection",
            "context": context,
            "content": [
                {
                    "week": w.week,
                    "week_end": w.week_end,
                    "money_in": _round(w.sales_inflow),
                    "money_out": _round(w.purchase_outflow),
                    "projected_balance": _round(w.projected_balance),
                }
                for w in cash.projection_from_open_invoices
            ],
        },
        {
            "id": f"d|{source}|history",
            "source": source,
            "kind": "history",
            "context": context,
            "content": [
                {"week": p.week, "date": str(p.date), "balance": _round(p.balance)}
                for p in cash.balance_history[-12:]
            ],
        },
    ]


# ---------------------------------------------------------------- payload


def review_payload(artifact_dir: Path, repo_root: Path) -> dict[str, Any]:
    state = _load_state(artifact_dir)
    answers = load_answers(artifact_dir)
    answer_cards = [
        _answer_card(row, state["answers"].get(answer_id(row))) for row in sample_answers(answers)
    ]
    data_cards: list[dict[str, Any]] = []
    for source, pack in [*_ready_made_packs(repo_root), *_run_packs(artifact_dir)]:
        for item in data_items(source, pack):
            item["review"] = state["data"].get(item["id"])
            data_cards.append(item)
    return {
        "answers": answer_cards,
        "data": data_cards,
        "summary": review_summary(state, answers),
        "benchmark_finished_at": answers.get("finished_at"),
    }


def save_answer_review(
    artifact_dir: Path,
    *,
    card_id: str,
    reviewer: str,
    ratings: dict[str, str],
    note: str = "",
) -> dict[str, Any]:
    clean = {axis: str(ratings.get(axis) or "") for axis in AXES}
    if any(value not in RATING_VALUES for value in clean.values()):
        raise ReviewError("Rate all three points: yes, partly or no.")
    valid = {answer_id(row) for row in sample_answers(load_answers(artifact_dir))}
    if card_id not in valid:
        raise ReviewError("This answer is not in the current sample.")
    state = _load_state(artifact_dir)
    state["answers"][card_id] = {
        "ratings": clean,
        "note": note.strip()[:1000],
        "reviewer": reviewer,
        "at": _now(),
    }
    _save_state(artifact_dir, state)
    return state["answers"][card_id]


def save_data_review(
    artifact_dir: Path,
    *,
    card_id: str,
    reviewer: str,
    verdict: str,
    note: str = "",
) -> dict[str, Any]:
    if verdict not in DATA_VERDICTS:
        raise ReviewError("Choose credible, not credible or not sure.")
    if not card_id.startswith("d|"):
        raise ReviewError("Unknown item.")
    state = _load_state(artifact_dir)
    state["data"][card_id] = {
        "verdict": verdict,
        "note": note.strip()[:1000],
        "reviewer": reviewer,
        "at": _now(),
    }
    _save_state(artifact_dir, state)
    return state["data"][card_id]


def review_summary(state: dict[str, Any], answers: dict[str, Any]) -> dict[str, Any]:
    """What the spot checks found, for the page and the report."""
    by_id = {answer_id(row): row for row in answers.get("rows") or []}
    per_model: dict[str, dict[str, Any]] = {}
    pairs: list[tuple[bool, bool]] = []
    for card_id, review in (state.get("answers") or {}).items():
        row = by_id.get(card_id)
        if row is None:
            continue  # from an older benchmark
        score = human_score(review)
        model = str(row.get("model"))
        entry = per_model.setdefault(model, {"model": model, "reviewed": 0, "human_scores": []})
        entry["reviewed"] += 1
        if score is not None:
            entry["human_scores"].append(score)
        judge = row.get("judge_score")
        if score is not None and isinstance(judge, (int, float)):
            pairs.append((score >= GOOD_ANSWER, float(judge) >= GOOD_ANSWER))
            entry.setdefault("pairs", []).append(
                (score >= GOOD_ANSWER, float(judge) >= GOOD_ANSWER)
            )
    models = []
    for entry in per_model.values():
        scores = entry.pop("human_scores")
        model_pairs = entry.pop("pairs", [])
        entry["human_score"] = round(mean(scores), 4) if scores else None
        entry["agreement_with_judge"] = (
            round(sum(a == b for a, b in model_pairs) / len(model_pairs), 4)
            if model_pairs
            else None
        )
        models.append(entry)
    verdicts = [str(item.get("verdict")) for item in (state.get("data") or {}).values()]
    by_kind: dict[str, dict[str, int]] = {}
    for card_id, item in (state.get("data") or {}).items():
        kind = card_id.rsplit("|", 1)[-1]
        counts = by_kind.setdefault(kind, dict.fromkeys(DATA_VERDICTS, 0))
        counts[str(item.get("verdict"))] = counts.get(str(item.get("verdict")), 0) + 1
    rated = [v for v in verdicts if v in {"credible", "not_credible"}]
    return {
        "answers_reviewed": sum(entry["reviewed"] for entry in models),
        "agreement_with_judge": (
            round(sum(a == b for a, b in pairs) / len(pairs), 4) if pairs else None
        ),
        "agreement_pairs": len(pairs),
        "models": sorted(models, key=lambda e: e["model"]),
        "data_reviewed": len(verdicts),
        "data_credible_share": (
            round(sum(v == "credible" for v in rated) / len(rated), 4) if rated else None
        ),
        "data_by_kind": by_kind,
        "data_notes": [
            {"id": card_id, "verdict": item.get("verdict"), "note": item.get("note")}
            for card_id, item in (state.get("data") or {}).items()
            if item.get("note")
        ],
    }
