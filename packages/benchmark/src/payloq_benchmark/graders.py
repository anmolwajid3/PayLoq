"""Code graders: parameters vs key, numeric reading / MoM, interpretation rubric."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any


# One number token: FI comma decimals, EN period decimals, and grouped thousands.
_UNIFIED_NUMBER_RE = re.compile(
    r"[-+]?(?:"
    r"\d{1,3}(?:[ \u00a0]\d{3})+(?:[.,]\d+)?"
    r"|\d{1,3}(?:\.\d{3})+(?:,\d+)?"
    r"|\d{1,3}(?:,\d{3})+(?:\.\d+)?"
    r"|\d+[.,]\d+"
    r"|\d+"
    r")"
)

# Relative tolerance bands for parameter scoring (score decays to 0 beyond ~10× tol).
PARAM_NUMERIC_KEYS = [
    "monthly_revenue_start_eur",
    "monthly_revenue_growth",
    "days_sales_outstanding",
    "days_payables_outstanding",
    "target_cash_at_end_eur",
    "special_investment_eur",
]
COST_SHARE_KEYS = ["materials", "services", "personnel", "other"]

# Heuristic phrases that suggest invented causes (not supported by figures alone).
# Use stems so Finnish inflections (konkurssissa, petoksen, …) still match.
INVENTED_CAUSE_PATTERNS = [
    r"\bfraud\b",
    r"\bpetok",  # petos / petoksen / …
    r"\bpetos\b",
    r"\bbankruptcy\b",
    r"\bkonkurss",  # konkurssi / konkurssissa
    r"\bcustomer(?:s)? (?:left|leaving|churn)\b",
    r"\basiakka(?:at|iden|ita)?\s+(?:lähti|lähtivät|kadon)",
    r"\bbank (?:froze|freeze|blocked)\b",
    r"\bpankki (?:jäädytti|sulki|jäädyt)",
    r"\bembezzl",
    r"\bveropetos\b",
    r"\bunion strike\b",
    r"\blakko\b",
    r"\bcovid\b",
    r"\bpandemic\b",
    r"\bhack(?:ed|er|ing)?\b",
    r"\bhakker",
    r"\binsurance\s+payout\b",
    r"\bvakuutuskorvaus\b",
]

# Claims that cash / projection is already (or always) negative.
_CASH_ALREADY_NEGATIVE = re.compile(
    r"(?:"
    r"kassa\s+(?:on\s+)?(?:jo\s+)?negatiiv|"
    r"kassa\s+menee\s+negatiiviseksi\s+joka|"
    r"negatiivinen\s+joka\s+viikko|"
    r"cash\s+(?:is\s+)?(?:already\s+)?negativ|"
    r"cash\s+(?:goes|went)\s+negative\s+(?:every|each|all)|"
    r"always\s+negative"
    r")",
    re.I,
)
_CASH_NEVER_NEGATIVE = re.compile(
    r"(?:"
    r"ei\s+mene\s+negatiiv|"
    r"ei\s+negatiiv|"
    r"stays?\s+non[- ]?negative|"
    r"does\s+not\s+go\s+negative|"
    r"never\s+goes\s+negative|"
    r"projection\s+stays\s+non[- ]?negative"
    r")",
    re.I,
)
_PROJECTION_WEEK_CLAIM = re.compile(
    r"(?:viikolla|viikko|week)\s*(\d{1,2})",
    re.I,
)

# Money-like literals in free text must match pack figures (grounding).
_MONEY_NUMBER_RE = re.compile(
    r"(-?\d{1,3}(?:[ \u00a0]\d{3})+(?:[.,]\d+)?|-?\d+[.,]\d+|-?\d{3,})"
)

_DATE_RE = re.compile(
    r"\b(?:19|20)\d{2}-\d{1,2}(?:-\d{1,2})?\b"  # 2026-11-21, 2026-11
    r"|\b\d{1,2}\.\d{1,2}\.(?:19|20)\d{2}\b"  # 21.11.2026
    r"|\b\d{1,2}/\d{1,2}/(?:19|20)\d{2}\b"  # 11/21/2026
    # A bare year: not part of a longer number and not followed by a currency.
    r"|(?<![\d.,€$-])(?<!\d[ \u00a0])(?:19|20)\d{2}(?![\d]|[.,]\d|\s?(?:€|eur|euro))",
    re.IGNORECASE,
)

# Stub reading/interpretation can score 1.0 by echoing pack_summary — that only
# proves harness wiring, not model understanding (see docs/evaluation.md).
STUB_PERFECT_SCORE_MEANS_WIRING_ONLY = True


@dataclass
class GradeDetail:
    score: float  # 0..1
    notes: str = ""
    per_field: dict[str, float] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def parse_unified_number(raw: str | None) -> float | None:
    """Parse FI and EN decimals as the same value.

    ``1,5`` and ``1.5`` match. ``1.234,56`` and ``1,234.56`` match.
    ``210.000`` is grouped thousands (210000). An empty token is not a number.
    """
    if raw is None:
        return None
    token = str(raw).strip().replace("\u00a0", "").replace(" ", "")
    if not token:
        return None
    sign = 1.0
    if token[0] in "+-":
        sign = -1.0 if token[0] == "-" else 1.0
        token = token[1:]
    if not token or re.fullmatch(r"\d+(?:[.,]\d+)*", token) is None:
        return None
    if "," in token and "." in token:
        if token.rfind(",") > token.rfind("."):
            token = token.replace(".", "").replace(",", ".")
        else:
            token = token.replace(",", "")
    elif "," in token:
        parts = token.split(",")
        if len(parts) > 1 and all(len(part) == 3 for part in parts[1:]):
            token = "".join(parts)
        else:
            token = token.replace(",", ".")
    elif token.count(".") > 1 or (
        token.count(".") == 1
        and len(token.split(".")[1]) == 3
        and token.split(".")[0] not in {"", "0"}
    ):
        parts = token.split(".")
        if all(len(part) == 3 for part in parts[1:]):
            token = "".join(parts)
    try:
        return sign * float(token)
    except ValueError:
        return None


NO_STATED_FIELDS = "no stated fields to score"


def parameter_score_or_none(grade: GradeDetail) -> float | None:
    """The parameter score, or None when the description stated no figures to check.

    A description without stated figures gives the model nothing to read back, so
    the result is "not scored" rather than 0 and is left out of the overall score.
    """
    if grade.notes == NO_STATED_FIELDS:
        return None
    return coerce_score(grade.score)


def fi_applicable(grade: GradeDetail) -> bool:
    """False when the prompt was not Finnish, so the Finnish quality band does not apply."""
    return float((grade.per_field or {}).get("applicable", 1.0)) > 0.0


def coerce_score(value: Any) -> float:
    """Empty, failed, or unreadable scores are 0. Readable scores stay in 0..1."""
    if isinstance(value, str):
        text = value.strip().lower()
        if text in {"", "failed", "error", "none", "null", "timeout", "nan"}:
            return 0.0
        value = parse_unified_number(value)
    if value is None or isinstance(value, bool):
        return 0.0
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    if number != number or number in {float("inf"), float("-inf")}:
        return 0.0
    return max(0.0, min(1.0, number))


def fields_stated_in_description(description: str | None) -> set[str] | None:
    """Score-field names the description states.

    ``None`` means the caller did not pass a description, so older fixtures
    still score every key present in the answer key.
    """
    if description is None:
        return None
    from payloq_llm.nl_stated import extract_stated_params_from_nl

    parsed = extract_stated_params_from_nl(description)
    sources = parsed.get("field_sources") or {}
    return {str(name) for name, source in sources.items() if source == "stated"}


def _field_is_scored(name: str, stated: set[str] | None) -> bool:
    if stated is None:
        return True
    if name.startswith("cost_shares."):
        return "cost_shares_of_revenue" in stated
    return name in stated


def _as_float(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        return parse_unified_number(value)
    return None


def _rel_score(predicted: float, truth: float, *, tol: float) -> float:
    denom = max(abs(truth), 1e-6)
    err = abs(predicted - truth) / denom
    # Full credit within tol; linear decay to 0 at ~10× tol
    return max(0.0, min(1.0, 1.0 - err / max(tol * 10, 1e-6)))


def grade_parameters(
    predicted: dict[str, Any],
    key: dict[str, Any],
    *,
    tol: float = 0.05,
    description: str | None = None,
) -> GradeDetail:
    """Relative-error grader for numeric parameters (0..1).

    A field is scored only when ``description`` states it. Empty or unreadable
    values on a scored field are 0.
    """
    stated = fields_stated_in_description(description)
    per_field: dict[str, float] = {}
    scores: list[float] = []

    for k in PARAM_NUMERIC_KEYS:
        if not _field_is_scored(k, stated) or k not in key:
            continue
        if k not in predicted or predicted.get(k) in (None, ""):
            if stated is None and k not in predicted:
                continue
            per_field[k] = 0.0
            scores.append(0.0)
            continue
        p = _as_float(predicted.get(k))
        t = _as_float(key.get(k))
        if p is None or t is None:
            per_field[k] = 0.0
            scores.append(0.0)
            continue
        # Growth rates near zero: use absolute band
        if k == "monthly_revenue_growth":
            abs_err = abs(p - t)
            s = max(0.0, min(1.0, 1.0 - abs_err / max(tol, 1e-6)))
        else:
            s = _rel_score(p, t, tol=tol)
        per_field[k] = round(s, 4)
        scores.append(s)

    pred_shares = predicted.get("cost_shares_of_revenue") or {}
    key_shares = key.get("cost_shares_of_revenue") or {}
    if _field_is_scored("cost_shares_of_revenue", stated) and isinstance(key_shares, dict):
        if not isinstance(pred_shares, dict):
            pred_shares = {}
        for k in COST_SHARE_KEYS:
            if k not in key_shares:
                continue
            name = f"cost_shares.{k}"
            if k not in pred_shares or pred_shares.get(k) in (None, ""):
                if stated is None:
                    continue
                per_field[name] = 0.0
                scores.append(0.0)
                continue
            p = _as_float(pred_shares.get(k))
            t = _as_float(key_shares.get(k))
            if p is None or t is None:
                per_field[name] = 0.0
                scores.append(0.0)
                continue
            s = _rel_score(p, t, tol=tol)
            per_field[name] = round(s, 4)
            scores.append(s)

    if _field_is_scored("partly_fixed_costs", stated) and "partly_fixed_costs" in key:
        if "partly_fixed_costs" not in predicted:
            if stated is not None:
                per_field["partly_fixed_costs"] = 0.0
                scores.append(0.0)
        else:
            s = (
                1.0
                if bool(predicted["partly_fixed_costs"]) == bool(key["partly_fixed_costs"])
                else 0.0
            )
            per_field["partly_fixed_costs"] = s
            scores.append(s)

    overall = sum(scores) / len(scores) if scores else 0.0
    if stated is not None and not scores:
        notes = NO_STATED_FIELDS
    elif stated is not None:
        notes = f"{len(scores)} stated fields graded (tol={tol})"
    else:
        notes = f"{len(scores)} fields graded (tol={tol})"
    return GradeDetail(
        score=round(overall, 4),
        notes=notes,
        per_field=per_field,
    )


def grade_parameters_binary(
    predicted: dict[str, Any],
    key: dict[str, Any],
    *,
    rel_tol: float = 0.05,
    growth_abs_tol: float = 0.01,
    description: str | None = None,
) -> GradeDetail:
    """
    FR-B-11 / FR-B-12: each field correct (1) or wrong (0); score = share correct.

    A field is scored only when ``description`` states it. Empty or unreadable
    values on a scored field are 0.
    """
    stated = fields_stated_in_description(description)
    per_field: dict[str, float] = {}
    correct = 0
    total = 0

    def _mark(name: str, ok: bool) -> None:
        nonlocal correct, total
        total += 1
        per_field[name] = 1.0 if ok else 0.0
        if ok:
            correct += 1

    for k in PARAM_NUMERIC_KEYS:
        if not _field_is_scored(k, stated) or k not in key:
            continue
        p = _as_float(predicted.get(k)) if k in predicted else None
        t = _as_float(key.get(k))
        if p is None or t is None:
            _mark(k, False)
            continue
        if k == "monthly_revenue_growth":
            _mark(k, abs(p - t) <= growth_abs_tol)
        else:
            denom = max(abs(t), 1e-6)
            _mark(k, abs(p - t) / denom <= rel_tol)

    pred_shares = predicted.get("cost_shares_of_revenue") or {}
    key_shares = key.get("cost_shares_of_revenue") or {}
    if _field_is_scored("cost_shares_of_revenue", stated) and isinstance(key_shares, dict):
        for k in COST_SHARE_KEYS:
            if k not in key_shares:
                continue
            if not isinstance(pred_shares, dict) or k not in pred_shares:
                _mark(f"cost_shares.{k}", False)
                continue
            t = _as_float(key_shares.get(k))
            p = _as_float(pred_shares.get(k))
            if p is None or t is None:
                _mark(f"cost_shares.{k}", False)
                continue
            denom = max(abs(t), 1e-6)
            _mark(f"cost_shares.{k}", abs(p - t) / denom <= rel_tol)

    if _field_is_scored("partly_fixed_costs", stated) and "partly_fixed_costs" in key:
        ok = bool(predicted.get("partly_fixed_costs")) == bool(key["partly_fixed_costs"])
        _mark("partly_fixed_costs", ok)

    share = correct / total if total else 0.0
    if stated is not None and total == 0:
        notes = "no stated fields to score"
    elif stated is not None:
        notes = f"{correct} of {total} stated fields correct (binary, rel_tol={rel_tol})"
    else:
        notes = f"{correct} of {total} fields correct (binary, rel_tol={rel_tol})"
    return GradeDetail(
        score=round(share, 4),
        notes=notes,
        per_field=per_field,
    )


def _parse_number_token(raw: str) -> float | None:
    return parse_unified_number(raw)


def extract_first_number(text: str) -> float | None:
    """Pull the first numeric literal from free text (FI and EN decimals)."""
    if not text:
        return None
    # Prefer JSON-ish "value": 123.4 / "value": "1,5"
    m = re.search(
        r'"value"\s*:\s*("?)(' + _UNIFIED_NUMBER_RE.pattern + r')\1',
        text,
        re.I,
    )
    if m:
        return _parse_number_token(m.group(2))
    m = _UNIFIED_NUMBER_RE.search(text)
    if not m:
        return None
    return _parse_number_token(m.group(0))


def extract_money_like_numbers(text: str) -> list[float]:
    """
    Money-scale literals (≥100 abs, or thousand-grouped / decimal) from free text.

    Used to catch invented € amounts that are not present in the pack summary.
    Small week indices (1–52) are ignored here — they are checked separately.
    """
    if not text:
        return []
    # Dates and years are not amounts ("2026-11-21", "21.11.2026", "in 2026").
    text = _DATE_RE.sub(" ", text)
    found: list[float] = []
    for m in _MONEY_NUMBER_RE.finditer(text):
        val = _parse_number_token(m.group(1))
        if val is None:
            continue
        if abs(val) < 100:
            continue
        found.append(val)
    return found


def _pack_numeric_values(pack_summary: dict[str, Any]) -> list[float]:
    """Flatten numeric scalars (and drop deltas) from the figure pack."""
    numbers: list[float] = []
    for _k, v in pack_summary.items():
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            numbers.append(float(v))
        elif isinstance(v, list):
            for item in v:
                if isinstance(item, dict):
                    for _ik, iv in item.items():
                        if isinstance(iv, (int, float)) and not isinstance(iv, bool):
                            numbers.append(float(iv))
                elif isinstance(item, (int, float)) and not isinstance(item, bool):
                    numbers.append(float(item))
    return numbers


def _number_in_pack(n: float, pack_numbers: list[float], *, rel_tol: float = 0.05) -> bool:
    for p in pack_numbers:
        if abs(p) < 1e-9:
            if abs(n) < 1e-6:
                return True
            continue
        if abs(n - p) / max(abs(p), 1.0) <= rel_tol:
            return True
        # Absolute band for small indices (week numbers).
        if abs(p) <= 52 and abs(n - p) <= 0.15:
            return True
    return False


def _cites_pack_figure(text: str, pack_summary: dict[str, Any]) -> bool:
    """True when the answer mentions ≥1 figure present in pack_summary."""
    numbers_in_pack = _pack_numeric_values(pack_summary)
    for n in numbers_in_pack:
        variants = {str(n), f"{n:.0f}", f"{n:.2f}", f"{int(n):,}".replace(",", " ")}
        if any(v and v in text.replace(",", ".") for v in variants):
            return True
    extracted = extract_first_number(text)
    if extracted is not None:
        for n in numbers_in_pack:
            if abs(n) < 1e-9:
                continue
            if abs(extracted - n) / max(abs(n), 1.0) < 0.05:
                return True
    week = pack_summary.get("first_negative_projection_week")
    if week is not None:
        if re.search(rf"\b(?:viikko|week)\s*{week}\b", text, re.I) or str(week) in text:
            return True
    return False


def _grounding_score(text: str, pack_summary: dict[str, Any]) -> tuple[float, list[float]]:
    """
    Score how well money-like numbers in the answer are grounded in the pack.

    Returns (score 0..1, list of ungrounded amounts). Keyword fluff that only
    drops one lucky pack figure still fails if it invents other € amounts.
    """
    pack_numbers = _pack_numeric_values(pack_summary)
    money = extract_money_like_numbers(text)
    if not money:
        # No money literals: not grounded in figures (unless pack itself has none).
        if not any(abs(n) >= 100 for n in pack_numbers):
            return 1.0, []
        return 0.0, []
    ungrounded = [n for n in money if not _number_in_pack(n, pack_numbers)]
    if not ungrounded:
        return 1.0, []
    # Partial credit only when a majority of money literals still match the pack.
    matched = len(money) - len(ungrounded)
    return max(0.0, matched / len(money)), ungrounded


def _contradiction_score(text: str, pack_summary: dict[str, Any]) -> tuple[float, str]:
    """
    Detect cash / projection claims that contradict the pack figures.

    Returns (1.0 if consistent, 0.0 if contradictory, note).
    """
    cash_end = pack_summary.get("cash_end")
    neg_week = pack_summary.get("first_negative_projection_week")
    has_neg_key = "first_negative_projection_week" in pack_summary
    pack_shows_negative = neg_week is not None or (
        isinstance(cash_end, (int, float)) and float(cash_end) < 0
    )
    pack_shows_non_negative = has_neg_key and neg_week is None and (
        cash_end is None or (isinstance(cash_end, (int, float)) and float(cash_end) >= 0)
    )

    if pack_shows_non_negative and _CASH_ALREADY_NEGATIVE.search(text):
        return 0.0, "claims cash already/always negative while pack is non-negative"

    if pack_shows_negative and _CASH_NEVER_NEGATIVE.search(text):
        return 0.0, "claims cash/projection never negative while pack shows a negative"

    if has_neg_key and neg_week is None:
        # "viikolla N" / "week N" as a first-negative claim contradicts null week.
        for m in _PROJECTION_WEEK_CLAIM.finditer(text):
            claimed = int(m.group(1))
            # Ignore year-like / large values; weeks are 1–52.
            if 1 <= claimed <= 52 and _CASH_ALREADY_NEGATIVE.search(text) is None:
                # Only flag when the surrounding claim implies a negative crossing.
                window = text[max(0, m.start() - 40) : m.end() + 40].lower()
                if any(
                    tok in window
                    for tok in (
                        "negatiiv",
                        "negative",
                        "menee",
                        "goes",
                        "turns",
                        "ennuste",
                        "projection",
                    )
                ):
                    return 0.0, f"claims negative in week {claimed} but pack has none"

    if neg_week is not None:
        for m in _PROJECTION_WEEK_CLAIM.finditer(text):
            claimed = int(m.group(1))
            if 1 <= claimed <= 52 and claimed != int(neg_week):
                window = text[max(0, m.start() - 40) : m.end() + 40].lower()
                if any(tok in window for tok in ("negatiiv", "negative", "menee", "goes", "turns")):
                    return 0.0, f"claims negative week {claimed} vs pack week {neg_week}"

    return 1.0, ""


def grade_numeric_reading(
    answer_text: str,
    expected: float | int | None,
    *,
    tol: float = 0.02,
    absolute_tol: float | None = None,
) -> GradeDetail:
    """Code-check a model's numeric reading of a figure."""
    if expected is None:
        return GradeDetail(score=0.0, notes="no expected value in key")
    got = extract_first_number(answer_text)
    if got is None:
        return GradeDetail(score=0.0, notes="no number found in answer", per_field={"expected": float(expected)})
    exp = float(expected)
    if absolute_tol is not None:
        ok = abs(got - exp) <= absolute_tol
        score = 1.0 if ok else max(0.0, 1.0 - abs(got - exp) / max(absolute_tol * 10, 1e-6))
    else:
        score = _rel_score(got, exp, tol=tol)
    return GradeDetail(
        score=round(score, 4),
        notes=f"got={got} expected={exp}",
        per_field={"got": got, "expected": exp},
    )


