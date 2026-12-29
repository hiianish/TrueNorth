# TrueNorth — Rules vs LLMs, Measured

Two systems built and measured to decide **when deterministic rules are enough, when statistical/ML methods fit, and when an LLM earns its cost**:

- **Project A — Income-tax engine:** salary-only Indian income tax for FY 2024-25 and FY 2025-26, old vs new regime, built three ways (hand-coded rules, LLM at query time, LLM-compiled rules), plus a plain-language parser with clarifying questions.
- **Project B — NYC 311 data-quality layer:** profile real 2023 NYC 311 issues, inject 12 controlled corruption types, detect them with rules, statistical/ML and LLM review, and combine the winners in a hybrid pipeline.

The decision framework: explicit conditions → **rules**; unusual patterns → **statistics/ML**; meaning and context → **LLM**; several capabilities needed → **hybrid**. Every choice is measured, not assumed.

## Project A — Income-tax engine

| Implementation | Exact answers | Deterministic 10× | Mean latency | Cost / 1,000 requests | Clause-traced |
|---|---|---|---|---|---|
| Hand-coded rules | **414 / 414 (100%)** | Yes | **0.40 ms** | **$0** API | **100%** |
| LLM-compiled rules (reviewed, runs offline) | **414 / 414 (100%)** | Yes | **0.62 ms** | **$0** API | **100%** |
| LLM at query time (`gpt-4o-mini`, structured output) | **8.0%** FY24 / **8.5%** FY25 | 11% / 20% of cases identical | 5.5–5.7 s | ~$0.78–0.80 | Full audit pass 0% / 0% |

- **68 / 68** official CBDT calculator checks match; **50** plain-language descriptions evaluated; structured outputs guarantee JSON shape, not tax correctness.
- Details: **[RESULTS_A.md](RESULTS_A.md)** · component choices: **[DECISION_MATRIX.md](DECISION_MATRIX.md)** · module guide: **[project_a/README.md](project_a/README.md)**.

## Project B — NYC 311 data-quality layer

- Full 2023 dataset: **3,224,723 rows** (NYC Open Source `erm2-nwe9`).
- Raw profile finds real issues (exact duplicates, invalid date order, ZIP/borough mismatches, status/resolution contradictions, PII-like patterns, missing coordinates, null-rate anomalies).
- Evaluation: 10 injected batches × 5,000 rows per problem at 1% row rate + 10 clean controls; 70/30 hash split so reference maps/models never see evaluation rows.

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
| PII in free text | 72.4% / 0% (phone/email regex only) | 100% / 0.03% |

LLM review and hybrid pipeline code are implemented with a single-run token budget (400 calls, ~1.22M estimated tokens; see `project_b/results/llm_budget.json`); the live comparison writes `project_b/results/comparison_metrics.md`.

Details: **[project_b/README.md](project_b/README.md)** · metrics: **[project_b/results/detector_metrics.md](project_b/results/detector_metrics.md)** · raw findings: **[project_b/results/raw_profile.md](project_b/results/raw_profile.md)**.

## What's in the repository

| Path | Purpose |
|---|---|
| `project_a/` | Income-tax engine: 3 implementations, parser, rule packs, tests, results |
| `project_b/` | NYC 311 data-quality module: profiler, injector, detectors, hybrid, tests, results |
| `common/` | Shared LLM client (structured outputs, retries, token accounting), pricing, prompt loader |
| `RESULTS_A.md` | Project A comparison tables, FY 2025-26 change log, final design |
| `DECISION_MATRIX.md` | Component → rule / statistical / LLM / hybrid with measured evidence |
| `AI_USAGE.md` | AI tools used and real failures caught during development |
| `PRD.md` | Requirements for both projects |
| `reproduce.py` | One-command reproduction entry point |

## Quick start

```powershell
python -m pip install -r requirements.txt

# Project A (offline: recompute measurements, rebuild summaries, test)
python reproduce.py --project a

# Project B (offline: profile, references, rule/statistical evaluation, tests)
python reproduce.py --project b

# Tests only
python -m pytest project_a/tests -q
python -m pytest project_b/tests -q
```

Requires Python 3.10+. API keys live in `.env` (never committed); see `.env.example`. Raw NYC data is downloaded on demand and gitignored.
