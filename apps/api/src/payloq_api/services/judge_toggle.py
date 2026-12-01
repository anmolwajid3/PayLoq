"""In-app live-judging switch for the Scorecards product path.

The process starts off. A restart starts off. ``PAYLOQ_CLOUD_BENCH`` does not
change this switch. g1 stores the state; the race control that flips it lands
in g3. The API key is never written here.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime

logger = logging.getLogger("payloq.judge_toggle")

PRODUCT_JUDGE_OFF_REASON = (
    "Live judging is off. A signed-in user turns it on in the app. "
    "It stays off until then. No live call."
)


@dataclass
class _Toggle:
    enabled: bool = False
    updated_by: str | None = None
    updated_at: str | None = None


_state = _Toggle()


def snapshot() -> dict[str, object]:
    return {
        "enabled": _state.enabled,
        "updated_by": _state.updated_by,
        "updated_at": _state.updated_at,
        "resets_on_restart": True,
        "armed_by_shell": False,
    }


def product_judge_enabled() -> bool:
    """True only after an in-app turn-on. The shell flag is ignored."""
    return _state.enabled


def set_live_judging(enabled: bool, *, username: str | None = None) -> dict[str, object]:
    """Record the switch. g3 calls this; g1 does not expose it over HTTP."""
    _state.enabled = bool(enabled)
    _state.updated_by = username
    _state.updated_at = datetime.now(UTC).replace(microsecond=0).isoformat()
    logger.info(
        "judge toggle enabled=%s by=%s at=%s",
        _state.enabled,
        _state.updated_by,
        _state.updated_at,
    )
    return snapshot()


def reset_judge_toggle() -> None:
    """Test and process-start helper. Returns the switch to off."""
    global _state
    _state = _Toggle()
