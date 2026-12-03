"""Reject chat and compare answers before they are shown (E-09 … E-12)."""

from __future__ import annotations

import re
from typing import Any

from payloq_schemas.constants import ANSWER_ROUNDING_TOLERANCE, PARAM_FIELD_ALIASES
from payloq_schemas.field_map import load_field_map
from payloq_schemas.models import ParametersFromLanguageModel, ScenarioPack

_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_NUMBER = re.compile(
    r"-?\d{1,3}(?:[ \u00a0]\d{3})+(?:[.,]\d+)?|-?\d+(?:[.,]\d+)?"
)
_BALANCE_WORD = re.compile(r"\b(balances?|saldo)\b", re.IGNORECASE)
_CHANGE_WORD = re.compile(
    r"\b(change|changed|delta|fell|fallen|dropped|drop|moved|move|"
    r"laski|muutos|pudotus)\b",
    re.IGNORECASE,
)
_SENTENCE = re.compile(r"(?<=[.!?])\s+|\n+")

WITHHELD_ANSWER = (
    "This answer was withheld because it did not match the week table or the figures."
)


class AnswerRejected(Exception):
    """The answer failed E-09, E-10, or E-11 and must not be shown."""

    def __init__(self, problems: list[str]):
        self.problems = list(problems)
        super().__init__("; ".join(self.problems))


def _parse_number(raw: str) -> float | None:
    cleaned = raw.replace("\u00a0", " ").replace(" ", "").replace(",", ".")
    try:
        return float(cleaned)
    except ValueError:
        return None


def iter_numbers(value: Any) -> list[float]:
    """Every numeric leaf in a figures object."""
    found: list[float] = []
    if isinstance(value, bool) or value is None:
        return found
    if isinstance(value, (int, float)):
        found.append(float(value))
        return found
    if isinstance(value, dict):
        for item in value.values():
            found.extend(iter_numbers(item))
        return found
    if isinstance(value, (list, tuple)):
        for item in value:
            found.extend(iter_numbers(item))
    return found


def numbers_outside_dates(text: str) -> list[float]:
    """Numbers in the answer, ignoring the digits inside an ISO date."""
    masked = _DATE.sub(" ", text or "")
    found: list[float] = []
    for match in _NUMBER.finditer(masked):
        value = _parse_number(match.group(0))
        if value is not None:
            found.append(value)
    return found


def within_rounding(left: float, right: float) -> bool:
    return abs(left - right) <= ANSWER_ROUNDING_TOLERANCE


def number_in_figures(value: float, figures: dict[str, Any]) -> bool:
    return any(within_rounding(value, figure) for figure in iter_numbers(figures))


def field_name_tokens() -> frozenset[str]:
    """Code field names. Plain words without an underscore are not included."""
    tokens: set[str] = set(ParametersFromLanguageModel.model_fields)
    for key, aliases in PARAM_FIELD_ALIASES.items():
        tokens.add(key)
        tokens.update(aliases)
    for row in load_field_map():
        tokens.add(row.input_name)
        tokens.update(row.engine_keys or [])
    return frozenset(token for token in tokens if token and "_" in token)


def _tokens_in_figures(figures: dict[str, Any]) -> set[str]:
    tokens: set[str] = set()

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            for key, item in value.items():
                if isinstance(key, str) and "_" in key:
                    tokens.add(key)
                walk(item)
        elif isinstance(value, (list, tuple)):
            for item in value:
                walk(item)

    walk(figures)
    return tokens


def select_week_table(figures: dict[str, Any], question: str) -> list[dict[str, Any]]:
    """One date–balance table for this question. History and projection are not mixed."""
    q = (question or "").lower()
    negative = any(
        token in q
        for token in ("negative", "negatiiv", "goes negative", "milloin kassa")
    )
    projection = any(token in q for token in ("projection", "ennuste"))
    source = figures.get("first_negative_source")
    if negative and source == "projection":
        rows = figures.get("projection_week_table") or []
    elif negative and source == "balance_history":
        rows = figures.get("history_week_table") or []
    elif projection:
        rows = figures.get("projection_week_table") or []
    else:
        rows = figures.get("history_week_table") or []
    if not rows:
        rows = figures.get("week_table") or []
    table: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict) or "date" not in row or "balance" not in row:
            continue
        try:
            balance = float(row["balance"])
        except (TypeError, ValueError):
            continue
        item: dict[str, Any] = {"date": str(row["date"]), "balance": balance}
        if row.get("week") is not None:
            item["week"] = row["week"]
        table.append(item)
    return table


