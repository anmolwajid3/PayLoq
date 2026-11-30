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

The bench judge is the cloud reference `claude-sonnet-5-5`. It is not a compare candidate, and it is not a local model. The matrix also has a comparison row labelled `cloud reference`, which is excluded from the local recommendation.

On the Mac, the live call goes through OpenRouter (OpenRouter Pro). The request uses OpenRouter's chat completions API and the slug `anthropic/claude-sonnet-5.5`. That slug is OpenRouter's name for this judge. The scorecard still records `claude-sonnet-5-5`. Thinking is mandatory for this model, so the request leaves effort unset (Anthropic's default, high), sets `reasoning.exclude` so the bench reads the answer, and uses `max_tokens` 8192 because thinking and the reply share that budget.

The script prints this planning ceiling before the bench command. No API call is made to produce it. Rates are Sonnet-class public rates (3 USD/MTok input, 15 USD/MTok output, 0.92 USD to EUR), with token ceilings above a typical pack prompt. This is not an OpenRouter invoice. Sonnet 5.5 thinks on every request, so a live bill can be higher than this ceiling.

```text
Judge calls: 36 (12 local models x 3 scenarios). The cloud reference is not judged. The stub is not judged.
Cloud comparison calls: 20 (3 scenarios x 6 calls, plus 2 task1 extras).
Input tokens (ceiling): 347500
Output tokens (ceiling): 20460
Estimated cost: 1.2414 EUR (1.3494 USD).
```

Do not set the environment variables below until you approve this estimate. Without the flag and a key, the judge and the cloud reference row are skipped, and nothing is sent.

`PAYLOQ_CLOUD_BENCH=1`

`OPENROUTER_API_KEY` is the primary key. It is read from the environment. Do not write the key into a file in this repo, and do not commit it.

`ANTHROPIC_API_KEY` is an optional alternate when you have a direct Anthropic key and `OPENROUTER_API_KEY` is unset. If both keys are set, OpenRouter is used. Do not write that key into a file either.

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

After you approve the estimate, export the flag and your OpenRouter key in the same shell before that script. Replace the placeholder with the key from your OpenRouter account. Do not commit the shell history or a dotenv file.

```bash
cd ~/Desktop/PayLoq
export PAYLOQ_CLOUD_BENCH=1
export OPENROUTER_API_KEY="your-openrouter-key"
```
