"""The three models compared on each generated dataset, plus the judge.

Work order B: three selected models answer the same data and a fourth, capable
model judges their answers against each other. The three cover the spread the
work order asks for:

* ``small``   – a general model of at most 4 billion parameters,
* ``mid``     – a general model of 5 to 10 billion parameters,
* ``finance`` – a finance-fine-tuned model.

Each slot takes the installed model with the best overall score on the
scorecards. Models without a score yet fall back to a preferred order, then to
any installed model that fits the slot. Sizes come from the model server's own
details (``parameter_size``) and, failing that, from the tag (``qwen2.5:7b``).
Nothing here depends on one particular model being installed.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any

SLOTS: tuple[str, ...] = ("small", "mid", "finance")

SLOT_LABELS: dict[str, tuple[str, str]] = {
    "small": ("Small general model (up to 4B)", "Pieni yleismalli (enintään 4 mrd.)"),
    "mid": ("Mid-size general model (5–10B)", "Keskikokoinen yleismalli (5–10 mrd.)"),
    "finance": ("Finance-tuned model", "Talouteen hienosäädetty malli"),
}

# Tried in this order when no scorecard result picks a slot. Only installed models count.
PREFERRED: dict[str, tuple[str, ...]] = {
    "small": ("qwen2.5:3b", "llama3.2:3b", "phi3:mini", "gemma2:2b"),
    "mid": ("qwen2.5:7b", "llama3.1:8b", "mistral:7b", "gemma2:9b"),
    "finance": (
        "FableForge-AI/nexus-finance:q4_k_m",
        "hf.co/gaianet/FinGPT-MT-Llama-3-8B-LoRA-GGUF:Q4_K_M",
    ),
}

SMALL_MIN_B = 0.9
SMALL_MAX_B = 4.5
MID_MAX_B = 10.5

_FINANCE = re.compile(r"fin(gpt|ance|ancial)|econom|accountant|bloomberg", re.IGNORECASE)
# Models that cannot answer questions (embeddings, rerankers).
_NOT_CHAT = re.compile(r"embed|rerank|\bbge\b|minilm", re.IGNORECASE)
_SIZE_IN_TAG = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?)\s*[bB](?![a-zA-Z])")
# Size words some families use instead of a number.
_SIZE_WORDS = {"mini": 3.8, "small": 7.0, "medium": 14.0, "tiny": 1.1}


def parameters_billion(name: str, parameter_size: str | None = None) -> float | None:
    """Model size in billions, from the server's details or else the tag."""
    for text in (parameter_size or "", name or ""):
        match = _SIZE_IN_TAG.search(text)
        if match:
            return float(match.group(1))
        if text and text.strip().upper().endswith("M"):
            try:
                return float(text.strip()[:-1]) / 1000.0
            except ValueError:
                pass
    low = (name or "").lower()
    for word, size in _SIZE_WORDS.items():
        if re.search(rf"[:\-_]{word}\b", low):
            return size
    return None


def is_finance_tuned(name: str) -> bool:
    return bool(_FINANCE.search(name or ""))


def slot_of(name: str, parameter_size: str | None = None) -> str | None:
    """Which slot a model fits, or None (too big or small, size unknown, or not a chat model)."""
    if _NOT_CHAT.search(name or ""):
        return None
    if is_finance_tuned(name):
        return "finance"
    size = parameters_billion(name, parameter_size)
    if size is None:
        return None
    if size < SMALL_MIN_B:
        return None
    if size <= SMALL_MAX_B:
        return "small"
    if size <= MID_MAX_B:
        return "mid"
    return None


def _installed(models: Iterable[Any]) -> dict[str, str | None]:
    """Installed model name -> parameter_size (None when not reported)."""
    out: dict[str, str | None] = {}
    for item in models:
        if isinstance(item, dict):
            name = str(item.get("name") or "").strip()
            size = item.get("parameter_size")
        else:
            name, size = str(item or "").strip(), None
        if name:
            out[name] = str(size) if size else None
    return out


def _same_model(a: str, b: str) -> bool:
    def norm(tag: str) -> str:
        tag = tag.strip().lower()
        return tag.removesuffix(":latest")

    return norm(a) == norm(b)


def _scores(board_rows: Iterable[dict[str, Any]]) -> dict[str, float]:
    scores: dict[str, float] = {}
    for row in board_rows or []:
        if not isinstance(row, dict) or row.get("excluded_from_ranking"):
            continue
        value = row.get("composite", row.get("composite_score"))
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            scores[str(row.get("model") or "")] = float(value)
    return scores


def choose_lineup(
    installed: Iterable[Any],
    board_rows: Iterable[dict[str, Any]] | None = None,
    *,
    exclude: Iterable[str] = (),
) -> list[dict[str, Any]]:
    """One model per slot (where any fits), with the reason it was chosen.

    ``installed`` is the model server's list (names or ``{"name", "parameter_size"}``).
    ``board_rows`` are scorecard rows with ``model`` and ``composite``.
    ``exclude`` lists models that must not be chosen (for example the judge).
    """
    available = _installed(installed)
    blocked = [str(x) for x in exclude]
    available = {n: s for n, s in available.items() if not any(_same_model(n, b) for b in blocked)}
    scores = _scores(board_rows or [])
    lineup: list[dict[str, Any]] = []
    used: set[str] = set()
    for slot in SLOTS:
        fits = [n for n, s in available.items() if n not in used and slot_of(n, s) == slot]
        if not fits:
            continue
        scored = [(scores[k], n) for n in fits for k in scores if _same_model(k, n)]
        if scored:
            score, name = max(scored, key=lambda item: (item[0], item[1]))
            reason = ("best scorecard result", "paras tulos tulostaululla")
        else:
            score = None
            name = next(
                (n for pref in PREFERRED[slot] for n in fits if _same_model(n, pref)),
                min(fits),
            )
            reason = (
                "no scorecard result yet; preferred default",
                "ei vielä tulosta; oletusvalinta",
            )
        used.add(name)
        en, fi = SLOT_LABELS[slot]
        lineup.append(
            {
                "slot": slot,
                "slot_label_en": en,
                "slot_label_fi": fi,
                "model": name,
                "parameters_billion": parameters_billion(name, available.get(name)),
                "score": score,
                "reason_en": reason[0],
                "reason_fi": reason[1],
            }
        )
    return lineup
