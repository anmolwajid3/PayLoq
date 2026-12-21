"""Reject chat and compare answers before they are shown (E-09 … E-12)."""

from __future__ import annotations

import re
from itertools import pairwise
from typing import Any

from payloq_schemas.constants import ANSWER_ROUNDING_TOLERANCE, PARAM_FIELD_ALIASES
from payloq_schemas.field_map import load_field_map
from payloq_schemas.models import ParametersFromLanguageModel, ScenarioPack

_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_DATE_DMY = re.compile(r"\b\d{1,2}[./]\d{1,2}[./]\d{4}\b")
# A month and a year: 2026-10 (the month key in monthly reports), 10/2026, 10.2026.
_MONTH_YM = re.compile(r"(?<![\d.,])(?:19|20)\d{2}-(?:0[1-9]|1[0-2])(?![\d-])")
_MONTH_MY = re.compile(r"(?<![\d.,])(?:0?[1-9]|1[0-2])[./](?:19|20)\d{2}(?![\d]|[.,]\d)")
# A year may end a sentence ("in October 2026."); only a following digit keeps it a number.
_YEAR = re.compile(r"(?<![\d.,])(?:19|20)\d{2}(?!\d|[.,]\d)")
# A date written with a month name: "May 9, 2026", "9 May 2026", "on Oct 31",
# "9. toukokuuta 2026". The day and the year are not amounts.
_MONTH_EN = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|"
    r"aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?"
)
_MONTH_FI = (
    r"(?:tammi|helmi|maalis|huhti|touko|kesä|heinä|elo|syys|loka|marras|joulu)"
    r"kuu(?:ta|n)?"
)
_DATE_WORDS = re.compile(
    rf"\b{_MONTH_EN}\s+\d{{1,2}}(?:st|nd|rd|th)?\b(?:,?\s*(?:19|20)\d{{2}}\b)?"
    rf"|\b\d{{1,2}}(?:st|nd|rd|th)?\.?\s+(?:of\s+)?(?:{_MONTH_EN}|{_MONTH_FI})\b"
    rf"(?:,?\s*(?:19|20)\d{{2}}\b)?",
    re.IGNORECASE,
)
# An invoice or document id such as S-2600 or P-2650 is a name, not an amount.
_DOC_ID = re.compile(r"\b[A-Za-z]{1,4}-\d+\b")
# "over 20 000", "noin 330 000": a round threshold or estimate, not a figure.
_HEDGE_BEFORE = re.compile(
    r"(?:over|above|under|below|about|around|approximately|approx\.?|roughly|nearly|"
    r"almost|more than|less than|at least|at most|up to|exceeding|"
    r"yli|alle|noin|lähes|melkein|vähintään|enintään|n\.)"
    r"[\s\u00a0]*(?:EUR|€)?[\s\u00a0]*$",
    re.IGNORECASE,
)
_HEDGE_TOLERANCE = 0.10
# "-€16,139" and "−EUR 16 139": a sign before the currency is the amount's sign.
_SIGN_BEFORE_CURRENCY = re.compile(r"([-+])[ \t\u00a0]*(?:€|EUR\b)[ \t\u00a0]*(?=\d)", re.IGNORECASE)
# "fell by 140 679", "a loss of 16 139": the words carry the minus sign.
_DECLINE_BEFORE = re.compile(
    r"\b(?:fell|fall(?:s|ing)?|dropp?(?:ed|s|ing)?|declin(?:e|ed|es|ing)|decreas(?:e|ed|es|ing)|"
    r"down|los(?:s|ses|t|ing)|shr(?:ank|unk|inking)|negative|deficit|"
    r"laski|laskenut|laskee|pudotus|pudotusta|putosi|\w*tappio\w*|heikkeni|väheni|vähentyi|"
    r"miinus\w*|negatiivinen)\b[^.!?\n]{0,60}$",
    re.IGNORECASE,
)
# A share written as a percent: "36 %", "36%", "36 prosenttia", "36 percent".
_PERCENT_AFTER = re.compile(r"\s*(?:%|prosent|percent|per cent)", re.IGNORECASE)
_PERCENT_TOLERANCE = 0.5  # half a percentage point, the same rounding as an amount
_WEEK_LABEL = re.compile(
    r"\b(?:weeks?|viikot|viikko(?:na|lla|n|a|on)?)\s*[:#-]?\s*(\d{1,2})\b",
    re.IGNORECASE,
)
# Thousands groups before a single decimal, so 1,300,000 stays one value.
# A sign may be a hyphen or a unicode minus, with a space, or trailing (1 234,56-).
_NUMBER = re.compile(
    r"[-+\u2212\u2013]?[ \t\u00a0\u202f]*(?:"
    r"\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?:[.,]\d+)?"
    r"|\d{1,3}(?:\.\d{3})+(?:,\d+)?"
    r"|\d{1,3}(?:,\d{3})+(?:\.\d+)?"
    r"|\d+[.,]\d+"
    r"|\d+"
    r")(?:[ \t\u00a0\u202f]*[-+\u2212\u2013](?!\d))?"
)
# "over the 26 weeks", "12 kuukauden aikana": a span of time, not an amount.
_PERIOD_COUNT = re.compile(
    r"\b(\d{1,2})(?=[ \t\u00a0]+(?:weeks?|months?|viikko\w*|viikon|kuukau\w*)\b)",
    re.IGNORECASE,
)
# "8-week forecast", "12-month", "30-päiväinen": a length of time joined to its unit.
_PERIOD_COMPOUND = re.compile(
    r"(?<![\d.,])\d{1,3}(?=[-\u2010\u2011](?:weeks?|weekly|months?|monthly|days?|years?|"
    r"viik\w*|kuuk\w*|päiv\w*|vuo\w*)\b)",
    re.IGNORECASE,
)
# "weeks 1-8", "kuukaudet 3–6": a range of small counts, not a minus sign.
_SMALL_RANGE = re.compile(
    r"(?<![\d.,\-])(\d{1,3})-(\d{1,3})(?![\d]|[.,]\d|[ \u00a0\u202f]\d{3}(?!\d))"
)
_LOWEST_WORD = re.compile(r"\b(lowest|alin|pienin|matalin)\b", re.IGNORECASE)
_CASH_WORD = re.compile(r"\b(cash|balance|kassa\w*|saldo\w*)\b", re.IGNORECASE)
_HIGHEST_WORD = re.compile(
    r"\b(highest|best|peak|maximum|korkein|korkeimmillaan|paras|parhaimmillaan|huippu\w*)\b",
    re.IGNORECASE,
)
_HISTORY_WORD = re.compile(r"\b(history|historia|kassahistoria)\b", re.IGNORECASE)
_PROJECTION_WORD = re.compile(
    r"\b(projection|projected|ennuste|ennustettu)\b",
    re.IGNORECASE,
)
_INCOMPLETE_WEEK_TABLE = "The week table is incomplete."
_BALANCE_WORD = re.compile(r"\b(balances?|saldo)\b", re.IGNORECASE)
_CHANGE_WORD = re.compile(
    r"\b(change|changed|delta|fell|fallen|dropped|drop|moved|move|"
    r"laski|muutos|pudotus)\b",
    re.IGNORECASE,
)
# A list bullet ("- 287 739 €") is not a minus sign when the text is a list.
_BULLET = re.compile(r"^([ \t]*)[-+*\u2022\u2013\u2212][ \t]+", re.MULTILINE)
_SENTENCE = re.compile(r"(?<=[.!?])\s+|\n+")