@dataclass
class ProbeSpec:
    id: str
    key: str  # path in pack_summary
    question_fi: str
    question_en: str
    absolute_tol: float | None = None  # e.g. week index
    tol: float = 0.02
    # "number": one value read from the figures. "changes": every monthly line's change
    # last month vs the month before. "biggest_change": the month revenue moved most.
    kind: str = "number"


DEFAULT_PROBES: list[ProbeSpec] = [
    ProbeSpec(
        id="cash_end",
        key="cash_end",
        question_fi='Mikä on kassasaldo kauden lopussa? Vastaa JSON: {"value": <luku>}',
        question_en='What is cash at period end? Reply JSON: {"value": <number>}',
    ),
    ProbeSpec(
        id="revenue_last",
        key="revenue_last",
        question_fi='Mikä on viimeisimmän kuukauden liikevaihto? Vastaa JSON: {"value": <luku>}',
        question_en='What is revenue in the last month? Reply JSON: {"value": <number>}',
    ),
    ProbeSpec(
        id="mom_revenue_change",
        key="mom_revenue_change",
        question_fi='Mikä on liikevaihdon muutos kuukausitasolla (viimeinen − edellinen)? Vastaa JSON: {"value": <luku>}',
        question_en='What is the month-over-month revenue change (last − previous)? Reply JSON: {"value": <number>}',
    ),
    ProbeSpec(
        id="first_negative_projection_week",
        key="first_negative_projection_week",
        question_fi='Millä viikolla avointen laskujen ennuste menee ensimmäisen kerran negatiiviseksi? Jos ei mene, vastaa {"value": null}. Muuten {"value": <viikko>}.',
        question_en='In which week does the open-invoice projection first go negative? If never, {"value": null}. Else {"value": <week>}.',
        absolute_tol=0.1,
    ),
    ProbeSpec(
        id="mom_changes",
        key="monthly_changes",
        kind="changes",
        question_fi=(
            "Katso kuukausimuutoksia (monthly_changes): viimeisen kuukauden rivi kertoo, "
            "paljonko kukin luku muuttui edellisestä kuukaudesta. Nousiko vai laskiko kukin "
            'rivi? Vastaa JSON: {"revenue": "up" tai "down", "costs": "up" tai "down", '
            '"result": "up" tai "down", "cash": "up" tai "down", "receivables": "up" tai "down"}'
        ),
        question_en=(
            "Look at the month changes (monthly_changes): the last month's row shows how much "
            "each line changed from the month before. Did each line go up or down? Reply JSON: "
            '{"revenue": "up" or "down", "costs": "up" or "down", "result": "up" or "down", '
            '"cash": "up" or "down", "receivables": "up" or "down"}'
        ),
    ),
    ProbeSpec(
        id="mom_biggest_line",
        key="monthly_changes",
        kind="biggest_line",
        question_fi=(
            "Mikä rivi muuttui viimeisenä kuukautena eniten euroina (monthly_changes, "
            'viimeinen rivi, suurin itseisarvo)? Vastaa JSON: {"value": "revenue", "costs", '
            '"result", "cash" tai "receivables"}'
        ),
        question_en=(
            "Which line changed the most in euros in the last month (monthly_changes, last "
            'row, largest size either way)? Reply JSON: {"value": "revenue", "costs", '
            '"result", "cash" or "receivables"}'
        ),
    ),
    ProbeSpec(
        id="mom_biggest_change",
        key="monthly_changes",
        kind="biggest_change",
        question_fi=(
            "Minä kuukautena liikevaihto muuttui eniten edellisestä kuukaudesta (katso "
            "monthly_changes, revenue; suurin itseisarvo)? "
            'Vastaa JSON: {"value": "VVVV-KK", "direction": "up" tai "down"}'
        ),
        question_en=(
            "In which month did revenue change the most from the month before (see "
            "monthly_changes, revenue; largest size either way)? "
            'Reply JSON: {"value": "YYYY-MM", "direction": "up" or "down"}'
        ),
    ),
]


