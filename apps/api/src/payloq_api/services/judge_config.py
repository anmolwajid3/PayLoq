"""Saved judge model and prompt for the next comparison.

The key stays in the environment. This file stores the catalog id and, when
the reviewer edited it, the instruction prefix. It does not store a secret.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from payloq_benchmark.judge import (
    DEFAULT_JUDGE_INSTRUCTIONS,
    judge_catalog,
    resolve_judge,
)
from payloq_benchmark.ranking import JUDGE_WIRE


class JudgeConfigError(ValueError):
    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


def config_path(artifact_dir: Path) -> Path:
    return Path(artifact_dir) / "scorecards" / "judge_config.json"


def pins_path(artifact_dir: Path) -> Path:
    return Path(artifact_dir) / "scorecards" / "qa_pins.json"


def load_config(artifact_dir: Path) -> dict[str, Any]:
    stored = _read(config_path(artifact_dir))
    wire = str(stored.get("wire_model") or JUDGE_WIRE)
    try:
        spec = resolve_judge(wire)
    except ValueError:
        spec = resolve_judge(None)
    custom = stored.get("custom_prompt")
    if not isinstance(custom, str) or not custom.strip():
        custom = None
    include = stored.get("include_preferences")
    return {
        "wire_model": spec["wire_model"],
        "name": spec["name"],
        "label": spec["label"],
        "custom_prompt": custom,
        "include_preferences": True if include is None else bool(include),
    }


def save_config(
    artifact_dir: Path,
    *,
    wire_model: str | None = None,
    prompt: str | None = None,
    reset_prompt: bool = False,
    include_preferences: bool | None = None,
    prompt_set: bool = False,
) -> dict[str, Any]:
    current = load_config(artifact_dir)
    if wire_model is not None:
        try:
            spec = resolve_judge(wire_model)
        except ValueError as exc:
            raise JudgeConfigError(str(exc)) from exc
        current["wire_model"] = spec["wire_model"]
        current["name"] = spec["name"]
        current["label"] = spec["label"]
    if reset_prompt:
        current["custom_prompt"] = None
    elif prompt_set:
        text = (prompt or "").strip()
        if not text or text == DEFAULT_JUDGE_INSTRUCTIONS.strip():
            current["custom_prompt"] = None
        else:
            if len(text) > 8000:
                raise JudgeConfigError("Judge prompt is too long.")
            current["custom_prompt"] = text
    if include_preferences is not None:
        current["include_preferences"] = bool(include_preferences)
    _write(
        config_path(artifact_dir),
        {
            "wire_model": current["wire_model"],
            "custom_prompt": current["custom_prompt"],
            "include_preferences": current["include_preferences"],
        },
    )
    return current


def public_judge(artifact_dir: Path, findings: list[str] | None = None) -> dict[str, Any]:
    """Fields the Scorecards and Spot-check pages share."""
    current = load_config(artifact_dir)
    base = current["custom_prompt"] or DEFAULT_JUDGE_INSTRUCTIONS
    return {
        "judge_catalog": judge_catalog(),
        "judge_prompt": base,
        "judge_prompt_custom": current["custom_prompt"] is not None,
        "include_preferences": current["include_preferences"],
        "preferences": [{"text": item} for item in (findings or [])],
        "judge_name": current["name"],
        "judge_label": current["label"],
        "judge_wire": current["wire_model"],
    }


def race_judge_settings(
    artifact_dir: Path | None, findings: list[str] | None = None
) -> tuple[str, str | None, str | None]:
    """Model name, instruction prefix, and provider slug for one race.

    The provider slug is omitted when it is the default Sonnet wire id so the
    OpenRouter adapter keeps its recorded identity.
    """
    if artifact_dir is None:
        spec = resolve_judge(None)
        return spec["name"], None, None
    current = load_config(artifact_dir)
    base = current["custom_prompt"] or DEFAULT_JUDGE_INSTRUCTIONS
    notes = [item.strip() for item in (findings or []) if str(item).strip()]
    instructions: str | None = None
    if current["custom_prompt"] or (current["include_preferences"] and notes):
        instructions = base.rstrip()
        if current["include_preferences"] and notes:
            lines = "\n".join(f"- {item}" for item in notes)
            instructions = (
                f"{instructions}\n\n"
                "Human spot-check findings to weigh. Do not invent figures.\n"
                f"{lines}"
            )
    provider = current["wire_model"]
    if provider == JUDGE_WIRE:
        provider = None
    return current["name"], instructions, provider


def write_pins(artifact_dir: Path, pins: dict[str, str]) -> None:
    cleaned = {
        str(key): str(value)
        for key, value in pins.items()
        if str(key).strip() and str(value).strip()
    }
    _write(pins_path(artifact_dir), {"pins": cleaned})


def pin_for(artifact_dir: Path, scenario_id: str | None) -> str | None:
    key = str(scenario_id or "").strip()
    if not key:
        return None
    raw = _read(pins_path(artifact_dir))
    pins = raw.get("pins") if isinstance(raw.get("pins"), dict) else raw
    if not isinstance(pins, dict):
        return None
    value = pins.get(key)
    if not isinstance(value, str) or not value.strip():
        return None
    return value.strip()


def _read(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return raw if isinstance(raw, dict) else {}


def _write(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
