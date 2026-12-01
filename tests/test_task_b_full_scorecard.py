"""A1: matrix lists the scorecard models, and the script dry-run prints the real command."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PULL_TAGS = (
    "mistral:7b",
    "phi3:mini",
    "gemma2:2b",
    "gemma2:9b",
    "llama3.1:8b",
    "hf.co/gaianet/FinGPT-MT-Llama-3-8B-LoRA-GGUF:Q4_K_M",
)
BENCH_LINE = (
    "PAYLOQ_OLLAMA_TIMEOUT=600 uv run payloq bench "
    "--config benchmarks/matrix.task_b.json --out runs/benchmark_task_b_full "
    "--judge --spotcheck"
)


def test_matrix_lists_named_models_and_cloud_reference() -> None:
    matrix = json.loads((REPO / "benchmarks" / "matrix.task_b.json").read_text(encoding="utf-8"))
    tags = {row.get("model") for row in matrix["models"]}
    for tag in PULL_TAGS:
        assert tag in tags
    cloud = next(row for row in matrix["models"] if row.get("tier") == "cloud_reference")
    assert cloud["adapter"] == "anthropic"
    assert cloud["model"] == "claude-sonnet-5-5"
    assert matrix["judge"]["adapter"] == "anthropic"
    assert matrix["judge"]["model"] == "claude-sonnet-5-5"
    assert matrix["judge"]["enabled"] is False


def test_dry_run_prints_real_command() -> None:
    result = subprocess.run(
        ["bash", "scripts/run_task_b_full_scorecard.sh", "--dry-run"],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "dry-run" in result.stdout
    assert BENCH_LINE in result.stdout
    for tag in PULL_TAGS:
        assert f"docker compose --profile ollama exec ollama ollama pull {tag}" in result.stdout
    assert "No API call" in result.stdout


def test_dry_run_does_not_print_api_keys() -> None:
    env = os.environ.copy()
    env["PAYLOQ_CLOUD_BENCH"] = "1"
    env["OPENROUTER_API_KEY"] = "sk-or-v1-fake-OPENROUTER-not-real"
    env["ANTHROPIC_API_KEY"] = "sk-ant-fake-TESTKEY-not-real"
    result = subprocess.run(
        ["bash", "scripts/run_task_b_full_scorecard.sh", "--dry-run"],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )
    assert result.returncode == 0, result.stderr
    combined = result.stdout + result.stderr
    assert "sk-or-v1-fake-OPENROUTER-not-real" not in combined
    assert "sk-ant-fake-TESTKEY-not-real" not in combined
    assert "OPENROUTER_API_KEY" in result.stdout
    assert "ANTHROPIC_API_KEY" not in combined
    assert "anthropic/claude-sonnet-5.5" in result.stdout
    assert "The key is not printed." in result.stdout


def test_dry_run_with_only_anthropic_key_stays_unarmed() -> None:
    env = os.environ.copy()
    env["PAYLOQ_CLOUD_BENCH"] = "1"
    env["ANTHROPIC_API_KEY"] = "sk-ant-fake-TESTKEY-not-real"
    env.pop("OPENROUTER_API_KEY", None)
    result = subprocess.run(
        ["bash", "scripts/run_task_b_full_scorecard.sh", "--dry-run"],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )
    assert result.returncode == 0, result.stderr
    combined = result.stdout + result.stderr
    assert "sk-ant-fake-TESTKEY-not-real" not in combined
    assert "ANTHROPIC_API_KEY" not in combined
    assert "Cloud judge is not armed." in result.stdout
    assert "OPENROUTER_API_KEY" in result.stdout


def test_script_aborts_when_judge_flag_missing() -> None:
    env = os.environ.copy()
    env["PAYLOQ_HELP_CMD"] = "printf '%s' 'usage: payloq bench'"
    result = subprocess.run(
        ["bash", "scripts/run_task_b_full_scorecard.sh", "--dry-run"],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )
    assert result.returncode == 1
    assert "missing --judge" in result.stderr
    assert "dry-run" not in result.stdout
