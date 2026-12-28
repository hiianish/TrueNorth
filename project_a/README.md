# Project A — Income-tax engine (FY 2024-25 + FY 2025-26)

Salary-only Indian income-tax engine for resident individuals. It computes tax under the old and new regimes, recommends the cheaper regime with reasons, and traces every rupee amount to an official clause.

## Implementations

| Label | Code | How it works | LLM at runtime? |
|---|---|---|---|
| Hand-coded rules | `engine/hand_coded.py` + `engine/config/fy2024_25_hand_written_rules.json` | Versioned JSON config authored by us + explicit Python formulas + clause-tagged trace | No |
| LLM-compiled rules | `compiled/compile_rules_with_llm.py` → `compiled/rules/fy2024_25_llm_written_rules_REVIEWED.json`; runtime `engine/compiled_runtime.py` | Gemini compiled the official rule text into executable rule JSON once; reviewed in `compiled/fy2024_25_hand_review_of_llm_written_rules.md`; generic deterministic interpreter runs it | No |
| LLM at query time | `llm_query_time/engine.py` | Every request sends the official rule text + input to Gemini and asks for both regimes, citations and reasons as strict JSON | Yes |

**Where prompts and schemas live (single place):**
- All prompt templates: **`prompts/`** (see `prompts/README.md`) — loaded via `common/prompts.py`.
- All Pydantic structured-output schemas: **`schemas/`** (see `schemas/README.md`) — provider-enforced + client-validated by `common/llm_client.py`.

**Naming convention (who wrote what):**
- `*_hand_written_rules.json` — rule JSON written by hand (implementation A config).
- `*_llm_written_rules_RAW.json` — raw rule JSON returned by the LLM compile call, before review.
- `*_llm_written_rules_REVIEWED.json` — reviewed/finalized version of the LLM-written rules used at runtime.
- `*_llm_compile_call_metadata.json` — metadata of the LLM compile API call (tokens, latency, raw text).
- `*_hand_review_of_llm_written_rules.md` — hand-written review log for the LLM output.
- `official_source_texts/` — plain-text extracts of official government sources (no PDFs/binaries).
- `fy2024_25/rule_text.md` — curated official rule text supplied to the LLM.

Plain-language input is handled by `parser/extractor.py`: LLM extraction + deterministic validation/clarification layer. A ready parse feeds the deterministic engine; missing/ambiguous/contradictory inputs return targeted clarifying questions instead of guesses.

## Layout

```
prompts/project_a/          # ALL prompt templates (compile, query-time, parser) — single place
schemas/project_a/          # ALL Pydantic structured-output schemas — single place
project_a/
├── rules/                  # official sources, clause map, FY24 + FY25 rule texts (LLM inputs), official_source_texts/
├── engine/
│   ├── schema.py           # Pydantic TaxInput / RegimeResult / TaxResult / TraceStep
│   ├── hand_coded.py       # Implementation A + deterministic interpreter
│   ├── compiled_runtime.py # Implementation C runtime
│   └── config/             # hand-written rule configs for FY 2024-25 and FY 2025-26
├── compiled/               # LLM compile script, raw/reviewed rule files (both years), call metadata, review logs
├── llm_query_time/         # Implementation B
├── parser/                 # plain-language extractor + clarification rules
├── tests/                  # 414 structured cases, 68 official-calculator checks, 50 language cases, canaries, unit tests
├── scripts/                # benchmarks, parser evaluation, Task 5 canary/migration, summarizers
├── results/                # raw predictions + summaries (Stage 2, structured Stage 3, Task 5 logs)
└── cli.py                  # python -m project_a.cli calc / parse
```

Results: **`RESULTS_A.md`** (comparison, Task 5 change log, final design) and `project_a/results/stage3_summary.md`. Run `python reproduce.py --project a --skip-tests` to rebuild summaries from saved artifacts.

## Run

```powershell
# Fast, no network: full test suite (226 structured cases + unit tests + recorded official checks)
python -m pytest project_a/tests -q

# Deterministic baseline measurements (hand-coded + compiled rules)
python project_a/scripts/benchmark_baseline.py

# Live LLM measurements (Gemini free tier; slow due to rate limits)
python project_a/scripts/benchmark_query_time.py --phase accuracy --concurrency 3
python project_a/scripts/benchmark_query_time.py --phase determinism --concurrency 3
python project_a/scripts/evaluate_parser.py --concurrency 2

# Recompute summaries from saved raw predictions (no API calls)
python project_a/scripts/benchmark_query_time.py --phase recompute-accuracy
python project_a/scripts/benchmark_query_time.py --phase recompute-determinism
python project_a/scripts/evaluate_parser.py --recompute
python project_a/scripts/summarize_stage2.py

# Official calculator cross-check (opens ONE visible Chromium window; ~2-3 minutes)
python project_a/tests/check_official_cases.py
```

## Baseline results (FY 2024-25)

See `project_a/results/stage2_summary.md` for the generated comparison table (accuracy, 10× determinism, latency, cost/1,000, clause traceability, parser metrics). `RESULTS_A.md` (Stage 3) will contain the final comparison including the FY 2025-26 migration and the ≤2-page final design.

## Key design notes

- **Model pin:** Gemini `gemini-3.5-flash-lite` (free tier), temperature 0, raw responses saved to JSONL.
- **Cost reporting:** actual free-tier spend is $0; list-price cost uses official Gemini pricing (`common/pricing.py`, retrieved 2026-12-28).
- **Rounding:** matches the official CBDT calculator's rupee-level line rounding (half-up). Section 288B's separate nearest-₹10 rule for amounts payable is documented in `rules/README.md`.
- **No silent changes:** FY 2025-26 migration is protected by canary tests (`tests/test_fy2025_26_canaries.py`), including 3 simulated partial-update mutants that must be caught; query-time LLM stale-rule canary evidence is in `results/fy2025_26/task5_query_time_canary.json`.
- **Structured outputs:** every LLM component now passes its Pydantic schema to the provider (OpenAI Structured Outputs / Gemini `response_schema`) and re-validates client-side; `schema_enforced` is recorded in artifacts. See `schemas/README.md` and `prompts/README.md`.
