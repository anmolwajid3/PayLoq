# Full Task B scorecard

Run this on the Mac checkout at `~/Desktop/PayLoq`. It pulls the remaining Ollama tags and runs `benchmarks/matrix.task_b.json`. It does not pull or score models in CI.

The script checks that `payloq bench` accepts `--judge` and `--spotcheck`. If either flag is missing, it aborts. `--dry-run` prints the pull commands and the bench command and does not start Ollama.

Tags the script pulls:

- `mistral:7b`
- `phi3:mini`
- `gemma2:2b`
- `gemma2:9b`
- `llama3.1:8b`
- `hf.co/gaianet/FinGPT-MT-Llama-3-8B-LoRA-GGUF:Q4_K_M`

Other matrix tags are scored only when they are already pulled. Unpulled cells are skipped.

## Cost estimate before any cloud judging

The bench judge is the cloud reference `claude-sonnet-5-5` (Anthropic). It is not a compare candidate, and it is not a local model. The matrix also has a comparison row labelled `cloud reference`, which is excluded from the local recommendation.

The script prints this planning ceiling before the bench command. No API call is made to produce it. Rates are Sonnet-class public rates (3 USD/MTok input, 15 USD/MTok output, 0.92 USD to EUR), with token ceilings above a typical pack prompt. This is not an Anthropic invoice.

```text
Judge calls: 36 (12 local models x 3 scenarios). The cloud reference is not judged. The stub is not judged.
Cloud comparison calls: 20 (3 scenarios x 6 calls, plus 2 task1 extras).
Input tokens (ceiling): 347500
Output tokens (ceiling): 20460
Estimated cost: 1.2414 EUR (1.3494 USD).
```

Do not set the environment variables below until you approve this estimate. Without both variables the judge and the cloud reference row are skipped, and nothing is sent to Anthropic.

`PAYLOQ_CLOUD_BENCH=1`

`ANTHROPIC_API_KEY` is read from the environment. Do not write the key into a file in this repo, and do not commit it.

## Dry run

```bash
cd ~/Desktop/PayLoq
./scripts/run_task_b_full_scorecard.sh --dry-run
```

## Full run

```bash
cd ~/Desktop/PayLoq
git checkout main
git pull origin main
docker compose --profile ollama up --build -d
./scripts/run_task_b_full_scorecard.sh
```

After you approve the estimate, export the flag in the same shell before that script. Put the API key in the environment yourself.

```bash
cd ~/Desktop/PayLoq
export PAYLOQ_CLOUD_BENCH=1
```
