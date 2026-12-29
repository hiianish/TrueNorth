# Project A — Income-tax engine

Salary-only Indian income-tax engine for resident individuals. Computes the **old** and **new** regimes, recommends the cheaper one with reasons, and traces every rupee to an official clause.

Supports **FY 2024-25 (AY 2025-26)** and **FY 2025-26 (AY 2026-27)** — the latter with the Finance Act 2025 changes (new-regime slabs, ₹12L / ₹60,000 s.87A rebate and marginal relief).

## Implementations

| Implementation | Code | LLM at runtime? |
|---|---|---|
| Hand-coded rules | `engine/hand_coded.py` + `engine/config/fy2024_25_hand_written_rules.json`, `fy2025_26_hand_written_rules.json` | No |
| LLM-compiled rules | `compiled/compile_rules_with_llm.py` → `compiled/rules/*_llm_written_rules_REVIEWED.json`; runtime `engine/compiled_runtime.py` | No (one-time compile + human review) |
| LLM at query time | `llm_query_time/engine.py` | Yes — benchmark arm only |

**Plain-language input:** `parser/extractor.py` — LLM extraction with Pydantic-enforced structured output + deterministic validation/clarification layer. Ready input feeds the deterministic engine; missing, ambiguous, contradictory or out-of-scope input produces a specific question or refusal instead of a guess.

All prompts live in **`prompts/`**; all structured-output schemas live in **`schemas/`** (shared engine input/output models are in `schemas/engine.py`).

## Naming convention

| Pattern | Meaning |
|---|---|
| `*_hand_written_rules.json` | Rule JSON authored by hand |
| `*_llm_written_rules_RAW.json` | Raw rule JSON returned by the LLM compile call |
| `*_llm_written_rules_REVIEWED.json` | Reviewed final rule JSON executed by the runtime |
| `*_llm_compile_call_metadata.json` | Token/latency/model metadata for the compile call |
| `*_hand_review_of_llm_written_rules.md` | Human review checklist of the LLM output |
| `rules/official_source_texts/` | Plain-text extracts of official government sources |

## Layout

```
project_a/
├── rules/            official source texts, clause map, curated FY24/FY25 rule texts
├── engine/           schema models, hand-coded engine + configs, compiled runtime
├── compiled/         LLM compile script, raw/reviewed rule files, metadata, review logs
├── llm_query_time/   query-time LLM implementation (benchmark arm)
├── parser/           plain-language extraction + deterministic clarification
├── prompts/          LLM prompt templates (parser, query-time, rule compile)
├── schemas/          Pydantic engine + structured-output schemas
├── scripts/          deterministic/LLM benchmarks, parser evaluator, law-change canary, official calculator
├── tests/            engine, compiled-rules, canaries, LLM-component, evidence tests + fixtures
└── results/          deterministic metrics, saved prediction JSONLs, law-change logs
```

## Commands

```powershell
# no network: full test suite (414 structured cases, 68 official checks validated, 50 language cases, canaries;
# LLM summary artifact checks skip unless summaries were rebuilt by reproduce.py)
python -m pytest project_a/tests -q

# recompute deterministic metrics + rebuild LLM summaries from saved predictions, then run tests
python reproduce.py --project a

# recompute artifacts only (skip tests)
python reproduce.py --project a --skip-tests

# live structured-output LLM runs (OpenAI gpt-4o-mini fallback; uses API credit)
python reproduce.py --project a --live-llm --concurrency 4

# official CBDT calculator checks — both years, 68 checks (one visible Chromium window, ~2-3 minutes)
python project_a/scripts/official_calculator.py --official-checks all

# CLI
python -m project_a.cli calc --engine hand --input '{"financial_year":"FY2025-26","gross_salary":1500000}'
python -m project_a.cli parse "I am 32, gross salary 15 lakh, 80C 1.5 lakh, basic 7.2 lakh, HRA 2.4 lakh, rent 20k per month in Mumbai"
```

## Results

See **`../RESULTS_A.md`** for the full comparison, law-change log and final design. Headline numbers: both deterministic implementations **414/414 exact**, 10× deterministic, ~0.4–0.6 ms/request, $0 API, 100% clause-traced; query-time LLM (`gpt-4o-mini`, schema enforced) **8.0% / 8.5%** exact, non-deterministic, ~$0.78–0.80 / 1,000 requests.
