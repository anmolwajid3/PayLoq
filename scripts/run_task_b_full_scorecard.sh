#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

DRY_RUN=0
if [[ "${1:-}" == "--dry-run" ]]; then
  DRY_RUN=1
elif [[ $# -gt 0 ]]; then
  echo "usage: $0 [--dry-run]" >&2
  exit 2
fi

if [[ -n "${PAYLOQ_HELP_CMD:-}" ]]; then
  help_text="$(eval "$PAYLOQ_HELP_CMD" 2>&1)" || {
    echo "abort: could not read payloq bench help" >&2
    exit 1
  }
else
  help_text="$(uv run payloq bench --help 2>&1)" || {
    echo "abort: payloq bench --help failed" >&2
    exit 1
  }
fi

if [[ "$help_text" != *"--judge"* ]]; then
  echo "abort: payloq bench is missing --judge" >&2
  exit 1
fi
if [[ "$help_text" != *"--spotcheck"* ]]; then
  echo "abort: payloq bench is missing --spotcheck" >&2
  exit 1
fi

echo "Full scorecard cloud-judge cost estimate (no API call):"
uv run python -c 'from payloq_benchmark.cloud_cost import format_full_scorecard_estimate; print(format_full_scorecard_estimate())'

if [[ -n "${PAYLOQ_CLOUD_BENCH:-}" && -n "${ANTHROPIC_API_KEY:-}" ]]; then
  echo "Cloud judge is armed: PAYLOQ_CLOUD_BENCH and ANTHROPIC_API_KEY are set. The bench command will call Anthropic."
else
  echo "Cloud judge is not armed. The bench command skips the judge and the cloud reference row. No Anthropic call."
fi

PULLS=(
  "mistral:7b"
  "phi3:mini"
  "gemma2:2b"
  "gemma2:9b"
  "llama3.1:8b"
  "hf.co/gaianet/FinGPT-MT-Llama-3-8B-LoRA-GGUF:Q4_K_M"
)

commands=()
for tag in "${PULLS[@]}"; do
  commands+=("docker compose --profile ollama exec ollama ollama pull ${tag}")
done
commands+=("PAYLOQ_OLLAMA_TIMEOUT=600 uv run payloq bench --config benchmarks/matrix.task_b.json --out runs/benchmark_task_b_full --judge --spotcheck")

if [[ "$DRY_RUN" -eq 1 ]]; then
  echo "dry-run"
  for cmd in "${commands[@]}"; do
    printf '%s\n' "$cmd"
  done
  exit 0
fi

for tag in "${PULLS[@]}"; do
  docker compose --profile ollama exec ollama ollama pull "$tag"
done
export PAYLOQ_OLLAMA_TIMEOUT=600
uv run payloq bench --config benchmarks/matrix.task_b.json --out runs/benchmark_task_b_full --judge --spotcheck