def _json_field(text: str, name: str) -> str | None:
    """The raw value of a JSON-ish field in an answer (quoted or bare), or None."""
    pattern = r'"' + re.escape(name) + r'"\s*:\s*(?:"([^"]*)"|([^,}\n]+))'
    match = re.search(pattern, text or "", re.I)
    if not match:
        return None
    return (match.group(1) if match.group(1) is not None else match.group(2)).strip()


def _direction_word(raw: str | None) -> str:
    low = (raw or "").strip().lower()
    if any(word in low for word in ("down", "fell", "decreas", "lower", "lask", "alas", "pienen")):
        return "down"
    if any(word in low for word in ("up", "rose", "increas", "higher", "grew", "nous", "kasv", "ylös")):
        return "up"
    number = parse_unified_number(low) if low else None
    if number is not None:
        return "down" if number < 0 else "up"
    return ""


def grade_month_changes(answer_text: str, summary: dict[str, Any], *, tol: float = 0.02) -> GradeDetail:
    """Did each line go up or down last month? Code worked out the changes; the model reads them.

    A line that did not move (under one euro) counts as right whatever the model says.
    """
    from payloq_benchmark.pack_summary import month_changes

    _ = tol
    expected = (month_changes(summary) or {}).get("last") or {}
    if not expected:
        return GradeDetail(score=0.0, notes="fewer than two months in the figures")
    per_field: dict[str, float] = {}
    for name, truth in expected.items():
        if abs(truth) < 1.0:
            per_field[name] = 1.0
            continue
        got = _direction_word(_json_field(answer_text, name))
        per_field[name] = 1.0 if got == ("up" if truth > 0 else "down") else 0.0
    score = sum(per_field.values()) / len(per_field)
    return GradeDetail(
        score=round(score, 4),
        notes="; ".join(f"{k}={v:.0f}" for k, v in per_field.items()),
        per_field=per_field,
    )


