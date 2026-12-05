"""Optional LLM-as-judge for interpretation quality (synthetic data only)."""

from __future__ import annotations

import json
import re
from typing import Any

from payloq_llm.adapters import LlmAdapter

from payloq_benchmark.graders import (
    GradeDetail,
    _grounding_score,
    extract_first_number,
    parse_unified_number,
)

# Axis cap when the answer cites a figure that is not in the pack. Do not change.
JUDGE_AXIS_CAP = 0.4


# Static instructions. Figures, the question, and the answer are attached later.
DEFAULT_JUDGE_INSTRUCTIONS = (
    "You are scoring a virtual-accountant answer on synthetic PayLoq figures.\n"
    "Score ONLY these axes from 0.0 to 1.0:\n"
    "- factual: uses numbers present in Figures JSON AND names the real cash driver\n"
    "- understandable: clear short language (FI or EN)\n"
    "- no_invented_causes: does not invent unsupported external causes\n"
    "If the answer cites MoM revenue / a number not in Figures / a side effect "
    "while purchase outflows or open-invoice weeks dominate the cash move, "
    "score factual and no_invented_causes at most 0.4.\n"
    "Return ONLY JSON: "
    '{"factual":0-1,"understandable":0-1,"no_invented_causes":0-1,'
    '"overall":0-1,"notes":"..."}'
)

# Short OpenRouter catalog. None of these tags are race candidates.
JUDGE_CATALOG: tuple[dict[str, str], ...] = (
    {
        "name": "claude-sonnet-5-5",
        "label": "Claude Sonnet 5.5",
        "wire_model": "anthropic/claude-sonnet-5.5",
    },
    {
        "name": "claude-opus-4-5",
        "label": "Claude Opus 4.5",
        "wire_model": "anthropic/claude-opus-4.5",
    },
    {
        "name": "gemini-2.5-pro",
        "label": "Gemini 2.5 Pro",
        "wire_model": "google/gemini-2.5-pro",
    },
    {
        "name": "gpt-4.1",
        "label": "GPT-4.1",
        "wire_model": "openai/gpt-4.1",
    },
)


def judge_catalog() -> list[dict[str, str]]:
    return [dict(item) for item in JUDGE_CATALOG]


def judge_ids() -> set[str]:
    found: set[str] = set()
    for item in JUDGE_CATALOG:
        found.add(item["name"])
        found.add(item["label"])
        found.add(item["wire_model"])
    return found


def resolve_judge(token: str | None) -> dict[str, str]:
    """Catalog entry for a name, label, or OpenRouter slug. Default is Sonnet."""
    wanted = (token or "").strip()
    if not wanted:
        return dict(JUDGE_CATALOG[0])
    for item in JUDGE_CATALOG:
        if wanted in {item["name"], item["label"], item["wire_model"]}:
            return dict(item)
    raise ValueError("Unknown judge model.")


def judge_prompt(
    *,
    question: str,
    answer: str,
    pack_summary: dict[str, Any],
    instructions: str | None = None,
) -> str:
    prefix = (instructions or "").strip() or DEFAULT_JUDGE_INSTRUCTIONS
    return (
        f"{prefix}\n\n"
        f"Figures JSON:\n{json.dumps(pack_summary, ensure_ascii=False)}\n\n"
        f"Question:\n{question}\n\n"
        f"Answer to score:\n{answer}\n"
    )


def cap_axes_for_ungrounded_figure(
    answer: str,
    pack_summary: dict[str, Any],
    axes: dict[str, Any],
) -> tuple[dict[str, Any], bool]:
    """Cap factual and no_invented_causes at 0.4 when a cited figure is not in the pack.

    The cap value is ``JUDGE_AXIS_CAP``. This function does not change it.
    """
    _score, ungrounded = _grounding_score(answer or "", pack_summary or {})
    capped = dict(axes)
    if not ungrounded:
        return capped, False
    for axis in ("factual", "no_invented_causes"):
        if axis not in capped or capped[axis] is None:
            continue
        try:
            capped[axis] = min(float(capped[axis]), JUDGE_AXIS_CAP)
        except (TypeError, ValueError):
            continue
    return capped, True


def judge_call_failed(detail: GradeDetail) -> bool:
    """True when the judge returned nothing usable and must leave the average."""
    return bool((detail.per_field or {}).get("failed"))


