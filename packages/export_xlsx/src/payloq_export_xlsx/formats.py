"""Number and date styles for the files people open (Excel and CSV).

The JSON files always keep plain numbers and ISO dates: the app reads them.
"""

from __future__ import annotations

from datetime import date

DATE_STYLES = ("iso", "fi", "en")
NUMBER_STYLES = ("fi", "en")


def fmt_date(value: str | None, style: str = "iso") -> str | None:
    """``2026-11-21`` as ISO, Finnish (21.11.2026) or English (21/11/2026)."""
    if not value or style == "iso":
        return value
    try:
        day = date.fromisoformat(str(value)[:10])
    except ValueError:
        return value
    if style == "fi":
        return f"{day.day}.{day.month}.{day.year}"
    return f"{day.day:02d}/{day.month:02d}/{day.year}"


def fmt_month(value: str | None, style: str = "iso") -> str | None:
    """``2026-10`` as ISO, Finnish (10/2026) or English (Oct 2026)."""
    if not value or style == "iso":
        return value
    try:
        year, month = (int(part) for part in str(value)[:7].split("-"))
    except ValueError:
        return value
    if style == "fi":
        return f"{month}/{year}"
    return f"{date(year, month, 1):%b %Y}"


def csv_separator(number_style: str) -> str:
    """Finnish CSV uses a decimal comma, so its columns are split by semicolons."""
    return ";" if number_style == "fi" else ","


def fmt_number(value: object, number_style: str = "fi") -> str:
    """Numbers without thousands separators, with the style's decimal mark."""
    if value is None:
        return ""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return str(value)
    text = f"{value:.2f}" if isinstance(value, float) else str(value)
    return text.replace(".", ",") if number_style == "fi" else text
