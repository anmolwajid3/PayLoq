"""Installed models the user can choose for the benchmark, grouped by size and purpose."""

from __future__ import annotations

from typing import Any

from payloq_benchmark.lineup import SLOT_LABELS, parameters_billion, slot_of
from payloq_llm.adapters import list_ollama_models

from payloq_api.services.model_compare import is_judge_model

GROUP_ORDER = ("small", "mid", "finance", "other")
OTHER_LABELS = ("Other models", "Muut mallit")


def installed_models(host: str) -> dict[str, Any]:
    """Every installed chat model with its group, size and size on disk."""
    payload = list_ollama_models(host)
    models: list[dict[str, Any]] = []
    for item in payload.get("models") or []:
        name = str(item.get("name") or "")
        if not name or is_judge_model(name):
            continue
        size = item.get("parameter_size")
        slot = slot_of(name, size) or "other"
        en, fi = SLOT_LABELS.get(slot, OTHER_LABELS)
        disk = item.get("size")
        models.append(
            {
                "model": name,
                "group": slot,
                "group_label_en": en,
                "group_label_fi": fi,
                "parameters_billion": parameters_billion(name, size),
                "disk_gb": round(float(disk) / 1024**3, 2)
                if isinstance(disk, (int, float))
                else None,
            }
        )
    models.sort(
        key=lambda m: (
            GROUP_ORDER.index(m["group"]),
            m["parameters_billion"] if m["parameters_billion"] is not None else 99.0,
            m["model"],
        )
    )
    return {
        "server_reachable": bool(payload.get("available")),
        "models": models,
        "groups": [
            {
                "group": group,
                "label_en": SLOT_LABELS.get(group, OTHER_LABELS)[0],
                "label_fi": SLOT_LABELS.get(group, OTHER_LABELS)[1],
            }
            for group in GROUP_ORDER
        ],
    }
