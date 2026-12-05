"""The machine a benchmark ran on (work order: speed and resources, hardware).

What the software can see is recorded as is. ``PAYLOQ_HARDWARE_NOTE`` lets the
person running the benchmark describe the machine in their own words (for example
"MacBook Pro M3, 36 GB, Docker limit 24 GB"), because inside a container the
processor name and the real memory are not always visible.
"""

from __future__ import annotations

import json
import os
import platform
import urllib.request
from pathlib import Path
from typing import Any


def _cpu_name() -> str | None:
    try:
        text = Path("/proc/cpuinfo").read_text(encoding="utf-8", errors="replace")
    except OSError:
        text = ""
    for line in text.splitlines():
        key, _, value = line.partition(":")
        if key.strip().lower() in {"model name", "hardware", "cpu model"} and value.strip():
            return value.strip()
    return platform.processor() or None


def _memory_gb() -> float | None:
    try:
        text = Path("/proc/meminfo").read_text(encoding="utf-8")
    except OSError:
        return None
    for line in text.splitlines():
        if line.startswith("MemTotal:"):
            parts = line.split()
            try:
                return round(int(parts[1]) / 1024**2, 1)
            except (IndexError, ValueError):
                return None
    return None


def _ollama_version(host: str) -> str | None:
    try:
        with urllib.request.urlopen(f"{host.rstrip('/')}/api/version", timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except Exception:  # noqa: BLE001
        return None
    return str(data.get("version")) if isinstance(data, dict) and data.get("version") else None


def machine_details(host: str, *, gpu_used: bool | None = None) -> dict[str, Any]:
    """What is known about the machine. Missing values stay None."""
    return {
        "note": os.environ.get("PAYLOQ_HARDWARE_NOTE", "").strip() or None,
        "processor": _cpu_name(),
        "architecture": platform.machine() or None,
        "cpu_cores": os.cpu_count(),
        "memory_gb_visible": _memory_gb(),
        "operating_system": platform.system() or None,
        "model_server": "Ollama",
        "model_server_version": _ollama_version(host),
        "gpu_used": gpu_used,
    }