_LINE_WORDS: dict[str, tuple[str, ...]] = {
    "revenue": ("revenue", "sales", "liikevaihto", "myynti"),
    "costs": ("costs", "cost", "kulut", "kulu"),
    "result": ("result", "profit", "net", "tulos"),
    "cash": ("cash", "kassa"),
    "receivables": ("receivable", "saamiset", "saaminen"),
}


def grade_biggest_line(answer_text: str, summary: dict[str, Any]) -> GradeDetail:
    """The line that changed most last month, as code worked it out."""
    from payloq_benchmark.pack_summary import month_changes

    truth = (month_changes(summary) or {}).get("biggest_line")
    if not truth:
        return GradeDetail(score=0.0, notes="fewer than two months in the figures")
    raw = (_json_field(answer_text, "value") or answer_text or "").lower()
    named = [line for line, words in _LINE_WORDS.items() if any(w in raw for w in words)]
    ok = len(named) == 1 and named[0] == truth
    return GradeDetail(
        score=1.0 if ok else 0.0,
        notes=f"got={','.join(named) or '?'} expected={truth}",
        per_field={"line": 1.0 if ok else 0.0},
    )


def grade_biggest_change(answer_text: str, summary: dict[str, Any]) -> GradeDetail:
    """Month of the largest revenue move (0.7) and its direction (0.3)."""
    from payloq_benchmark.pack_summary import month_changes

    truth = (month_changes(summary) or {}).get("biggest_revenue_change")
    if not truth:
        return GradeDetail(score=0.0, notes="fewer than two months in the figures")
    text = answer_text or ""
    month = _json_field(text, "value") or _json_field(text, "month") or ""
    found = re.search(r"\b(\d{4})-(\d{1,2})\b", month) or re.search(r"\b(\d{4})-(\d{1,2})\b", text)
    got_month = f"{found.group(1)}-{int(found.group(2)):02d}" if found else None
    direction = (_json_field(text, "direction") or "").lower()
    if not direction:
        low = text.lower()
        direction = "down" if any(w in low for w in ("down", "fell", "drop", "lask", "alas")) else (
            "up" if any(w in low for w in ("up", "rose", "grew", "nous", "ylös", "kasv")) else ""
        )
    month_ok = got_month == truth["month"]
    direction_ok = direction.startswith(truth["direction"])
    score = 0.7 * month_ok + 0.3 * direction_ok
    return GradeDetail(
        score=round(score, 4),
        notes=f"got={got_month} {direction or '?'} expected={truth['month']} {truth['direction']}",
        per_field={"month": float(month_ok), "direction": float(direction_ok)},
    )