def figures_for_answer(figures: dict[str, Any], question: str) -> dict[str, Any]:
    """Copy of the figures whose ``week_table`` is the single table for this question."""
    out = dict(figures)
    out["week_table"] = select_week_table(figures, question)
    return out


def attach_week_tables(summary: dict[str, Any], pack: ScenarioPack) -> dict[str, Any]:
    """Add the history table and the projection table so an answer can pick one."""
    out = dict(summary)
    cash = pack.cash_and_invoices
    out["history_week_table"] = [
        {"week": point.week, "date": point.date, "balance": point.balance}
        for point in cash.balance_history
    ]
    out["projection_week_table"] = [
        {"week": week.week, "date": week.week_end, "balance": week.projected_balance}
        for week in cash.projection_from_open_invoices
    ]
    if not out.get("week_table"):
        out["week_table"] = list(out["history_week_table"])
    return out


def date_balance_problems(answer: str, figures: dict[str, Any]) -> list[str]:
    """E-09: every date stated with a balance is that row of the one week table."""
    table = figures.get("week_table") or []
    by_date: dict[str, float] = {}
    weeks: set[float] = set()
    for row in table:
        if not isinstance(row, dict) or "date" not in row:
            continue
        try:
            by_date[str(row["date"])] = float(row["balance"])
        except (TypeError, ValueError):
            continue
        if row.get("week") is not None:
            try:
                weeks.add(float(row["week"]))
            except (TypeError, ValueError):
                pass
    problems: list[str] = []
    for sentence in _SENTENCE.split(answer or ""):
        if not sentence.strip() or not _BALANCE_WORD.search(sentence):
            continue
        if _CHANGE_WORD.search(sentence):
            continue
        dates = _DATE.findall(sentence)
        amounts = []
        for amount in numbers_outside_dates(sentence):
            matches_balance = any(
                date in by_date and within_rounding(amount, by_date[date]) for date in dates
            )
            if not matches_balance and abs(amount) < 100 and amount in weeks:
                continue
            amounts.append(amount)
        if not dates:
            continue
        if not by_date:
            problems.append("The answer gives a date and a balance, but there is no week table.")
            continue
        for date in dates:
            if date not in by_date:
                problems.append(f"{date} is not a date in the week table.")
                continue
            expected = by_date[date]
            if not amounts or not any(within_rounding(amount, expected) for amount in amounts):
                problems.append(
                    f"{date} is not paired with its week-table balance of {expected:.2f}."
                )
        for amount in amounts:
            if not any(date in by_date and within_rounding(amount, by_date[date]) for date in dates):
                problems.append(f"{amount:.2f} is not the balance of the date in that sentence.")
    return problems


def ungrounded_number_problems(answer: str, figures: dict[str, Any]) -> list[str]:
    """E-10: every number in the answer is a figure, within rounding tolerance."""
    problems: list[str] = []
    for number in numbers_outside_dates(answer or ""):
        if not number_in_figures(number, figures):
            problems.append(
                f"{number:.2f} is not in the figures within the rounding tolerance."
            )
    return problems


def found_field_names(answer: str, figures: dict[str, Any] | None = None) -> list[str]:
    """E-11 tokens present in the answer. Plain words without '_' are ignored."""
    tokens = set(field_name_tokens())
    if figures:
        tokens.update(_tokens_in_figures(figures))
    return [
        token
        for token in sorted(tokens)
        if re.search(rf"(?<![A-Za-z0-9_]){re.escape(token)}(?![A-Za-z0-9_])", answer or "")
    ]


def field_name_problems(answer: str, figures: dict[str, Any] | None = None) -> list[str]:
    """E-11: answers are plain language and do not show field names."""
    found = found_field_names(answer, figures)
    if not found:
        return []
    return [f"Answer shows field names: {', '.join(found)}."]


def check_answer(answer: str, figures: dict[str, Any]) -> list[str]:
    """E-12: problems for E-09, E-10, and E-11. Empty means the answer may be shown."""
    return [
        *date_balance_problems(answer, figures),
        *ungrounded_number_problems(answer, figures),
        *field_name_problems(answer, figures),
    ]


def require_displayable_answer(answer: str, figures: dict[str, Any]) -> str:
    problems = check_answer(answer, figures)
    if problems:
        raise AnswerRejected(problems)
    return answer


def answer_for_display(answer: str, figures: dict[str, Any]) -> tuple[str, list[str]]:
    """Compare view: a rejected answer is replaced before it is written out."""
    problems = check_answer(answer, figures)
    if problems:
        return WITHHELD_ANSWER, problems
    return answer, []
