"""Planning cost for one full Task B scorecard that uses the cloud reference.

No network. Rates and token ceilings live next to the adapter. The figure is
an approval ceiling, not an OpenRouter or Anthropic invoice. Live Sonnet 5.5
calls think on every request, so a real bill can sit above this ceiling.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from payloq_llm.cloud_anthropic import (
    CLOUD_REFERENCE_MODEL,
    CLOUD_USD_PER_MTOK_INPUT,
    CLOUD_USD_PER_MTOK_OUTPUT,
    CLOUD_USD_TO_EUR,
    estimate_call_cost_eur,
)

# Planning ceilings per call. Pack summaries are small; these sit above a
# typical prompt so the approval number is not a lower bound.
JUDGE_INPUT_TOKENS = 8_000
JUDGE_OUTPUT_TOKENS = 400
EXTRACT_INPUT_TOKENS = 2_500
EXTRACT_OUTPUT_TOKENS = 800
PROBE_INPUT_TOKENS = 2_000
PROBE_OUTPUT_TOKENS = 80
INTERPRET_INPUT_TOKENS = 8_000
INTERPRET_OUTPUT_TOKENS = 500
EXTRA_INPUT_TOKENS = 2_000
EXTRA_OUTPUT_TOKENS = 600


def find_repo_root(start: Path | None = None) -> Path:
    seeds: list[Path] = []
    if start is not None:
        seeds.append(Path(start))
    seeds.append(Path.cwd())
    seeds.append(Path(__file__).resolve())
    seen: set[Path] = set()
    for seed in seeds:
        for candidate in [seed, *seed.parents]:
            if candidate in seen:
                continue
            seen.add(candidate)
            matrix = candidate / "benchmarks" / "matrix.task_b.json"
            if matrix.is_file():
                return candidate
    raise FileNotFoundError("benchmarks/matrix.task_b.json not found")


def estimate_full_scorecard(start: Path | None = None) -> dict[str, Any]:
    """Call counts and EUR ceiling for ``benchmarks/matrix.task_b.json``.

    The judge scores local Ollama cells only. The cloud reference row is a
    comparison cell and is not judged. The stub cell is not judged.
    """
    root = find_repo_root(start)
    matrix = json.loads(
        (root / "benchmarks" / "matrix.task_b.json").read_text(encoding="utf-8")
    )
    models = list(matrix.get("models") or [])
    scenarios = list(matrix.get("scenarios") or [])
    local = [m for m in models if str(m.get("adapter")) == "ollama"]
    cloud = [
        m
        for m in models
        if str(m.get("adapter")) in {"anthropic", "cloud"}
        or str(m.get("tier")) == "cloud_reference"
    ]
    extras_path = root / "benchmarks" / "task1_extra_descriptions.json"
    n_extras = 0
    if extras_path.is_file():
        n_extras = len(json.loads(extras_path.read_text(encoding="utf-8")))
    from payloq_benchmark.graders import DEFAULT_PROBES

    n_probes = len(DEFAULT_PROBES)
    n_scenarios = len(scenarios)
    n_local = len(local)
    judge_calls = n_local * n_scenarios
    calls_per_cloud_scenario = 1 + n_probes + 1
    cloud_scenario_calls = len(cloud) * n_scenarios * calls_per_cloud_scenario
    cloud_extra_calls = len(cloud) * n_extras

    input_tokens = (
        judge_calls * JUDGE_INPUT_TOKENS
        + len(cloud) * n_scenarios * EXTRACT_INPUT_TOKENS
        + len(cloud) * n_scenarios * n_probes * PROBE_INPUT_TOKENS
        + len(cloud) * n_scenarios * INTERPRET_INPUT_TOKENS
        + cloud_extra_calls * EXTRA_INPUT_TOKENS
    )
    output_tokens = (
        judge_calls * JUDGE_OUTPUT_TOKENS
        + len(cloud) * n_scenarios * EXTRACT_OUTPUT_TOKENS
        + len(cloud) * n_scenarios * n_probes * PROBE_OUTPUT_TOKENS
        + len(cloud) * n_scenarios * INTERPRET_OUTPUT_TOKENS
        + cloud_extra_calls * EXTRA_OUTPUT_TOKENS
    )
    total_eur = estimate_call_cost_eur(input_tokens, output_tokens)
    total_usd = round(
        (input_tokens / 1_000_000) * CLOUD_USD_PER_MTOK_INPUT
        + (output_tokens / 1_000_000) * CLOUD_USD_PER_MTOK_OUTPUT,
        4,
    )
    return {
        "live_call": False,
        "model": CLOUD_REFERENCE_MODEL,
        "matrix": "benchmarks/matrix.task_b.json",
        "n_local_models": n_local,
        "n_cloud_models": len(cloud),
        "n_scenarios": n_scenarios,
        "n_probes": n_probes,
        "n_task1_extras": n_extras,
        "judge_calls": judge_calls,
        "cloud_scenario_calls": cloud_scenario_calls,
        "cloud_extra_calls": cloud_extra_calls,
        "cloud_reference_judged": False,
        "stub_judged": False,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "usd_per_mtok_input": CLOUD_USD_PER_MTOK_INPUT,
        "usd_per_mtok_output": CLOUD_USD_PER_MTOK_OUTPUT,
        "usd_to_eur": CLOUD_USD_TO_EUR,
        "total_usd": total_usd,
        "total_eur": total_eur,
        "rates_note": (
            "Planning ceiling using Sonnet-class public rates "
            "(3 USD/MTok input, 15 USD/MTok output, 0.92 USD to EUR). "
            "Not an OpenRouter or Anthropic invoice and not a live call. "
            "OpenRouter Sonnet 5.5 always thinks, so a live bill can be higher."
        ),
    }


def format_full_scorecard_estimate(start: Path | None = None) -> str:
    est = estimate_full_scorecard(start)
    return "\n".join(
        [
            "Cloud reference cost estimate for the full Task B scorecard.",
            "No API call is made to produce this estimate.",
            f"Model: {est['model']}",
            (
                "Rates: "
                f"{est['usd_per_mtok_input']:.2f} USD/MTok input, "
                f"{est['usd_per_mtok_output']:.2f} USD/MTok output, "
                f"{est['usd_to_eur']:.2f} USD to EUR."
            ),
            est["rates_note"],
            (
                f"Judge calls: {est['judge_calls']} "
                f"({est['n_local_models']} local models x {est['n_scenarios']} scenarios). "
                "The cloud reference is not judged. The stub is not judged."
            ),
            (
                f"Cloud comparison calls: {est['cloud_scenario_calls'] + est['cloud_extra_calls']} "
                f"({est['n_scenarios']} scenarios x "
                f"{1 + est['n_probes'] + 1} calls, plus {est['n_task1_extras']} task1 extras)."
            ),
            f"Input tokens (ceiling): {est['input_tokens']}",
            f"Output tokens (ceiling): {est['output_tokens']}",
            f"Estimated cost: {est['total_eur']:.4f} EUR ({est['total_usd']:.4f} USD).",
            (
                "Do not set PAYLOQ_CLOUD_BENCH=1 or OPENROUTER_API_KEY "
                "(ANTHROPIC_API_KEY is an optional alternate) "
                "until this estimate is approved. The judge stays off without the flag and a key."
            ),
        ]
    )