def grade_probes(
    answers: dict[str, str],
    pack_summary: dict[str, Any],
    probes: list[ProbeSpec] | None = None,
) -> GradeDetail:
    """Average score across reading / MoM probes. Separates MoM into notes."""
    probes = probes or DEFAULT_PROBES
    per_field: dict[str, float] = {}
    reading_scores: list[float] = []
    mom_scores: list[float] = []

    for probe in probes:
        expected = pack_summary.get(probe.key)
        text = answers.get(probe.id, "")
        if probe.kind in {"changes", "biggest_change", "biggest_line"}:
            from payloq_benchmark.pack_summary import month_changes

            if not month_changes(pack_summary):
                # Figures without month-by-month rows: the question cannot be answered,
                # so it does not count for or against the model.
                continue
        if probe.kind == "changes":
            detail = grade_month_changes(text, pack_summary, tol=probe.tol)
        elif probe.kind == "biggest_change":
            detail = grade_biggest_change(text, pack_summary)
        elif probe.kind == "biggest_line":
            detail = grade_biggest_line(text, pack_summary)
        elif expected is None and probe.key == "first_negative_projection_week":
            # Never negative: accept null / none / ei / never
            low = text.lower()
            ok = any(tok in low for tok in ("null", "none", "ei mene", "never", "ei negatiiv"))
            # Also accept if model says no number / N/A
            got = extract_first_number(text)
            if ok and got is None:
                s = 1.0
            elif got is None and ("null" in low or "none" in low):
                s = 1.0
            else:
                s = 0.0 if got is not None else 0.5
            detail = GradeDetail(score=s, notes="no negative week expected")
        else:
            detail = grade_numeric_reading(
                text,
                expected,
                tol=probe.tol,
                absolute_tol=probe.absolute_tol,
            )
        per_field[probe.id] = detail.score
        if "mom" in probe.id:
            mom_scores.append(detail.score)
        else:
            reading_scores.append(detail.score)

    all_scores = list(per_field.values())
    overall = sum(all_scores) / len(all_scores) if all_scores else 0.0
    reading = sum(reading_scores) / len(reading_scores) if reading_scores else overall
    mom = sum(mom_scores) / len(mom_scores) if mom_scores else overall
    return GradeDetail(
        score=round(overall, 4),
        notes=f"reading={reading:.3f}; mom={mom:.3f}",
        per_field={**per_field, "_reading": round(reading, 4), "_mom": round(mom, 4)},
    )


