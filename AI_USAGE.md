# AI usage note

> Project A is complete (Stages 1–3). Project B incidents will be appended in Stages 4–5.

## Tools / models used

| Tool / model | How it was used |
|---|---|
| OpenCode coding agent (DeepSeek V4.1 Flash) | Research, code, tests, analysis, running experiments, reviewing LLM outputs and drafting docs. Every line is in the repo and explainable. |
| Decision framework (ChatGPT screenshots provided by the candidate) | 4-question pre-coding check (explicit conditions? language? statistics? cost if wrong?) + mental model → guided design choices, summarized in `PRD.md` §1.1 and `DECISION_MATRIX.md`. |
| Gemini API — `gemini-3.5-flash-lite` (free tier) | Stage 1–2 baseline LLM measurements: one-time FY 2024-25 rule compile (prompt-only JSON), query-time LLM accuracy/determinism, 50-case parser evaluation. Token/latency/raw outputs saved in `project_a/compiled/fy2024_25_llm_compile_call_metadata.json`, `project_a/results/query_time_baseline/`, `project_a/results/parser_baseline/`. |
| Gemini API — `gemini-3.1-flash-lite` (free tier) | Stage 2 query-time determinism fallback after `gemini-3.5-flash-lite` hit its 500 requests/day free limit (90/90 calls). Disclosed in `stage2_summary.md`. |
| OpenAI API — `gpt-4o-mini` (paid fallback, key provided by candidate) | Stage 3 structured-output LLM runs: FY 2025-26 rule recompile; query-time LLM FY 2024-25 (226) + FY 2025-26 (188) accuracy; 10× determinism (90 + 100 calls); parser 50 descriptions; Task 5 canary (10 calls). Raw outputs/tokens saved under `project_a/results/structured_gpt4o_mini/` and `project_a/compiled/fy2025_26_*`. |
| Playwright + Chromium (automation) | Read-only automation of the official CBDT Income Tax Calculator (`incometaxindia.gov.in/income-tax-calculator`, Act 1961 version): 34 checks for AY 2025-26 + 34 checks for AY 2026-27, saved as CSV/JSON evidence. One visible browser window per run; separate temp profile; no personal data. |
| Python / pandas / scikit-learn / pytest / Pydantic | Deterministic engineering, schemas, tests, data analysis. |

**Prompt/schema centralization:** all prompt templates are in `prompts/` (`prompts/README.md`); all Pydantic structured-output schemas are in `schemas/` (`schemas/README.md`). `common/llm_client.py` passes the schema to the provider (OpenAI Structured Outputs / Gemini `response_schema`) and re-validates client-side. `common/prompts.py` loads prompt files with `{{placeholder}}` substitution.

**Model pins:** Gemini `gemini-3.5-flash-lite` / `gemini-3.1-flash-lite` (Stage 2), OpenAI `gpt-4o-mini` (Stage 3 structured runs), temperature 0. Every artifact records provider, model, prompt version and schema-enforced flag.

---

## Where AI was wrong and how it was caught

1. **My own (assistant) tax arithmetic error during Stage 1 exploration.** Estimating FY 2024-25 new-regime tax on ₹12,34,567, I first used the wrong slab treatment. The official CBDT calculator returned income-tax ₹86,913 + cess ₹3,477 = ₹90,390, exposing the mistake. The oracle and hand-coded engine were fixed against the Finance Act 2024 slab text; the case is now official check `OFF-30`.
2. **Official FAQ vs Finance Act conflict (source triage).** The Income Tax Department FAQ still says ₹50,000 standard deduction for both regimes for AY 2024-25, while Finance (No. 2) Act 2024 s.10 and CBDT ITR-1 validation rules AY 2025-26 give ₹75,000 in the new regime. We relied on the Act + validation rules + official calculator (all agree on ₹75,000) and documented the discrepancy in `project_a/rules/README.md`.
3. **LLM query-time arithmetic is wrong even with exact rule text (Stage 2 & Stage 3).**
   - Stage 2 Gemini prompt-only example `compare_00`: expected old ₹52,520 / new ₹1,30,000; LLM returned old ₹78,000 / new ₹1,40,400 (HRA exemption ₹2,25,000 instead of ₹2,85,000; Chapter VI-A ₹4,25,000 instead of ₹2,75,000).
   - Stage 3 `gpt-4o-mini` with **provider-enforced JSON schema**: 0 schema/JSON errors and 100% valid responses, yet only **13.7%** (FY24) and **13.8%** (FY25) of cases had both regime totals exact; worst error ~₹2.75 crore on a surcharge case. Caught by the deterministic oracle/test suite.
   - Key lesson: structured output guarantees shape, **not correctness**.
4. **LLM-compiled FY 2024-25 rules (Stage 2):** Gemini's compiled rule JSON was reviewed line-by-line; all numeric values were correct, only formatting (clause-ID separators, `0.00` vs `0`, source list) was normalized in `project_a/compiled/fy2024_25_hand_review_of_llm_written_rules.md`. FY 2025-26 recompile with `gpt-4o-mini` + schema also had 0 numeric errors (`project_a/compiled/fy2025_26_hand_review_of_llm_written_rules.md`). Trust still comes from review + 68 official checks + canary tests, not from the LLM.
5. **Silent failure caught during Task 5 (query-time LLM).** Before adding the financial-year rule-text selector, the query-time arm always sent FY 2024-25 rule text; for 5 FY 2025-26 canary inputs it returned wrong amounts with **no error** (5/5 silent failures). After the fix, schema enforcement remained 100%, but `gpt-4o-mini` still got 0/5 canaries exact and 13.8% both-exact on 188 FY25 cases. This is why the query-time LLM is benchmark-only, not shipped.
6. **Plain-language parser LLM mistakes caught on the 50-case set.**
   - Stage 2 Gemini: `PL-33` ("I earn 80,000 salary. Age 30.") silently assumed monthly and returned `gross_salary = 960,000` instead of asking monthly vs annual. Caught by expected-status check; fixed with a deterministic guard for small bare salary figures without a period word (re-evaluated offline from the saved raw extraction). `PL-22` (HRA = 0) still asked for city; deterministic post-processing now drops irrelevant metro-city questions.
   - Stage 3 `gpt-4o-mini` structured output (50/50 valid JSON, but lower semantic accuracy): `PL-06` marked parents_senior=true from the father's own age; `PL-15` counted only PPF (₹1.2L) and forgot LIC (₹0.4L) in 80C; `PL-25` put the wife's premium in the preventive field; `PL-34/36/40/42/47` were answered ready instead of asking/flagging contradiction. False-assumption cases: 4. All found by comparing against the 50-case expected set (`project_a/results/structured_gpt4o_mini/parser/parser_summary.json`), showing schema compliance ≠ extraction accuracy.
   - Stage 2 one parser call (`PL-47`) failed with HTTP 504/daily quota; recorded as API error (49/50 valid), not hidden.
7. **Free-tier quota limitation.** `gemini-3.5-flash-lite` free tier allows 500 requests/day per project/model. After accuracy/parser runs and retries, the limit was exhausted. Determinism for the Stage 2 Gemini arm ran on `gemini-3.1-flash-lite` free tier (disclosed). Stage 3 used the candidate-approved OpenAI `gpt-4o-mini` paid fallback (list cost of all Stage 3 measurements is well under $1). The `.env` key was stored as `OPEN_AI_KEY`; `common/llm_client.py` now accepts both `OPENAI_API_KEY` and `OPEN_AI_KEY` and this was verified with a live call.
8. **Project B incidents** — to be appended in Stages 4–5.