WITHHELD_ANSWER = (
    "This answer was withheld because it did not match the week table or the figures."
)


class AnswerRejected(Exception):
    """The answer failed E-09, E-10, or E-11 and must not be shown."""

    def __init__(self, problems: list[str], answer: str | None = None):
        self.problems = list(problems)
        # The model's text, kept for the run's question log; it is never displayed
        # as an answer.
        self.answer = answer
        super().__init__("; ".join(self.problems))


def _normalize_signs(text: str) -> str:
    return text.replace("\u2212", "-").replace("\u2013", "-").replace("\u2014", "-")


def _parse_number(raw: str) -> float | None:
    """One value for a comma decimal and a point decimal.

    ``1,5`` and ``1.5`` match. ``1.234,56`` and ``1,234.56`` match.
    ``210.000`` and ``1,300,000`` are grouped thousands.
    A leading or trailing minus, including a unicode minus and a space after
    the sign, is negative.
    """
    if raw is None:
        return None
    token = _normalize_signs(str(raw)).strip()
    token = token.replace("\u00a0", "").replace("\u202f", "").replace(" ", "")
    if not token:
        return None
    sign = 1.0
    if token[0] in "+-":
        sign = -1.0 if token[0] == "-" else 1.0
        token = token[1:]
    if token.endswith(("-", "+")):
        if token.endswith("-"):
            sign = -1.0
        token = token[:-1]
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


