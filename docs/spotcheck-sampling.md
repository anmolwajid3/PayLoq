# Spot-check sampling

Human review uses a sample of interpretation rows. The sampler picks rows from `spotcheck.csv`. The same seed always selects the same row ids.

## Row id

The id is `model`, `scenario_id`, and `question`, joined with `|`. The model answer is not part of the id, so a new answer does not change which rows are sampled.

## Selection

For seed `S` and id `R`, the row is kept when `sha256(f"{S}|{R}")` as an integer, modulo `every`, is 0. The default `every` is 3. Order of the input file does not change the set of ids.

## Columns

The output uses the same columns as `payloq_benchmark.spotcheck.SPOTCHECK_HEADERS`:

| Column | Filled by the sampler |
| --- | --- |
| `batch_id`, `model`, `scenario_id`, `question`, `model_answer` | copied from the source row |
| `code_interpretation_score`, `fi_quality_score`, `judge_score` | copied from the source row |
| `reviewer_factual_0_1` | empty |
| `reviewer_understandable_0_1` | empty |
| `reviewer_no_invented_causes_0_1` | empty |
| `reviewer_fi_quality_0_1` | empty |
| `reviewer_notes`, `reviewed_by`, `reviewed_at` | empty |

Fill the `reviewer_*` columns by hand. Rubric text is in the spot-check README written next to a bench run.

## Command

```bash
cd ~/Desktop/PayLoq
uv run python scripts/sample_spotcheck.py runs/benchmark_task_b_full/spotcheck.csv --seed 42 --out runs/benchmark_task_b_full/spotcheck_sample.csv
```