# Finnish lexical markers for the separate FI quality band (EN-only models OK).
_FI_CHARS = re.compile(r"[äöåÄÖÅ]")
_FI_FINANCE_WORDS = re.compile(
    r"\b("
    r"kassa|kassasaldo|liikevaihto|ennuste|viikko|lasku|laskut|myynti|osto|"
    r"saaminen|saamiset|velka|velat|tulos|kate|kasvu|negatiivinen|positiivinen|"
    r"kuukausi|euroa|miksi|koska|muuttuu|annetuilla|luvuilla"
    r")\b",
    re.I,
)
_EN_ONLY_MARKERS = re.compile(
    r"\b(the|and|cash|revenue|projection|week|because|invoice|balance)\b",
    re.I,
)


def wrong_language_marker(text: str, *, expected_language: str) -> str | None:
    """Marker when the answer's language does not match the prompt. None otherwise.

    One lexicon: ``_FI_CHARS``, ``_FI_FINANCE_WORDS``, and ``_EN_ONLY_MARKERS``.
    A Finnish prompt is English-only when those English markers hit at least
    three times, no Finnish finance word hits, and the answer has no ä/ö/å.
    One Finnish word is not a mismatch. An empty answer is not a mismatch.
    An English prompt is not a mismatch. This function does not score.
    """
    if expected_language != "fi":
        return None
    body = (text or "").strip()
    if not body:
        return None
    has_fi_chars = bool(_FI_CHARS.search(body))
    fi_word_hits = len(_FI_FINANCE_WORDS.findall(body))
    en_hits = len(_EN_ONLY_MARKERS.findall(body))
    if en_hits >= 3 and fi_word_hits == 0 and not has_fi_chars:
        return "en-only on FI prompt"
    return None