def _mask_dates_years_and_weeks(text: str) -> str:
    """Drop date digits, a bare year, and a week number written as a week."""
    def blank(match: re.Match[str]) -> str:
        return " " * len(match.group(0))

    # Two or more lines starting with "- " are a list; one alone may be a minus.
    masked = text
    if len(_BULLET.findall(text)) >= 2:
        masked = _BULLET.sub(lambda m: " " * len(m.group(0)), text)
    masked = _DOC_ID.sub(blank, masked)
    masked = _DATE.sub(blank, masked)
    masked = _DATE_DMY.sub(blank, masked)
    masked = _DATE_WORDS.sub(blank, masked)
    masked = _MONTH_YM.sub(blank, masked)
    masked = _MONTH_MY.sub(blank, masked)

    def blank_week(match: re.Match[str]) -> str:
        number = match.group(1)
        start = match.start(1) - match.start(0)
        return match.group(0)[:start] + (" " * len(number)) + match.group(0)[start + len(number) :]

    def blank_range(match: re.Match[str]) -> str:
        low, high = int(match.group(1)), int(match.group(2))
        return " " * len(match.group(0)) if low < high else match.group(0)

    masked = _SMALL_RANGE.sub(blank_range, masked)
    masked = _PERIOD_COMPOUND.sub(blank, masked)
    masked = _WEEK_LABEL.sub(blank_week, masked)
    masked = _PERIOD_COUNT.sub(lambda m: " " * len(m.group(0)), masked)
    return _YEAR.sub(blank, masked)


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


def _amounts_in_context(text: str) -> list[tuple[float, bool, bool, bool]]:
    """Each amount, and whether a percent follows, a hedge precedes, or a fall precedes it."""
    masked = _mask_dates_years_and_weeks(_normalize_signs(text or ""))
    # Keep the sign next to the digits: "-€16,139" becomes "-16,139" (same length).
    masked = _SIGN_BEFORE_CURRENCY.sub(
        lambda m: " " * (len(m.group(0)) - 1) + m.group(1), masked
    )
    found: list[tuple[float, bool, bool, bool]] = []
    for match in _NUMBER.finditer(masked):
        value = _parse_number(match.group(0))
        if value is None:
            continue
        is_percent = _PERCENT_AFTER.match(masked, match.end()) is not None
        before = masked[max(0, match.start() - 40) : match.start()]
        hedged = _HEDGE_BEFORE.search(before) is not None
        wide = masked[max(0, match.start() - 80) : match.start()]
        falling = _DECLINE_BEFORE.search(wide) is not None
        found.append((value, is_percent, hedged, falling))
    return found