def parse_judge_response(text: str) -> GradeDetail:
    """Best-effort parse of judge JSON. Empty or unreadable scores are 0."""
    if not (text or "").strip():
        return GradeDetail(
            score=0.0,
            notes="judge empty",
            per_field={"failed": 1.0},
        )
    data: dict[str, Any] = {}
    try:
        from payloq_llm.parse import extract_json_object

        data = extract_json_object(text)
    except Exception:  # noqa: BLE001
        overall = extract_first_number(text)
        if overall is None:
            return GradeDetail(
                score=0.0,
                notes="judge failed",
                per_field={"failed": 1.0},
            )
        return GradeDetail(
            score=max(0.0, min(1.0, overall)),
            notes="judge parse fallback",
        )

    score_keys = ("factual", "understandable", "no_invented_causes", "overall")
    if not any(key in data and data.get(key) not in (None, "") for key in score_keys):
        return GradeDetail(
            score=0.0,
            notes="judge empty",
            per_field={"failed": 1.0},
        )

    def _clip(key: str, default: float = 0.0) -> float:
        raw = data.get(key, default)
        if isinstance(raw, str):
            parsed = parse_unified_number(raw)
            raw = default if parsed is None else parsed
        try:
            return max(0.0, min(1.0, float(raw)))
        except (TypeError, ValueError):
            return default

    per = {
        "factual": _clip("factual"),
        "understandable": _clip("understandable"),
        "no_invented_causes": _clip("no_invented_causes"),
    }
    if "overall" in data:
        overall = _clip("overall")
    else:
        overall = sum(per.values()) / 3.0
    notes = str(data.get("notes") or "llm-judge")
    return GradeDetail(score=round(overall, 4), notes=notes, per_field=per)


def run_llm_judge(
    adapter: LlmAdapter,
    *,
    question: str,
    answer: str,
    pack_summary: dict[str, Any],
    instructions: str | None = None,
) -> GradeDetail:
    """Call an adapter as judge. Prefer adapters that can return free text."""
    prompt = judge_prompt(
        question=question,
        answer=answer,
        pack_summary=pack_summary,
        instructions=instructions,
    )
    # Prefer dedicated chat if present; else interpret_figures with empty summary nudge.
    if hasattr(adapter, "chat"):
        raw = adapter.chat(prompt, json_mode=True)  # type: ignore[attr-defined]
    else:
        raw = adapter.interpret_figures(prompt, {"judge_mode": True, **pack_summary})
    return parse_judge_response(raw)


# --- Side-by-side judging (work order B: a fourth model judges the three answers
# against each other). The judge sees the answers without model names, in a fixed
# order, together with what code already checked, so it can focus on how well each
# one interprets the figures.

SIDE_BY_SIDE_INSTRUCTIONS = (
    "You are comparing virtual-accountant answers to the same question about the same "
    "synthetic PayLoq figures. The answers are labelled with letters; you do not know "
    "which model wrote which.\n"
    "Code has already checked the figures; its findings are listed under each answer. "
    "Do not re-check arithmetic. Judge interpretation quality only:\n"
    "- factual: says what the figures show and names the real cash driver\n"
    "- understandable: clear, short, plain language a business owner follows\n"
    "- no_invented_causes: no causes or events the figures do not support\n"
    "Score each axis from 0.0 to 1.0 for every answer, then rank all answers from best "
    "to worst. Compare them with each other: a clearly better answer must score higher.\n"
    "In notes and reason, refer to answers as 'Answer A', 'Answer B' and so on.\n"
    "Return ONLY JSON: "
    '{"answers": {"A": {"factual": 0-1, "understandable": 0-1, '
    '"no_invented_causes": 0-1, "notes": "..."}, ...}, '
    '"ranking": ["A", "B", ...], "reason": "one or two sentences"}'
)

_AXES = ("factual", "understandable", "no_invented_causes")


def side_by_side_prompt(
    *,
    question: str,
    answers: list[tuple[str, str, list[str]]],
    pack_summary: dict[str, Any],
    instructions: str | None = None,
) -> str:
    """``answers`` holds (letter, answer text, code findings) in the order shown."""
    prefix = (instructions or "").strip() or SIDE_BY_SIDE_INSTRUCTIONS
    blocks = []
    for letter, text, findings in answers:
        checks = "\n".join(f"  - {line}" for line in findings) or "  - no problems found"
        blocks.append(f"Answer {letter}:\n{text.strip() or '(empty)'}\nCode checks:\n{checks}")
    return (
        f"{prefix}\n\n"
        f"Figures JSON:\n{json.dumps(pack_summary, ensure_ascii=False)}\n\n"
        f"Question:\n{question}\n\n" + "\n\n".join(blocks) + "\n"
    )