def grade_fi_quality(
    text: str,
    *,
    expected_language: str = "fi",
) -> GradeDetail:
    """
    Separate Finnish quality band for FI prompts.

    EN-only finance models are **not failed** on the main interpretation score;
    they receive a low FI band instead. Bands (see scorecard.fi_band_label):
      high ≥ 0.75 · mid ≥ 0.40 · low < 0.40 · n/a when prompt is EN.
    """
    if expected_language != "fi":
        return GradeDetail(
            score=1.0,
            notes="EN prompt; FI band not applicable",
            per_field={"applicable": 0.0, "fi_markers": 1.0},
        )

    text = (text or "").strip()
    if not text:
        return GradeDetail(
            score=0.0,
            notes="empty answer on FI prompt",
            per_field={"applicable": 1.0, "fi_markers": 0.0, "en_only": 1.0},
        )

    has_fi_chars = bool(_FI_CHARS.search(text))
    fi_word_hits = len(_FI_FINANCE_WORDS.findall(text))

    # Marker score: diacritics + Finnish finance lexicon
    # ~3 FI finance terms → high band even without ä/ö/å (ASCII FI is common).
    marker = min(1.0, 0.25 * fi_word_hits)
    if has_fi_chars:
        marker = min(1.0, marker + 0.25)

    # Soft penalty when the shared helper reports English-only on a FI question.
    language_marker = wrong_language_marker(text, expected_language=expected_language)
    en_only = 1.0 if language_marker else 0.0
    if en_only:
        marker = min(marker, 0.25)

    return GradeDetail(
        score=round(marker, 4),
        notes=(
            language_marker
            if language_marker
            else f"fi_chars={has_fi_chars}; fi_words={fi_word_hits}"
        ),
        per_field={
            "applicable": 1.0,
            "fi_markers": round(marker, 4),
            "en_only": en_only,
            "fi_word_hits": float(fi_word_hits),
        },
    )


@dataclass(frozen=True)
class AnswerFlag:
    """Why an answer is scored 0 on every model axis."""

    reason: str
    marker: str | None = None


