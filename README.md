# Rules vs LLMs Take-Home Assignment — Fire AI

Two systems, each built three ways, measured, and defended:

- **Project A — Income-tax engine** (`project_a/`): salary-only Indian income tax for FY 2024-25 (AY 2025-26) under old and new regimes, rupee-exact, then migrated to FY 2025-26 (AY 2026-27) Finance Act 2025 changes. Built as (a) hand-coded rules, (b) LLM-compiled rules, (c) LLM at query time, plus a plain-language input parser with clarifying questions.
- **Project B — Data-quality checks** (`project_b/`): 12 corruption types injected into NYC 311 Service Requests (2023), detected by declarative rules, statistical/ML detectors, and LLM review, combined into a hybrid pipeline and projected to 50M rows/day.

> **Status:** **Stages 1–3 complete** — Project A (income-tax engine) built three ways, measured for FY 2024-25 and migrated to FY 2025-26, with final design in `RESULTS_A.md`, `DECISION_MATRIX.md` (Project A rows), and structured-output prompts/schemas in `prompts/` and `schemas/`. Next: Stage 4 (Project B).

## Setup

```powershell
python -m pip install -r requirements.txt
python -m playwright install chromium   # only needed to re-run official-calculator checks
copy .env.example .env                   # add GEMINI_API_KEY (primary), OPENAI_API_KEY (optional fallback)
```

## Planned single-command reproduction

```powershell
python reproduce.py --project all --live     # runs tests + experiments + regenerates results
python reproduce.py --project a --offline    # replays cached LLM responses (after Stage 2)
```

## Deliverables map

| Deliverable | Path |
|---|---|
| PRD | `PRD.md` |
| Project A code | `project_a/` |
| Project A results | `RESULTS_A.md` (Stage 3) |
| Project B code | `project_b/` |
| Project B results | `RESULTS_B.md` (Stage 5) |
| Decision matrix | `DECISION_MATRIX.md` (Stage 6) |
| AI usage note | `AI_USAGE.md` (Stage 6) |
| Reproducibility | `reproduce.py` |

## Working stages

0. Scaffolding & tooling
1. Project A: official rule pack, 200+ tax cases, 30+ official-calculator checks, 50 language cases, hand-coded engine
2. Project A: LLM-compiled rules, query-time LLM, plain-language parser, baseline measurements
3. Project A: FY 2025-26 migration, `RESULTS_A.md`, final design
4. Project B: raw profile, injector, rule & statistical/ML detectors
5. Project B: LLM review, hybrid pipeline, full measurements, `RESULTS_B.md`, scale design
6. Final integration, `reproduce.py`, `DECISION_MATRIX.md`, `AI_USAGE.md`
