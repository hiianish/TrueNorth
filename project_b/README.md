# Project B — NYC 311 data-quality checks

Data-quality layer in front of dashboards over NYC 311 Service Requests (`erm2-nwe9`) for calendar year 2023 (3,224,723 rows). This module profiles the real raw data issues, builds a deterministic 12-type corruption injector, implements declarative rule/schema, statistical/ML and LLM review detectors, and combines the winners in a hybrid pipeline with measured detection, false-alarm, cost, throughput and explanation clarity.

LLM review, the hybrid pipeline and the evaluation code are built; the live LLM benchmark is run once (single budgeted run) to populate the comparison artifacts and final write-up.

## Layout

```
project_b/
├── data/
│   ├── download_nyc311.py      # deterministic paged 2023 download + SHA-256 manifest + Parquet cache
│   ├── raw/                    # raw CSV (gitignored)
│   └── cache/                  # Parquet + reference maps (gitignored)
├── profiling/
│   └── profile_raw.py          # real issues in the 2023 data -> results/raw_profile.{json,md}
├── injector/
│   ├── reference.py            # train/eval split, reference maps, clean pool
│   └── injector.py             # 12 deterministic corruption injectors + ground truth
├── detectors/
│   ├── base.py                 # Alert + explanation clarity rubric
│   ├── rules.py                # declarative rules / schema checks for all 12 problems
│   └── statistical.py          # statistical / ML detectors for all 12 problems
├── llm_review.py               # structured-output LLM review detector (prompt builder + response mapper)
├── hybrid.py                   # candidate routing, audit sampling, dedupe, severity, per-batch report
├── prompts/                    # Project B LLM system/user templates + 12 guidance files
├── schemas/                    # LLMReviewAnswer / LLMAlert Pydantic schemas
├── eval/
│   ├── evaluate.py             # rules/statistical benchmark on injected + clean batches
│   └── evaluate_llm.py         # LLM review + hybrid benchmark, token-budget dry run, cached live run
├── tests/                      # fast synthetic-fixture tests + generated-artifact checks
├── results/                    # raw profile, manifest, reference summary, detector + comparison metrics, sample alerts
└── reproduce_b.py              # one-command reproduction
```

## Commands

```powershell
# Full Project B pipeline (offline; no API calls; includes LLM token-budget estimate if no cache yet)
python project_b/reproduce_b.py

# Just the fast unit tests
python -m pytest project_b/tests -q

# LLM review + hybrid evaluation, dry-run token estimate only (no API calls)
python project_b/eval/evaluate_llm.py --estimate-only

# One budgeted live LLM run (after 00:00 UTC reset; refuses if estimate > --max-tokens)
python project_b/eval/evaluate_llm.py --live --concurrency 4

# Recompute comparison metrics from the saved LLM prediction cache (no API calls)
python project_b/eval/evaluate_llm.py --recompute

# Shared command from the repo root (add --live-llm for the single live run)
python reproduce.py --project b
```

## LLM review budget plan (not yet run)

- Model: OpenAI `gpt-4o-mini` (`--provider openai --model gpt-4o-mini`), structured outputs with `LLMReviewAnswer`.
- Planned calls: **400** = 240 LLM-only review calls + 160 hybrid candidate/audit calls.
- Dry-run estimate: **1,224,130 tokens** (conservative prompt chars/4 × 1.15 + 300 output tokens/call) — well under the 2.5M/day cap; `--max-tokens` default 2,250,000 refuses live runs above that margin.
- LLM-only: 4 batch-level problems reviewed on every injected + clean control batch summary (80 calls); 8 row-level problems reviewed on stratified panels (all injected rows + 50 clean rows per batch/control; 160 calls; actual reviewed-row counts are reported, no extrapolation hidden).
- Hybrid: rules + statistics run on every batch; row-level LLM reviews rule/stat disagreement rows + a deterministic 20-row random audit sample; batch-level LLM is called only when rule and statistical batch verdicts disagree.
- Cache: `results/llm_review_predictions.jsonl`; dry-run budget: `results/llm_budget.json`.

Raw data and cache files are gitignored; the small manifest, profile, metrics and sample alerts are under `project_b/results/`.

## Split and leakage control

- 70% train split / 30% held-out split keyed by `hash(unique_key)` (DuckDB hash; recorded in `results/reference_summary.json`).
- Reference maps and statistical/ML models use the train split only.
- Evaluation batches are sampled from the clean held-out pool.

## What is evaluated

- 10 injected batches × 5,000 rows per problem type at a 1% row-level rate (structural/batch issues one mutation per batch) + 10 clean control batches.
- Row-level problems: detection = injected rows flagged / injected rows; FAR = clean rows flagged / clean rows.
- Batch-level problems (renamed/dropped column, column type change, date-format switch, null spike): detection = injected batches flagged / injected batches; FAR = clean control batches flagged / clean control batches.
- Cost is $0 API for both families; compute cost is estimated at $0.04/vCPU-hour from measured laptop throughput.
