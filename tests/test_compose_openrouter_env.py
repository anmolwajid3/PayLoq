"""The api service must receive OPENROUTER_API_KEY at container create time.

A project .env is interpolation input only. Compose does not copy it into
the container unless this file names the variable.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_compose_passes_openrouter_key_into_api() -> None:
    text = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    api = text.split("\n  api:\n", 1)[1].split("\n  web:\n", 1)[0]
    assert "env_file:" not in api
    assert 'OPENROUTER_API_KEY: "${OPENROUTER_API_KEY:-}"' in api
    assert "ANTHROPIC_API_KEY" not in api
