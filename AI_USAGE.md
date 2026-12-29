# AI usage note

## Tools / models used

| Tool / model | How it was used |
|---|---|
| OpenCode coding agent (DeepSeek V4.1 Flash) | Research, code, tests, analysis, running experiments, reviewing LLM outputs and drafting docs. Every line is in the repo and explainable. |
| Decision framework (ChatGPT screenshots provided by the candidate) | 4-question pre-coding check (explicit conditions? language? statistics? cost if wrong?) + mental model → guided design choices, summarized in `README.md` and `DECISION_MATRIX.md`. |
| Gemini API — `gemini-3.5-flash-lite` (free tier) | FY 2024-25 one-time rule compile (`project_a/compiled/fy2024_25_llm_compile_call_metadata.json`) and early parser/query-time prototypes. Token/latency metadata for the retained compile output is in the repo. Free tier quota (500 requests/model/day) was exhausted during development, so retained LLM measurements moved to the OpenAI fallback. |
| OpenAI API — `gpt-4o-mini` (paid fallback) | All retained structured-output LLM measurements: FY 2025-26 rule recompile; query-time LLM FY 2024-25 (226) + FY 2025-26 (188) accuracy; 10× determinism (90 + 100 calls); parser (50 descriptions); law-change canary (10 calls). Raw outputs/tokens are in `project_a/results/structured_gpt4o_mini/` and `project_a/compiled/fy2025_26_*`. |
| Playwright + Chromium (automation) | Read-only automation of the official CBDT Income Tax Calculator (`incometaxindia.gov.in/income-tax-calculator`, Act 1961 version): 34 checks for AY 2025-26 + 34 checks for AY 2026-27, saved as CSV evidence. One visible browser window per run; separate temp profile; no personal data. |
| Python / pandas / scikit-learn / pytest / Pydantic | Deterministic engineering, schemas, tests, data analysis. |

**Prompt/schema centralization:** Project A's prompt templates are in `project_a/prompts/` (`project_a/prompts/README.md`); its engine and structured-output schemas are in `project_a/schemas/` (`project_a/schemas/README.md`). `common/llm_client.py` passes the schema to the provider (OpenAI Structured Outputs / Gemini `response_schema`) and re-validates client-side. `common/prompts.py` is the shared loader for project-local prompt files with `{{placeholder}}` substitution.

**Model pins:** OpenAI `gpt-4o-mini` for all retained LLM measurements (structured output enforced), temperature 0. Every artifact records provider, model, prompt version and `schema_enforced` flag. The `.env` key was stored as `OPEN_AI_KEY`; `common/llm_client.py` accepts both `OPENAI_API_KEY` and `OPEN_AI_KEY`.

---

## Where AI was wrong and how it was caught

1. **Assistant's own tax arithmetic error during exploration.** Estimating FY 2024-25 new-regime tax on ₹12,34,567, I first used the wrong slab treatment. The official CBDT calculator returned income-tax ₹86,913 + cess ₹3,477 = ₹90,390, exposing the mistake. The oracle and hand-coded engine were fixed against the Finance Act 2024 slab text; the case is now official check `OFF-30` (`project_a/tests/official_calculator_checks.csv`).
2. **Official FAQ vs Finance Act conflict (source triage).** The Income Tax Department FAQ still says ₹50,000 standard deduction for both regimes for AY 2024-25, while Finance (No. 2) Act 2024 s.10 and CBDT ITR-1 validation rules AY 2025-26 give ₹75,000 in the new regime. We relied on the Act + validation rules + official calculator (all agree on ₹75,000) and documented the discrepancy in `project_a/rules/README.md`.
3. **LLM query-time arithmetic is wrong even with exact rule text and enforced schema.** With `gpt-4o-mini` + **provider-enforced JSON schema**, 100% of 414 responses were schema-valid, yet only **8.0%** (FY24) and **8.5%** (FY25) of cases had both regime totals exact; worst error ~₹1.54 crore on a surcharge case; old/new MAE ₹3.3–4.1 lakh; full audit pass 0% / 0%. Caught by the deterministic oracle/test suite (raw predictions: `project_a/results/structured_gpt4o_mini/`).
4. **LLM-compiled rulebooks were reviewed, not trusted.** FY 2024-25 Gemini output (`compiled/fy2024_25_hand_review_of_llm_written_rules.md`) and FY 2025-26 `gpt-4o-mini` output (`compiled/fy2025_26_hand_review_of_llm_written_rules.md`) were reviewed line-by-line: all numeric values were correct; only formatting/clause-ID separators/sources were normalized. Trust still comes from review + 68 official checks + canary tests, not from the LLM.
5. **Silent failure caught during the FY 2025-26 law change (query-time LLM).** Before adding the financial-year rule-text selector, the query-time arm always sent FY 2024-25 rule text; for 5 FY 2025-26 canary inputs it returned wrong amounts with **no error** (5/5 silent failures — `project_a/results/fy2025_26/law_change_query_time_canary.json`). After the fix, schema validity stayed 100% but `gpt-4o-mini` still got 0/5 canaries exact and 8.5% both-exact on the 188 FY25 cases. This is why the query-time LLM is not shipped for tax math.
6. **Plain-language parser LLM mistakes caught on the 50-case set (`gpt-4o-mini` structured output).** 50/50 valid JSON, but lower semantic accuracy: `PL-15` counted only ₹1.2L of 80C instead of ₹1.6L; `PL-18` marked `self_family_senior=true` when expected false; `PL-06` and `PL-20` were wrongly marked out_of_scope (PL-20 because Pune is non-metro); `PL-05`/`PL-25`/`PL-26` were withheld for clarification instead of ready; `PL-31` and `PL-45`/`PL-47` were also misclassified. Result: 84% status accuracy, 82.9% ready-field accuracy, 7 false-assumption cases (`project_a/results/structured_gpt4o_mini/parser/parser_summary.json`, rebuilt by `reproduce.py`). Earlier free-tier prototype runs also exposed the value of deterministic guards:
   - a bare “80,000 salary” with no period was silently treated as monthly and annualized to ₹9,60,000 instead of asking → fixed with a deterministic bare-salary guard;
   - an HRA-zero description triggered an unnecessary city question → deterministic override drops irrelevant metro questions.
   These guards are now covered by unit tests in `test_llm_pipeline.py`, so schema compliance ≠ extraction accuracy and the deterministic validation layer is mandatory.
7. **Structured outputs vs prompt-only JSON.** Earlier prompt-only attempts produced occasional malformed JSON and API/schema failures; passing the Pydantic schema to the provider eliminated malformed JSON in all retained runs (414/414 query-time, 50/50 parser, 1/1 compile, 100% `schema_enforced=True`). It did **not** fix arithmetic or semantic accuracy — the key lesson.
8. **Data-quality module incidents** — to be added with that module.

## Reproducibility note

Deterministic tests and artifact validation run fully offline (`python -m pytest project_a/tests -q`). `python reproduce.py --project a` regenerates deterministic metrics, rebuilds the LLM summary JSONs from saved raw prediction JSONLs (no API calls), then runs the tests (the summary JSONs are generated artifacts, not committed). `--live-llm` re-queries OpenAI `gpt-4o-mini` for fresh LLM measurements.
