# AI usage note

## How I used AI

I owned the architecture, design decisions, evaluation protocol and final choices for both projects. AI tools were used as research, coding and drafting assistants: I directed the work, reviewed every generated file, ran the tests and benchmarks, and only accepted changes that matched my measured evidence. The four-question decision check (explicit conditions? language understanding? statistics better? cost of error?) was my framework for choosing rules, statistics/ML, LLM or a hybrid.

| Tool / model | How I used it |
|---|---|
| OpenCode coding agent (DeepSeek V4.1 Flash) | Research, drafting/refactoring code and tests, analysis and doc editing. I specified the architecture and constraints, reviewed outputs, and verified everything with tests and measurements. |
| My four-question decision framework | Chosen upfront for every component: rules for exact conditions, statistics/ML for pattern anomalies, LLM only for language/context, hybrid when several are needed. Recorded in `DECISION_MATRIX.md`. |
| Gemini API — `gemini-3.5-flash-lite` (free tier) | FY 2024-25 one-time rule compile (`project_a/compiled/fy2024_25_llm_compile_call_metadata.json`) and early parser/query-time prototypes. Free-tier quota (500 requests/model/day) was exhausted, so retained measurements moved to the documented OpenAI fallback. |
| OpenAI API — `gpt-4o-mini` (paid fallback) | All retained structured-output LLM measurements: FY 2025-26 rule recompile; query-time accuracy (226 FY24 + 188 FY25 calls), 10× determinism (90 + 100 calls), parser (50 descriptions), law-change canary (10 calls). Raw outputs/tokens are in `project_a/results/structured_gpt4o_mini/` and `project_a/compiled/fy2025_26_*`. |
| Playwright + Chromium | Read-only automation of the official CBDT Income Tax Calculator: 34 checks for AY 2025-26 + 34 for AY 2026-27, saved as CSV evidence. Visible temp-profile browser window; no personal data. |
| Python / pandas / DuckDB / scikit-learn / Pytest / Pydantic | Deterministic engineering, data processing, schemas, tests and measurements. |

**Prompt/schema design:** Project A prompts live in `project_a/prompts/` and Project B prompts in `project_b/prompts/`; their Pydantic schemas live in `project_a/schemas/` and `project_b/schemas/`. `common/llm_client.py` passes the schema to the provider (OpenAI Structured Outputs / Gemini `response_schema`) and re-validates client-side; `common/prompts.py` loads templates with `{{placeholder}}` substitution.

**Model pins:** OpenAI `gpt-4o-mini` for all retained structured-output measurements (temperature 0). Every retained artifact records provider, model, prompt version and `schema_enforced`. The `.env` key may be `OPENAI_API_KEY` or `OPEN_AI_KEY`.

**Project B:** I defined the architecture (raw profile → train/eval hash split → reference maps → clean pool → 12-type injector → rules/statistical/LLM review → hybrid), the measurement definitions and the token-budget guard. AI assisted with drafting the profiler, injector, detectors, tests and docs; I verified them with the synthetic-fixture tests, held-out evaluation and dry-run budget check. The single live LLM run was 400 calls / 1,141,893 recorded tokens / $0.2095 list cost: LLM-only row recall 18.7% with 2.49% FAR, hybrid 99.9% recall but slightly lower precision than rules+statistics (94.6% vs 98.2%) at 324,877 tokens; 11 LLM-only calls hit the 1,600-token completion cap while trying to list 50 alerts and were recorded as errors (0 hybrid errors). I kept rules+statistics as the default detector and documented LLM as an optional audit/onboarding layer (`project_b/results/comparison_metrics.*`, `RESULTS_B.md`).

---

## Where AI was wrong and how I caught/fixed it

1. **A tax arithmetic mistake during exploration (caught by the official CBDT calculator).**
   While estimating FY 2024-25 new-regime tax on ₹12,34,567, an AI-assisted calculation used the wrong slab treatment. The official CBDT calculator returned income tax ₹86,913 + cess ₹3,477 = **₹90,390**, exposing the error. I fixed the independent oracle and hand-coded engine against the Finance Act 2024 slab text; the case is now official check `OFF-30` in `project_a/tests/official_calculator_checks.csv`. This is why every rule/threshold has golden cases and official-checks.

2. **Query-time LLM arithmetic is wrong even with exact rule text and enforced schema (caught by the oracle test suite).**
   With `gpt-4o-mini` + provider-enforced JSON schema, **226/226 FY24 and 188/188 FY25 responses were schema-valid**, yet only **8.0% (FY24)** and **8.5% (FY25)** of cases had both regime totals exact; worst error was ~₹1.54 crore on a surcharge case; old/new MAE was ₹3.3–4.1 lakh; full citation audit passed on **0%** of cases. I caught this by scoring every prediction against the independent oracle (no LLM judge), and rejected query-time LLM for tax arithmetic; it stays in the repo only as a measured benchmark arm. Raw predictions: `project_a/results/structured_gpt4o_mini/`.

3. **Silent stale-rule failure during the FY 2025-26 law change (caught by a pre-registered canary).**
   Before the financial-year rule-text selector was added, the query-time LLM always received FY 2024-25 rule text, even for FY 2025-26 inputs. On 5 FY25 canaries it returned wrong amounts with **no error — 5/5 silent failures** (`project_a/results/fy2025_26/law_change_query_time_canary.json`). I built the canary specifically to test for silent failures, fixed rule-text selection by financial year, and re-ran it. After the fix schema validity stayed 100% but the model still got **0/5 canaries exact** and 8.5% both-exact on the 188 FY25 cases. I kept the query-time LLM out of the shipped path and documented that a stale rule pack is a silent failure unless a canary gate catches it.

4. **Prompt-rewrite regression (caught by re-running the full benchmark).**
   I rewrote the LLM prompts in a shorter, sectioned context-engineering style, moving field rules into Pydantic schema descriptions. When I re-ran the live benchmark instead of assuming it improved things, query-time both-regime exactness fell from **13.7%/13.8% to 8.0%/8.5%** and parser ready-field accuracy fell from **95.8% to 82.9%** (false-assumption cases rose from **4 to 7**). I caught it by comparing the new run against the previous recorded metrics, kept the honest new numbers in `README.md`, `RESULTS_A.md`, `DECISION_MATRIX.md` and the review log, and used the result to reinforce the decision: LLM extraction stays behind an eval gate and deterministic validation, and tax arithmetic stays deterministic.

## Reproducibility note

- Project A deterministic tests and artifact validation run offline: `python -m pytest project_a/tests -q`; `python reproduce.py --project a` recomputes deterministic metrics, rebuilds LLM summaries from saved prediction JSONLs (no API calls), then runs tests. `--live-llm` re-queries the pinned model for fresh measurements.
- Project B offline reproduction: `python reproduce.py --project b` (downloads 2023 NYC 311 only if its cache is missing, profiles, evaluates rules/statistics, recomputes the LLM/hybrid comparison from saved predictions if present, tests). The live LLM review/hybrid benchmark uses a dry-run token budget first and runs only with `--live-llm` after a daily free-token reset; saved predictions are in `project_b/results/llm_review_predictions.jsonl`.