def _amounts_with_context(text: str) -> list[tuple[float, bool, bool]]:
    """Each amount, whether a percent follows it, and whether a hedge word precedes it."""
    return [(value, pct, hedged) for value, pct, hedged, _ in _amounts_in_context(text)]


def _amounts_outside_dates(text: str) -> list[tuple[float, bool]]:
    """Each amount and whether a percent sign or word follows it."""
    return [(value, is_percent) for value, is_percent, _ in _amounts_with_context(text)]


def numbers_outside_dates(text: str) -> list[float]:
    """Amounts in the answer.

    ISO dates and day.month.year dates are ignored. A bare year and a week
    number next to week or viikko are ignored. A thousands group is one value.
    Spaces, a leading minus, and a trailing minus stay part of that value.
    """
    return [value for value, _ in _amounts_outside_dates(text)]


def within_rounding(left: float, right: float) -> bool:
    return abs(left - right) <= ANSWER_ROUNDING_TOLERANCE


# Ordered amounts a reader can difference, total, or take min/max from.
_SERIES_FIELDS = (
    "balance",
    "projected_balance",
    "amount_incl_vat",
    "amount",
    "sales_inflow",
    "purchase_outflow",
    "delta",
)


def _as_float(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _series_from_rows(rows: list[Any]) -> list[list[float]]:
    buckets: dict[str, list[float]] = {key: [] for key in _SERIES_FIELDS}
    seen = {key: False for key in _SERIES_FIELDS}
    for row in rows:
        if not isinstance(row, dict):
            continue
        for key in _SERIES_FIELDS:
            number = _as_float(row.get(key))
            if number is None:
                continue
            buckets[key].append(number)
            seen[key] = True
    return [buckets[key] for key in _SERIES_FIELDS if seen[key]]


def _derived_from_series(values: list[float]) -> list[float]:
    """Min, max, sum, the net change, and each step.

    A step is kept with its sign. The magnitude of a drop is kept too, so
    "fell by 1,100" matches a change of -1,100. The opposite sign of a figure
    is not added.
    """
    if not values:
        return []
    derived = [min(values), max(values), float(sum(values))]
    if len(values) < 2:
        return derived
    derived.append(values[-1] - values[0])
    for earlier, later in pairwise(values):
        delta = later - earlier
        derived.append(delta)
        derived.append(abs(delta))
    return derived


def _collect_series(value: Any, found: list[list[float]]) -> None:
    if isinstance(value, dict):
        for item in value.values():
            _collect_series(item, found)
        return
    if not isinstance(value, list):
        return
    found.extend(_series_from_rows(value))
    for item in value:
        _collect_series(item, found)


def derived_numbers(figures: dict[str, Any]) -> list[float]:
    """History diffs, sums, and min/max taken from the figures."""
    found: list[list[float]] = []
    _collect_series(figures, found)
    derived: list[float] = []
    for series in found:
        derived.extend(_derived_from_series(series))
    return derived


def percent_in_figures(value: float, figures: dict[str, Any]) -> bool:
    """A percent is grounded when a figure is that share: 36 % for 0.36.

    A percent that is itself a figure (25.5 %) is still found by ``number_in_figures``.
    """
    return any(
        abs(value - figure * 100) <= _PERCENT_TOLERANCE for figure in iter_numbers(figures)
    )


def _is_round(value: float) -> bool:
    """At most two significant digits: 20 000, 330 000, 1 500."""
    number = abs(value)
    if number < 1000 or number != int(number):
        return False
    digits = len(str(int(number)))
    return int(number) % (10 ** (digits - 2)) == 0


def hedged_round_in_figures(value: float, figures: dict[str, Any]) -> bool:
    """"Over 20 000" passes when an amount in the figures is within 10 % of it."""
    if not _is_round(value):
        return False
    limit = abs(value) * _HEDGE_TOLERANCE
    return any(abs(abs(figure) - abs(value)) <= limit for figure in iter_numbers(figures))


def number_in_figures(value: float, figures: dict[str, Any]) -> bool:
    if any(within_rounding(value, figure) for figure in iter_numbers(figures)):
        return True
    return any(within_rounding(value, item) for item in derived_numbers(figures))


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


def _has_list(figures: dict[str, Any], key: str) -> bool:
    value = figures.get(key) if isinstance(figures, dict) else None
    return isinstance(value, list) and len(value) > 0


def _source_rows(figures: dict[str, Any], *keys: str) -> list[Any]:
    for key in keys:
        rows = figures.get(key)
        if isinstance(rows, list) and rows:
            return rows
    return []


def _coerce_week_row(row: Any) -> dict[str, Any] | None:
    """One date and balance. Projection rows use week_end and projected_balance."""
    if not isinstance(row, dict):
        return None
    date = row.get("date")
    if date is None or not str(date).strip():
        date = row.get("week_end")
    if date is None or not str(date).strip():
        return None
    balance = None
    for key in ("balance", "projected_balance"):
        if key not in row or row.get(key) is None:
            continue
        try:
            balance = float(row[key])
        except (TypeError, ValueError):
            return None
        break
    if balance is None:
        return None
    item: dict[str, Any] = {"date": str(date), "balance": balance}
    if row.get("week") is not None:
        item["week"] = row["week"]
    return item


def _normalized_rows(rows: list[Any]) -> list[dict[str, Any]]:
    return [item for item in (_coerce_week_row(row) for row in rows) if item is not None]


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
        rows = _source_rows(figures, "projection_from_open_invoices", "projection_week_table")
    elif negative and source == "balance_history":
        rows = _source_rows(figures, "balance_history", "history_week_table")
    elif projection:
        rows = _source_rows(figures, "projection_from_open_invoices", "projection_week_table")
    else:
        rows = _source_rows(figures, "balance_history", "history_week_table")
    if not rows:
        rows = _source_rows(figures, "week_table", "balance_history", "projection_from_open_invoices")
    return _normalized_rows(rows)


# Figures that are thresholds or user-given values, never a balance on a date.
REFERENCE_KEYS = ("target_cash_at_end_eur", "covenant_min_cash_eur", "numbers_in_question")


def reference_amounts(figures: dict[str, Any]) -> list[float]:
    """Reference amounts: target cash, the bank covenant, and numbers the user wrote."""
    out: list[float] = []
    for key in REFERENCE_KEYS:
        out.extend(iter_numbers(figures.get(key)))
    return out


def figures_for_answer(figures: dict[str, Any], question: str) -> dict[str, Any]:
    """Copy of the figures whose ``week_table`` is the single table for this question.

    Amounts written in the question ("below the 20 000 covenant") are added as
    ``numbers_in_question``, so repeating them in the answer is not an invented figure.
    """
    out = dict(figures)
    out["week_table"] = select_week_table(figures, question)
    asked = [value for value, _pct in _amounts_outside_dates(question or "")]
    if asked:
        out["numbers_in_question"] = asked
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


def _row_balance(row: Any) -> float | None:
    if not isinstance(row, dict):
        return None
    if row.get("date") is None or not str(row.get("date")).strip():
        return None
    if "balance" not in row or row.get("balance") is None:
        return None
    try:
        return float(row["balance"])
    except (TypeError, ValueError):
        return None


def week_table_status(figures: dict[str, Any]) -> str:
    """``incomplete`` or ``complete`` for the answer's week table.

    ``balance_history`` or ``projection_from_open_invoices`` makes the table
    complete. Neither list, and no complete ``week_table``, is incomplete.
    """
    if not isinstance(figures, dict):
        return "incomplete"
    if _has_list(figures, "balance_history") or _has_list(
        figures, "projection_from_open_invoices"
    ):
        return "complete"
    table = figures.get("week_table")
    if isinstance(table, list) and table and all(_row_balance(row) is not None for row in table):
        return "complete"
    return "incomplete"


def _note_incomplete(problems: list[str]) -> None:
    if _INCOMPLETE_WEEK_TABLE not in problems:
        problems.append(_INCOMPLETE_WEEK_TABLE)


def _date_row_is_incomplete(table: list[Any], date: str) -> bool:
    for row in table:
        if isinstance(row, dict) and str(row.get("date")) == date:
            return _row_balance(row) is None
    return False


def _history_rows(figures: dict[str, Any]) -> list[dict[str, Any]]:
    """History balances. ``balance_history`` wins and projection rows are not included.

    Without that list, ``week_table`` stays first so a question can still select
    one table.
    """
    if _has_list(figures, "balance_history"):
        return _normalized_rows(figures["balance_history"])
    return _normalized_rows(_source_rows(figures, "week_table", "history_week_table"))


def _projection_rows(figures: dict[str, Any]) -> list[dict[str, Any]]:
    return _normalized_rows(
        _source_rows(figures, "projection_from_open_invoices", "projection_week_table")
    )


def _sentence_uses_projection(sentence: str) -> bool:
    return _PROJECTION_WORD.search(sentence) is not None and _HISTORY_WORD.search(sentence) is None


def _index_rows(rows: list[dict[str, Any]]) -> tuple[dict[str, float], set[float]]:
    by_date: dict[str, float] = {}
    weeks: set[float] = set()
    for row in rows:
        by_date[str(row["date"])] = float(row["balance"])
        if row.get("week") is not None:
            try:
                weeks.add(float(row["week"]))
            except (TypeError, ValueError):
                pass
    return by_date, weeks


def date_balance_problems(answer: str, figures: dict[str, Any]) -> list[str]:
    """E-09: every date stated with a balance is that row of the one week table."""
    has_history = _has_list(figures, "balance_history")
    has_projection = _has_list(figures, "projection_from_open_invoices")
    named_lists = has_history or has_projection
    history = _history_rows(figures)
    projection = _projection_rows(figures)
    legacy = figures.get("week_table") or []
    if not isinstance(legacy, list):
        legacy = []
    status = week_table_status(figures)
    references = reference_amounts(figures)
    problems: list[str] = []
    for sentence in _SENTENCE.split(answer or ""):
        if not sentence.strip() or not _BALANCE_WORD.search(sentence):
            continue
        if _CHANGE_WORD.search(sentence):
            continue
        if _sentence_uses_projection(sentence) and projection:
            rows = projection
        elif named_lists:
            rows = history if has_history else projection
        else:
            rows = history
        by_date, weeks = _index_rows(rows)
        # A date that is only in the other table (a projection week end written
        # without "projected", or the reverse) is checked against that table's row.
        # The tables do not share dates, so history and projection are still not mixed.
        other = history if rows is projection else projection
        other_by_date, other_weeks = _index_rows(other)
        for date, balance in other_by_date.items():
            by_date.setdefault(date, balance)
        weeks |= other_weeks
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
            if named_lists:
                for date in dates:
                    problems.append(f"{date} is not a date in the week table.")
            elif status == "incomplete":
                _note_incomplete(problems)
            else:
                problems.append(
                    "The answer gives a date and a balance, but there is no week table."
                )
            continue
        usable: list[str] = []
        for date in dates:
            if date not in by_date:
                if not named_lists and _date_row_is_incomplete(legacy, date):
                    _note_incomplete(problems)
                else:
                    problems.append(f"{date} is not a date in the week table.")
                continue
            usable.append(date)
            expected = by_date[date]
            if not amounts or not any(within_rounding(amount, expected) for amount in amounts):
                problems.append(
                    f"{date} is not paired with its week-table balance of {expected:.2f}."
                )
        for amount in amounts:
            if not usable:
                continue
            # "35 375 on 2026-10-31, above the 20 000 covenant": a reference figure
            # in the same sentence is not a claim about that date's balance.
            if any(within_rounding(amount, ref) for ref in references):
                continue
            if not any(within_rounding(amount, by_date[date]) for date in usable):
                problems.append(f"{amount:.2f} is not the balance of the date in that sentence.")
    return problems


def _lowest_value(rows: list[dict[str, Any]]) -> float | None:
    if not rows:
        return None
    return min(float(row["balance"]) for row in rows)


def _monthly_cash_min(figures: dict[str, Any]) -> float | None:
    """Lowest month-end cash in the monthly reports, when they are in the figures."""
    reports = figures.get("monthly_reports")
    months = reports.get("months") if isinstance(reports, dict) else None
    values: list[float] = []
    for month in months if isinstance(months, list) else []:
        if not isinstance(month, dict):
            continue
        sheet = month.get("balance_sheet")
        assets = sheet.get("assets") if isinstance(sheet, dict) else None
        cash = _as_float(assets.get("cash")) if isinstance(assets, dict) else None
        if cash is not None:
            values.append(cash)
    return min(values) if values else None


def lowest_balance_problems(answer: str, figures: dict[str, Any]) -> list[str]:
    """Lowest history balance is ``balance_history`` only. Projection uses its own list.

    The lowest month-end cash in the monthly reports is also a correct answer to
    "lowest cash", since it is a figure from a different table.
    """
    monthly_min = _monthly_cash_min(figures)
    history = _normalized_rows(figures.get("balance_history") or [])
    projection = _normalized_rows(figures.get("projection_from_open_invoices") or [])
    history_min = _lowest_value(history)
    projection_min = _lowest_value(projection)
    projection_problem = (
        None if projection_min is None else f"The lowest projection balance is {projection_min:.2f}."
    )
    history_problem = (
        None
        if history_min is None
        else (
            f"The lowest history balance is {history_min:.2f}. "
            "It comes from balance history, not the projection."
        )
    )
    everywhere = numbers_outside_dates(answer or "")
    problems: list[str] = []
    for sentence in _SENTENCE.split(answer or ""):
        if not sentence.strip() or _LOWEST_WORD.search(sentence) is None:
            continue
        amounts = numbers_outside_dates(sentence)
        if _sentence_uses_projection(sentence):
            expected, problem = projection_min, projection_problem
        else:
            expected, problem = history_min, history_problem
        if expected is None or problem is None:
            continue
        if any(within_rounding(amount, expected) for amount in amounts):
            continue
        # "The lowest point is -80,610 on 2026-11-21" names no table. Either table's
        # real low is then a correct answer; the date check ties it to its row.
        names_a_table = _HISTORY_WORD.search(sentence) or _PROJECTION_WORD.search(sentence)
        if not names_a_table and any(
            within_rounding(amount, low)
            for amount in amounts
            for low in (history_min, projection_min)
            if low is not None
        ):
            continue
        if (
            monthly_min is not None
            and not _sentence_uses_projection(sentence)
            and any(within_rounding(amount, monthly_min) for amount in amounts)
        ):
            continue
        # A heading or "the lowest was on May 9" has no amount of its own; the
        # amount may be on the next line. It must still be somewhere in the answer.
        if not amounts and any(within_rounding(amount, expected) for amount in everywhere):
            continue
        if problem not in problems:
            problems.append(problem)
    return problems


def ungrounded_number_problems(answer: str, figures: dict[str, Any]) -> list[str]:
    """E-10: every number is a figure or a derived diff, sum, or min/max.

    Derived values use the same rounding tolerance as a figure.
    """
    problems: list[str] = []
    for number, is_percent, hedged, falling in _amounts_in_context(answer or ""):
        if is_percent and percent_in_figures(number, figures):
            continue
        if hedged and hedged_round_in_figures(number, figures):
            continue
        # "Fell by 140 679" or "a loss of 16 139" states a negative figure in words.
        if falling and number > 0 and number_in_figures(-number, figures):
            continue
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


def _monthly_cash_values(figures: dict[str, Any]) -> list[float]:
    reports = figures.get("monthly_reports")
    months = reports.get("months") if isinstance(reports, dict) else None
    values: list[float] = []
    for month in months if isinstance(months, list) else []:
        sheet = month.get("balance_sheet") if isinstance(month, dict) else None
        assets = sheet.get("assets") if isinstance(sheet, dict) else None
        cash = _as_float(assets.get("cash")) if isinstance(assets, dict) else None
        if cash is not None:
            values.append(cash)
    high = figures.get("highest_month_end_cash")
    if isinstance(high, dict) and _as_float(high.get("cash")) is not None:
        values.append(float(high["cash"]))
    return values


def highest_balance_problems(answer: str, figures: dict[str, Any]) -> list[str]:
    """"Highest / best cash" must name the real highest point of a table.

    The highest weekly history balance, the highest projected balance, and the
    highest month-end cash are all correct answers; any other amount is not.
    """
    history = _normalized_rows(figures.get("balance_history") or [])
    projection = _normalized_rows(figures.get("projection_from_open_invoices") or [])
    highs = [max(float(r["balance"]) for r in rows) for rows in (history, projection) if rows]
    month_values = _monthly_cash_values(figures)
    if month_values:
        highs.append(max(month_values))
    weekly = figures.get("highest_weekly_cash")
    if isinstance(weekly, dict) and _as_float(weekly.get("balance")) is not None:
        highs.append(float(weekly["balance"]))
    if not highs:
        return []
    everywhere = numbers_outside_dates(answer or "")
    for sentence in _SENTENCE.split(answer or ""):
        if not sentence.strip() or _HIGHEST_WORD.search(sentence) is None:
            continue
        # Only claims about cash; "the best month for sales" is another figure.
        if _CASH_WORD.search(sentence) is None:
            continue
        amounts = numbers_outside_dates(sentence)
        pool = amounts or everywhere
        if not pool:
            continue
        if any(within_rounding(amount, high) for amount in pool for high in highs):
            continue
        best = max(highs)
        return [f"The highest cash balance is {best:.2f}; the answer names a different amount."]
    return []


_SPECIAL_INVESTMENT_NOT_IN_CASH = re.compile(
    r"not (shown|reflected|part of (the )?cash|in (the )?cash)"
    r"|ei (näy|vaikuta|ole mukana)[^.]{0,30}kass"
    r"|kassassa ei näy|ei näy kassassa",
    re.IGNORECASE,
)


def special_investment_problems(answer: str, figures: dict[str, Any]) -> list[str]:
    """A special investment is paid out of cash, so an answer must not say it is absent."""
    if not figures.get("special_investment_eur"):
        return []
    if _SPECIAL_INVESTMENT_NOT_IN_CASH.search(answer or ""):
        return ["Answer says the special investment is not in cash, but it is paid out of cash."]
    return []


def check_answer(answer: str, figures: dict[str, Any]) -> list[str]:
    """E-12: problems for E-09, E-10, and E-11. Empty means the answer may be shown."""
    return [
        *date_balance_problems(answer, figures),
        *lowest_balance_problems(answer, figures),
        *highest_balance_problems(answer, figures),
        *ungrounded_number_problems(answer, figures),
        *field_name_problems(answer, figures),
        *special_investment_problems(answer, figures),
    ]


def require_displayable_answer(answer: str, figures: dict[str, Any]) -> str:
    problems = check_answer(answer, figures)
    if problems:
        raise AnswerRejected(problems, answer)
    return answer


def answer_for_display(answer: str, figures: dict[str, Any]) -> tuple[str, list[str]]:
    """Compare view: a rejected answer is replaced before it is written out."""
    problems = check_answer(answer, figures)
    if problems:
        return WITHHELD_ANSWER, problems
    return answer, []