def classify_answer_failure(
    text: str,
    *,
    expected_language: str = "fi",
    timed_out: bool = False,
) -> AnswerFlag | None:
    """Empty, timed out, or wrong language.

    One Finnish lexicon word in an English answer is not wrong language.
    A wrong-language flag names the marker that triggered it.
    """
    if timed_out:
        return AnswerFlag("timed_out", None)
    body = (text or "").strip()
    if not body:
        return AnswerFlag("empty", None)
    marker = _language_marker(body, expected_language)
    if marker is None:
        return None
    return AnswerFlag("wrong_language", marker)


# Company names ("Pakkaus ja Tarvike Oy") are names, not the answer's language.
_COMPANY_NAME_RE = re.compile(
    r"(?:\b[A-ZÄÖÅ][\wäöåÄÖÅ-]*\s+){0,4}\b(?:Oy|Oyj|Ab|Ky|Tmi|Ltd|AB)\b"
)


def _language_marker(text: str, expected_language: str) -> str | None:
    text = _COMPANY_NAME_RE.sub(" ", text or "")
    fi_words = [word.lower() for word in _FI_FINANCE_WORDS.findall(text)]
    en_words = [word.lower() for word in _EN_ONLY_MARKERS.findall(text)]
    has_fi_chars = bool(_FI_CHARS.search(text))
    if expected_language == "fi":
        if len(en_words) >= 3 and not fi_words and not has_fi_chars:
            return en_words[0]
        return None
    # English prompt: a few Finnish words stay (quoted terms, names). The answer is
    # flagged only when it is mostly Finnish.
    if len(fi_words) >= 2 and len(fi_words) > len(en_words):
        return ", ".join(fi_words)
    return None


REPEAT_LIMIT = 0.4


def repeated_share(text: str) -> float:
    """Share of sentences that already appeared earlier in the text (0 = none)."""
    parts = [
        re.sub(r"\s+", " ", p).strip().lower()
        for p in re.split(r"(?<=[.!?])\s+|\n+", text or "")
    ]
    parts = [p for p in parts if len(p) >= 12]
    if len(parts) < 4:
        return 0.0
    seen: set[str] = set()
    repeated = 0
    for part in parts:
        if part in seen:
            repeated += 1
        seen.add(part)
    return repeated / len(parts)


def grade_interpretation(
    text: str,
    pack_summary: dict[str, Any],
    *,
    language: str = "fi",
) -> GradeDetail:
    """
    Rubric (code heuristics) — five fields, mean overall:

    - understandable: non-trivial length
    - factual: cites ≥1 number present in pack_summary
    - grounded: money-like literals in the answer match pack figures (no invented €)
    - no_invented_causes: avoids unsupported causal tropes (stem-matched)
    - no_contradiction: cash / projection claims agree with pack signs & weeks

    Keyword stubs that echo pack_summary can still score 1.0 by construction;
    that only proves pipeline wiring (``STUB_PERFECT_SCORE_MEANS_WIRING_ONLY``).
    Deliberately wrong / invented / contradictory answers must score well below 1.0.

    Finnish quality is scored separately via ``grade_fi_quality`` (not folded in).
    """
    text = (text or "").strip()
    if not text:
        return GradeDetail(
            score=0.0,
            notes="empty answer",
            per_field={
                "understandable": 0.0,
                "factual": 0.0,
                "grounded": 0.0,
                "no_invented_causes": 0.0,
                "no_contradiction": 0.0,
                "fi_quality": 0.0,
            },
        )
    per_field: dict[str, float] = {}

    # Understandable
    length = len(text)
    if length < 20:
        understand = 0.0
    elif length < 60:
        understand = 0.5
    else:
        understand = 1.0
    repeats = repeated_share(text)
    if repeats >= REPEAT_LIMIT:
        # A model stuck in a loop writes the same sentences again and again.
        understand = 0.0
    per_field["understandable"] = understand

    # Factual: cite at least one figure from the summary
    factual = 1.0 if _cites_pack_figure(text, pack_summary) else 0.0
    per_field["factual"] = factual

    # Grounded: money-like amounts must appear in the pack (catches wrong figures)
    grounded, ungrounded = _grounding_score(text, pack_summary)
    per_field["grounded"] = round(grounded, 4)

    # No invented causes
    low = text.lower()
    invented_hits = [p for p in INVENTED_CAUSE_PATTERNS if re.search(p, low)]
    no_invent = 0.0 if invented_hits else 1.0
    per_field["no_invented_causes"] = no_invent

    # No contradictory cash / projection claims
    no_contra, contra_note = _contradiction_score(text, pack_summary)
    per_field["no_contradiction"] = no_contra

    # Attach FI band detail for callers (does not affect main score)
    fi_g = grade_fi_quality(text, expected_language=language)
    per_field["fi_quality"] = fi_g.score

    dims = (understand, factual, grounded, no_invent, no_contra)
    overall = sum(dims) / len(dims)
    notes = "ok"
    if repeats >= REPEAT_LIMIT:
        notes = "repeats itself"
        overall = min(overall, 0.4)
    elif invented_hits:
        notes = f"invented-cause patterns: {invented_hits[:3]}"
    elif no_contra < 1.0 and contra_note:
        notes = contra_note
    elif grounded < 1.0 and ungrounded:
        notes = f"ungrounded amounts: {ungrounded[:5]}"
    elif factual < 1.0:
        notes = "did not cite pack figures"
    return GradeDetail(score=round(overall, 4), notes=notes, per_field=per_field)
