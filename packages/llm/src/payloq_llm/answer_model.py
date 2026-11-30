"""Shared adapter and model names for preset and free-form answers (E-08)."""

from __future__ import annotations

from typing import Any

_MISSING = frozenset({"", "none", "null"})


class ModelUnavailable(ValueError):
    """No real adapter and model are available for an answer."""


def require_named_model(adapter: str | None, model: str | None) -> tuple[str, str]:
    """Preset questions and free-form questions both use this check.

    The names are the real adapter and model. ``none`` is never a name.
    A missing model is an error.
    """
    adapter_name = (adapter or "").strip()
    model_name = (model or "").strip()
    if adapter_name.lower() in _MISSING or model_name.lower() in _MISSING:
        raise ModelUnavailable("No model is available.")
    return adapter_name, model_name


def public_llm_fields(adapter: str | None, model: str | None) -> tuple[str, str | None]:
    """Names safe to show on a run. The word none is never returned."""

    def clean(value: str | None) -> str:
        text = (value or "").strip()
        if text.lower() in _MISSING:
            return ""
        return text

    adapter_name = clean(adapter)
    model_name = clean(model)
    return adapter_name, model_name or None


def resolve_configured_model(settings: Any, *, host: str | None = None) -> tuple[str, str]:
    """Model a preset run records, using the same names as a from-text run.

    When Ollama lists tags, the stored name is one of those tags. When the
    host is down, the configured tag is still a real name. An empty name errors.
    """
    from payloq_llm.adapters import list_ollama_models

    configured = str(getattr(settings, "ollama_model", "") or "").strip()
    host_value = host or getattr(settings, "ollama_host", None)
    payload = list_ollama_models(host_value)
    names = [
        str(row.get("name") or "").strip()
        for row in (payload.get("models") or [])
        if str(row.get("name") or "").strip()
    ]
    if payload.get("available") and names:
        if configured and configured.lower() not in _MISSING:
            stem = configured.split(":", 1)[0]
            for name in names:
                if name == configured or name.split(":", 1)[0] == stem:
                    return require_named_model("ollama", name)
        return require_named_model("ollama", names[0])
    return require_named_model("ollama", configured)
