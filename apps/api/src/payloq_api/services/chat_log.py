"""Every question asked of the virtual accountant on a run, kept next to the run's files.

The log lives in ``<artifact_dir>/chat_history.json`` so the run page, every browser
tab and the run PDF show the same questions. Withheld and failed questions are kept
too, with the reason, so nothing a user asked disappears.
"""

from __future__ import annotations

import json
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

CHAT_LOG_NAME = "chat_history.json"
_MAX_ENTRIES = 500
_LOCK = threading.Lock()


def _path(artifact_dir: str | Path) -> Path:
    return Path(artifact_dir) / CHAT_LOG_NAME


def load_chat_log(artifact_dir: str | Path | None) -> list[dict[str, Any]]:
    if not artifact_dir:
        return []
    path = _path(artifact_dir)
    if not path.is_file():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    items = raw.get("items") if isinstance(raw, dict) else raw
    return [item for item in (items or []) if isinstance(item, dict)]


def append_chat_entry(artifact_dir: str | Path | None, entry: dict[str, Any]) -> dict[str, Any]:
    """Add one question (answered, withheld or failed) and return the stored entry."""
    stored = {
        "id": uuid.uuid4().hex[:12],
        "at": datetime.now(UTC).isoformat(),
        **entry,
    }
    if not artifact_dir:
        return stored
    with _LOCK:
        items = load_chat_log(artifact_dir)
        items.append(stored)
        items = items[-_MAX_ENTRIES:]
        path = _path(artifact_dir)
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(
            json.dumps({"items": items}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        tmp.replace(path)
    return stored


def clear_chat_log(artifact_dir: str | Path | None) -> None:
    if not artifact_dir:
        return
    with _LOCK:
        _path(artifact_dir).unlink(missing_ok=True)
