# Project A — Income-tax engine (FY 2024-25 baseline; FY 2025-26 added in Stage 3)

Salary-only Indian income-tax engine for resident individuals. It computes tax under the old and new regimes, recommends the cheaper regime with reasons, and traces every rupee amount to an official clause.

## Implementations

| Label | Code | How it works | LLM at runtime? |
|---|---|---|---|
| Hand-coded rules | `engine/hand_coded.py` + `engine/config/fy2024_25_hand_written_rules.json` | Versioned JSON config authored by us + explicit Python formulas + clause-tagged trace | No |
| LLM-compiled rules | `compiled/compile_rules_with_llm.py` → `compiled/rules/fy2024_25_llm_written_rules_REVIEWED.json`; runtime `engine/compiled_runtime.py` | Gemini compiled the official rule text into executable rule JSON once; reviewed in `compiled/fy2024_25_hand_review_of_llm_written_rules.md`; generic deterministic interpreter runs it | No |
| LLM at query time | `llm_query_time/engine.py` | Every request sends the official rule text + input to Gemini and asks for both regimes, citations and reasons as strict JSON | Yes |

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
project_a/
├── rules/                  # official sources, clause map, FY 2024-25 rule text (LLM input), Stage 3 adds FY 2025-26
├── engine/
│   ├── schema.py           # Pydantic TaxInput / RegimeResult / TaxResult / TraceStep
│   ├── hand_coded.py       # Implementation A
│   ├── compiled_runtime.py # Implementation C runtime
│   └── config/             # versioned rule configs (hand-coded baseline)
├── compiled/               # LLM compile script, raw output, review log, reviewed rule JSON
├── llm_query_time/         # Implementation B
├── parser/                 # plain-language extractor + clarification rules
├── tests/                  # 226 structured cases, 34 official-calculator checks, 50 language cases, unit tests
├── scripts/                # baseline benchmarks, query-time benchmark, parser evaluation, summarizer
├── results/                # raw predictions + summaries (artifacts behind RESULTS_A.md)
└── cli.py                  # python -m project_a.cli calc / parse
```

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
- **No silent changes:** tests include `FY2025-26` canary material in `oracle.py` for Stage 3; production code supports only FY 2024-25 until the Stage 3 migration is explicitly applied and measured.
