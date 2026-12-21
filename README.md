# Liquidity Lab

Synthetic Finnish SME financial scenarios for local experimentation.

**Rule:** code calculates the figures; the language model only extracts parameters and interprets those figures. Everything is fictional. MIT licensed.

## Quick start (Mac)

Checkout lives at `~/Desktop/PayLoq`.

```bash
cd ~/Desktop/PayLoq
git checkout main
git pull
docker compose --profile ollama up --build -d
```

Then open http://localhost:5173 and sign in with `payloq` / `payloq`.

API docs: http://localhost:8000/docs

Pull models into Compose Ollama so they appear under Generate:

```bash
cd ~/Desktop/PayLoq
docker compose --profile ollama exec ollama ollama pull qwen2.5:7b
docker compose --profile ollama exec ollama ollama pull llama3.2:3b
docker compose --profile ollama exec ollama ollama pull qwen2.5:3b
docker compose --profile ollama exec ollama ollama pull llama3.2:1b
docker compose --profile ollama exec ollama ollama list
```

## What you can do

- **Generate** a pack from a preset or from natural-language text (Ollama models only in the UI)
- **Compare** several local models on the same code-built figures
- **Browse** runs and scenarios, export PDF / Excel
- **Chat** about a run using the same model that built it
- **Company data** upload (session-only) for situation reports

## CLI (optional)

Needs Python 3.12+ and [uv](https://docs.astral.sh/uv/).

```bash
cd ~/Desktop/PayLoq
uv sync
uv run payloq generate --scenario cash_critical --out out/cash_critical
uv run payloq validate out/cash_critical
uv run payloq list-scenarios
```

Built-in scenarios: `good`, `weak`, `cash_critical`.

## Cloud bench judge (Mac)

The bench judge is `claude-sonnet-5-5`. It is the only judge, and it is not a compare candidate. Nothing is sent unless you set both of these in the same shell at `~/Desktop/PayLoq`:

- `PAYLOQ_CLOUD_BENCH=1`
- `OPENROUTER_API_KEY` — your OpenRouter Pro key

The call uses OpenRouter's chat completions API and the slug `anthropic/claude-sonnet-5.5`. That slug is the OpenRouter name for the same judge. It is not a second model in the scorecard. The bench reads `OPENROUTER_API_KEY` only.

Do not write the key into a file in this repo, and do not commit it. CI runs mocked tests only and does not call OpenRouter.

The Scorecards page does not use this shell flag. Live judging there stays off until a signed-in user turns it on in the app.

```bash
cd ~/Desktop/PayLoq
export PAYLOQ_CLOUD_BENCH=1
export OPENROUTER_API_KEY="your-openrouter-key"
```

Approve the cost estimate in [docs/task-b-full-scorecard.md](docs/task-b-full-scorecard.md) before that export. Then run the full scorecard script from that doc.

## Docs

| Doc | Topic |
| --- | --- |
| [docs/ollama-mac.md](docs/ollama-mac.md) | Mac Ollama / Compose |
| [docs/evaluation.md](docs/evaluation.md) | Benchmark / scorecard |
| [docs/task-b-full-scorecard.md](docs/task-b-full-scorecard.md) | Full Task B scorecard on Mac |
| [docs/spotcheck-sampling.md](docs/spotcheck-sampling.md) | Human spot-check sample |
| [docs/schema.md](docs/schema.md) | Pack schema |
| [docs/app-windows.md](docs/app-windows.md) | Windows / Docker Desktop |
| [docs/ollama-windows.md](docs/ollama-windows.md) | Windows Ollama |

## Layout

```
apps/api          FastAPI + DB
apps/web          Vite + React UI (FI/EN)
apps/cli          `payloq` CLI
packages/         schemas, generator, validate, llm, benchmark, export
scenarios/        built-in presets
tests/
docker-compose.yml
```

## Accounting entries and finer format controls

Both optional work-order items are in place. On Generate, open **Advanced: amount and format of the data**:

- **Accounting entries**: a double-entry journal calculated by code from the monthly reports (`accounting_entries.json`, an Excel tab, and `accounting_entries.csv` when CSV is on). The checks confirm every entry balances and the journal ties to the income statement and balance sheet. Switch it off to leave it out.
- **Amount**: number of open invoices (10–60; empty = 15–25 from the seed), weeks of cash history (8–104, default 26) and weeks of cash forecast (6–13, default 8). The checks use the chosen numbers.
- **Files**: JSON is always written (the app reads it); Excel and CSV are optional.
- **Format**: number style for CSV (Finnish `1234,56` with `;`, or English `1234.56` with `,`) and date style for Excel and CSV (`2026-11-21`, `21.11.2026` or `21/11/2026`).

The defaults produce exactly what earlier versions produced. The choices are saved in `input.json` under `options.output`, so a run can be repeated.

## Deferred

### Liquidity Lab server deploy (PL-10)

Deploying this PoC onto Payloq's servers is deferred (PL-10). The machine to use now is the local checkout at `~/Desktop/PayLoq`.

A hosted version on Fly.io is prepared (`fly.api.toml`, `fly.web.toml`, `docs/deploy-fly.md`). It is not deployed yet, and it refuses to start with the demo login.

## License

MIT — see [LICENSE](LICENSE).
