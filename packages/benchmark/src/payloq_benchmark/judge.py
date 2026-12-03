"""Optional LLM-as-judge for interpretation quality (synthetic data only)."""

from __future__ import annotations

import json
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