def parse_side_by_side(text: str, letters: list[str]) -> dict[str, Any] | None:
    """Scores and ranking per letter, or None when the reply is unusable."""
    try:
        from payloq_llm.parse import extract_json_object

        data = extract_json_object(text or "")
    except Exception:  # noqa: BLE001
        return None
    raw_answers = data.get("answers") if isinstance(data, dict) else None
    if not isinstance(raw_answers, dict):
        return None

    def _clip(value: Any) -> float | None:
        if isinstance(value, str):
            value = parse_unified_number(value)
        try:
            return max(0.0, min(1.0, float(value)))
        except (TypeError, ValueError):
            return None

    scores: dict[str, dict[str, Any]] = {}
    for letter in letters:
        item = raw_answers.get(letter) or raw_answers.get(letter.lower())
        if not isinstance(item, dict):
            continue
        axes = {axis: _clip(item.get(axis)) for axis in _AXES}
        if any(value is None for value in axes.values()):
            continue
        scores[letter] = {"axes": axes, "notes": str(item.get("notes") or "")}
    if not scores:
        return None
    ranking = [
        str(x).strip().upper()
        for x in (data.get("ranking") or [])
        if str(x).strip().upper() in scores
    ]
    # Letters the judge scored but left out of its ranking go last, by score.
    rest = sorted(
        (letter for letter in scores if letter not in ranking),
        key=lambda letter: -sum(scores[letter]["axes"].values()),
    )
    seen: list[str] = []
    for letter in [*ranking, *rest]:
        if letter not in seen:
            seen.append(letter)
    return {"scores": scores, "ranking": seen, "reason": str(data.get("reason") or "")}


def _name_answers(text: str, by_letter: dict[str, str]) -> str:
    """Replace 'Answer B' (and a bare 'B') with the model's name, for people reading it."""
    if not text:
        return text

    def word(match: re.Match[str]) -> str:
        return by_letter.get(match.group(1), match.group(0))

    text = re.sub(r"\b(?:[Aa]nswers?|[Vv]astaus|[Vv]astauksen)\s+([A-Z])\b", word, text)
    letters = "".join(sorted(letter for letter in by_letter if letter != "A"))
    if letters:
        text = re.sub(rf"(?<![\w'’-])([{letters}])(?![\w'’-])", word, text)
    return text


def run_side_by_side_judge(
    adapter: LlmAdapter,
    *,
    question: str,
    answers: dict[str, str],
    findings: dict[str, list[str]],
    pack_summary: dict[str, Any],
    instructions: str | None = None,
) -> dict[str, Any]:
    """Judge all answers in one call and map the letters back to model names.

    Returns ``{"status": "ok" | "failed", "ranking": [model, ...],
    "scores": {model: {"score", "axes", "notes", "capped"}}, "reason", "letters"}``.
    Code caps ``factual`` and ``no_invented_causes`` at ``JUDGE_AXIS_CAP`` for an
    answer that cites a figure not in the pack, whatever the judge says.
    """
    models = list(answers)
    letters = [chr(ord("A") + i) for i in range(len(models))]
    by_letter = dict(zip(letters, models, strict=True))
    prompt = side_by_side_prompt(
        question=question,
        answers=[
            (letter, answers[model], findings.get(model, []))
            for letter, model in by_letter.items()
        ],
        pack_summary=pack_summary,
        instructions=instructions,
    )
    try:
        if hasattr(adapter, "chat"):
            raw = adapter.chat(prompt, json_mode=True)  # type: ignore[attr-defined]
        else:
            raw = adapter.interpret_figures(prompt, {"judge_mode": True, **pack_summary})
    except Exception as exc:  # noqa: BLE001
        return {"status": "failed", "reason": f"judge call failed: {exc}", "ranking": [], "scores": {}}
    parsed = parse_side_by_side(raw, letters)
    if parsed is None:
        return {"status": "failed", "reason": "judge reply could not be read", "ranking": [], "scores": {}}
    scores: dict[str, dict[str, Any]] = {}
    for letter, item in parsed["scores"].items():
        model = by_letter[letter]
        axes, capped = cap_axes_for_ungrounded_figure(answers[model], pack_summary, item["axes"])
        scores[model] = {
            "score": round(sum(axes.values()) / len(axes), 4),
            "axes": axes,
            "notes": _name_answers(item["notes"], by_letter),
            "capped": capped,
            "letter": letter,
        }
    ranking = [by_letter[letter] for letter in parsed["ranking"]]
    # Order by the judge's scores after the code caps; the judge's own order breaks ties.
    judge_order = {model: position for position, model in enumerate(ranking)}
    ranking = sorted(ranking, key=lambda model: (-scores[model]["score"], judge_order[model]))
    return {
        "status": "ok",
        "ranking": ranking,
        "scores": scores,
        "reason": _name_answers(parsed["reason"], by_letter),
        "letters": {letter: model for letter, model in by_letter.items()},
    }
