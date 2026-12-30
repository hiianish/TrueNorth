# Project B — NYC 311 data-quality checks

Data-quality layer in front of dashboards over NYC 311 Service Requests (`erm2-nwe9`) for calendar year 2023 (**3,224,723 rows**). It profiles the real data, builds a deterministic 12-type corruption injector, detects problems with **rules**, **statistical/ML** and **LLM review**, combines them in a hybrid pipeline, and measures detection, false alarms, cost, throughput and explanation clarity.

## Structure

```
project_b/
├── common.py               # shared constants, 12 problem names, NYC bounds, regexes, phrase lists
├── data/download_nyc311.py # paged 2023 download, SHA-256 manifest, Parquet cache
├── profiling/              # profile_raw.py → real raw-data issues
├── injector/               # reference.py (split, reference maps, clean pool) + injector.py (12 defects)
├── detectors/              # base.py (Alert), rules.py, statistical.py
├── llm_review.py           # structured-output LLM review detector
├── hybrid.py               # candidate routing, audit sample, dedupe, severity, per-batch report
├── prompts/                # LLM system/user templates + per-problem guidance
├── schemas/                # LLMReviewAnswer / LLMAlert Pydantic schema
├── eval/                   # evaluate.py (rules/stats) + evaluate_llm.py (LLM/hybrid, budget, cached live)
├── tests/                  # fast synthetic-fixture tests + artifact checks
├── results/                # manifest, raw profile, metrics, sample alerts, budget
└── reproduce_b.py          # one-command reproduction
```

## Commands

```powershell
# From repo root — full offline pipeline (no API calls; includes LLM budget estimate if no cache)
python project_b/reproduce_b.py

# Tests only
python -m pytest project_b/tests -q

# LLM review + hybrid: dry-run budget only (no API calls)
python project_b/eval/evaluate_llm.py --estimate-only

# Single budgeted live LLM run (after daily free-token reset)
python project_b/eval/evaluate_llm.py --live --concurrency 4

# Recompute comparison metrics from saved predictions (no API calls)
python project_b/eval/evaluate_llm.py --recompute

# Shared entry point
python reproduce.py --project b
```

Raw CSV, Parquet cache and reference maps stay under `data/raw/` and `data/cache/` (gitignored). Small artifacts stay in `results/`.

## Current measured results

Raw profile: **2,344** extra exact duplicate business rows, **4,313** closed-before-created rows, **1,842** ZIP/borough mismatches, **48,579** missing coordinate pairs, **88,431** status/resolution contradictions, **109,223** phone/email-like rows, plus missingness and null-spike candidates in [`results/raw_profile.md`](results/raw_profile.md).

Evaluation: 10 injected batches × 5,000 rows per problem at 1% row rate + 10 clean control batches; 70/30 hash split (reference maps/models use train only).

| Problem | Rule detect / FAR | Statistical detect / FAR |
|---|---|---|
| Renamed/dropped column | 100% / 0% | 100% / 0% |
| Column type change | 100% / 0% | 100% / 0% |
| Date format switch | 100% / 0% | 100% / 0% |
| Lat/lon swapped | 100% / 0% | 100% / 0% |
| Exact duplicates | 100% / 0% | 100% / 0% |
| Near duplicates | 50% / 0.04% | 98.6% / 0.04% |
| Null spike by agency | 100% / 0% | 100% / 0% |
| Closed before created | 100% / 0% | 100% / 0% |
| ZIP vs borough | 100% / 0% | 100% / 0% |
| Complaint vs Descriptor | 100% / 0% | 85% / 0% |
| Resolution vs Status | 100% / 0% | 100% / 0% |
| PII in free text | 72.4% / 0% (regex: phone/email only) | 100% / 0.03% |

Full table with throughput, compute cost per million rows and explanation clarity: [`results/detector_metrics.md`](results/detector_metrics.md); examples: [`results/sample_alerts.json`](results/sample_alerts.json).

## LLM review + hybrid results

- Model: OpenAI `gpt-4o-mini`, structured output `LLMReviewAnswer`; prompts in `prompts/`, schema in `schemas/`.
- Live run: **400 calls, 1,141,893 recorded tokens, $0.2095 list cost** (11 LLM-only calls hit the 1,600-token output cap on 50-alert panels and were recorded as errors; hybrid had 0 errors).
- LLM-only: row-level recall **18.7%** / FAR **2.49%**; batch-level detection 100% but 25% FAR (null spike flagged every clean batch).
- Hybrid: row-level recall **99.9%**, precision **94.6%**, FAR **0.029%**; rules+stats: recall **99.9%**, precision **98.2%**, FAR **0.009%**, $0 API. LLM adds cost/false positives without recall gain on this dataset.
- Artifacts: `results/comparison_metrics.md` / `.json`, `results/llm_review_predictions.jsonl`, `results/hybrid_sample_alerts.json`, `results/llm_budget.json`.
- Full report with real issues, comparison table and 50M rows/day scale design: **[../RESULTS_B.md](../RESULTS_B.md)**.
