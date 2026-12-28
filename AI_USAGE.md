# AI usage note

> Draft started in Stage 2; final editing in Stage 6 after all measurements.

## Tools / models used

| Tool / model | How it was used |
|---|---|
| OpenCode coding agent (DeepSeek V4.1 Flash) | Research, writing code, tests, analysis, running experiments, and drafting docs. Every line is reviewable in this repo. |
| ChatGPT notes (provided by the candidate in screenshots) | Decision framework (4 questions + mental model) applied before coding each component. |
| Gemini API — `gemini-3.5-flash-lite` (free tier) | (1) one-time compilation of FY 2024-25 rule text into executable JSON (`project_a/compiled/`); (2) query-time LLM implementation experiments (`project_a/llm_query_time/`); (3) plain-language parser extraction experiments (`project_a/parser/`). |
| Playwright + Chromium (automation) | Read-only automation of the official CBDT Income Tax Calculator at incometaxindia.gov.in to verify 34 test cases against the official reference (one visible browser window per run; separate temp profile; no personal data). |
| Python / pandas / scikit-learn / pytest | Deterministic engineering, tests, data analysis. |

Model pins: Gemini `gemini-3.5-flash-lite`, temperature 0. Raw LLM responses, token counts, latency and attempt counts are saved in `project_a/compiled/fy2024_25_llm_compile_call_metadata.json`, `project_a/results/query_time_baseline/*.jsonl`, and `project_a/results/parser_baseline/*.jsonl`.

## Where AI was wrong and how it was caught

1. **My own (assistant) tax arithmetic error during Stage 1 exploration.** While estimating the FY 2024-25 new-regime tax on ₹12,34,567, I initially used the wrong slab structure (10% on the amount above ₹7,00,000 instead of applying the 15% band above ₹10,00,000). The official CBDT calculator returned income-tax ₹86,913 and cess ₹3,477 (total ₹90,390), which exposed the mistake. The independent oracle (`project_a/tests/oracle.py`) and the hand-coded engine were corrected against the Finance Act 2024 slab text, and the case is now one of the 34 official-calculator checks (`OFF-30`, `official_calculator_checks.csv`).
2. **Official FAQ vs Finance Act conflict (source triage).** The Income Tax Department FAQ page still states a ₹50,000 standard deduction for both regimes for AY 2024-25. Finance (No. 2) Act 2024 s.10 and the CBDT ITR-1 validation rules AY 2025-26 explicitly give ₹75,000 in the new regime. I relied on the Act + validation rules + official calculator (all agree on ₹75,000) and recorded the FAQ discrepancy in `project_a/rules/README.md`.
3. **LLM query-time arithmetic is often wrong.** In the benchmark, Gemini at query time produced wrong rupee amounts for many cases even with the official rule text in the prompt (e.g., case `compare_00`: expected old ₹52,520 / new ₹1,30,000, LLM returned old ₹78,000 / new ₹1,40,400, using HRA exemption ₹2,25,000 instead of ₹2,85,000 and Chapter VI-A ₹4,25,000 instead of ₹2,75,000). The deterministic test suite caught every mismatch; this is the core evidence for keeping tax arithmetic as rules. Full numbers are in `project_a/results/stage2_summary.md` and (final) `RESULTS_A.md`.
4. **LLM compilation (one-time) was checked, not trusted.** Gemini's compiled FY 2024-25 rule JSON was reviewed line-by-line against the official rule text. All numeric values were correct; only formatting (clause-ID separators, `0.00` vs `0`, source list form) was normalized in review (`project_a/compiled/fy2024_25_hand_review_of_llm_written_rules.md`).
5. **Plain-language parser LLM mistakes caught on the 50-case set (Stage 2).**
   - Case `PL-33` ("I earn 80,000 salary. Age 30."): the LLM silently assumed the amount was monthly, multiplied by 12, and returned `gross_salary = 960,000` as a ready input instead of asking whether it was monthly or annual. This was a false assumption and was caught by the expected-status check. Fix: a deterministic guard in `project_a/parser/extractor.py` flags small bare salary figures with no monthly/annual/yearly/LPA/CTC period word as ambiguous before anything is calculated (then the evaluation was recomputed from the saved raw extraction; no hidden re-prompting).
   - Case `PL-22` ("…I pay 40,000 per month rent but I do not receive any HRA…"): the LLM correctly extracted `hra_received = 0` but still asked for the city for HRA exemption. Deterministic post-processing now drops the metro-city clarification whenever HRA or rent is zero.
   - Case `PL-47`: one parser call failed after 6 retries with HTTP 504 / daily free-tier quota exhaustion; recorded as an API error (49/50 valid responses) rather than hidden.
6. **Free-tier quota limitation (Stage 2).** `gemini-3.5-flash-lite` free tier has a 500-requests/day project limit. After the accuracy and parser runs (including retries), the limit was exhausted. The 10× determinism phase for the query-time implementation was therefore run on the free tier of `gemini-3.1-flash-lite` (same prompt, same implementation, model recorded in the artifact). Eight accuracy calls failed with network/quota errors and are reported in the API error rate (218/226 valid JSON). No paid API was used.
7. **Project B incidents** — to be appended in Stages 4-5 with raw examples.
