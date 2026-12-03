"""How long cash lasts at its recent pace. Code calculates; nothing here is a forecast."""

from __future__ import annotations

from collections.abc import Sequence

# Months of month-end cash used for the recent pace.
RUNWAY_WINDOW_MONTHS = 6


def average_monthly_cash_fall(
    month_end_cash: Sequence[float],
    window: int = RUNWAY_WINDOW_MONTHS,
    one_off_outflows: Sequence[float] | None = None,
) -> float:
    """Average fall per month over the last ``window`` months. Negative when cash grew.

    ``one_off_outflows`` (one value per month, aligned with ``month_end_cash``) are
    left out of the pace: a single machine purchase is not a monthly trend.
    """
    values = [float(v) for v in month_end_cash]
    if len(values) < 2:
        return 0.0
    span = min(window, len(values) - 1)
    fall = values[-1 - span] - values[-1]
    if one_off_outflows:
        outflows = [float(v or 0.0) for v in one_off_outflows][-span:]
        fall -= sum(outflows)
    return fall / span


def months_of_cash_left(
    month_end_cash: Sequence[float],
    window: int = RUNWAY_WINDOW_MONTHS,
    one_off_outflows: Sequence[float] | None = None,
) -> float | None:
    """Months until cash reaches zero if it keeps falling at the recent pace.

    None when cash is not falling or is already at or below zero.
    """
    values = [float(v) for v in month_end_cash]
    if not values or values[-1] <= 0:
        return None
    fall = average_monthly_cash_fall(values, window, one_off_outflows)
    if fall <= 0:
        return None
    return round(values[-1] / fall, 1)
