# Project A — Income-tax engine

Salary-only Indian income-tax engine for resident individuals. Computes the **old** and **new** regimes for **FY 2024-25 (AY 2025-26)** and **FY 2025-26 (AY 2026-27)** (Finance Act 2025 changes), recommends the cheaper regime with reasons, and traces every rupee line to an official clause.

## Implementations

| Implementation | Code | LLM at runtime? |
|---|---|---|
| Hand-coded rules | `engine/hand_coded.py` + `engine/config/fy2024_25_hand_written_rules.json`, `fy2025_26_hand_written_rules.json` | No |
| LLM-compiled rules | `compiled/compile_rules_with_llm.py` + `compiled/rules/*_llm_written_rules_REVIEWED.json`; runtime `engine/compiled_runtime.py` | No (one-time compile + human review) |
| LLM at query time | `llm_query_time/engine.py` | Yes — benchmark arm only |

**Plain-language input:** `parser/extractor.py` — LLM extraction with Pydantic-enforced structured output + deterministic validation/clarification. Ready input feeds the deterministic engine; missing, ambiguous, contradictory or out-of-scope input produces a specific question or refusal instead of a guess.

## Commands

```powershell
# Recompute deterministic metrics + rebuild LLM summaries from saved predictions, then test
python reproduce.py --project a

# Tests only (no network)
python -m pytest project_a/tests -q

# Single query examples
python -m project_a.cli calc --engine hand --input '{"financial_year":"FY2025-26","gross_salary":1500000}'
python -m project_a.cli parse "I am 32, gross salary 15 lakh, 80C 1.5 lakh, basic 7.2 lakh, HRA 2.4 lakh, rent 20k per month in Mumbai"

# Official CBDT calculator checks — both years, 68 checks (one visible Chromium window)
python project_a/scripts/official_calculator.py --official-checks all

# Re-run live LLM measurements (OpenAI gpt-4o-mini, uses API credit/free tokens)
python reproduce.py --project a --live-llm --concurrency 4
```

## Headline results

- **Hand-coded rules:** 414/414 exact, 10× deterministic, **0.40 ms**, $0 API, 100% clause-traced.
- **LLM-compiled rules:** 414/414 exact, 10× deterministic, **0.62 ms**, $0 runtime API.
- **Official calculator:** 68/68 total-tax matches (34 AY 2025-26 + 34 AY 2026-27).
- **LLM at query time** (`gpt-4o-mini`, schema enforced): **8.0% / 8.5%** both-regime exact, non-deterministic, ~5.5–5.7 s, ~$0.78–0.80 / 1,000 requests, 0% full audit pass.
- **Plain-language parser** (`gpt-4o-mini`): 50/50 valid schema; 84% status accuracy; 82.9% ready-field accuracy; 7 false-assumption cases.

Full tables: **[`../RESULTS_A.md`](../RESULTS_A.md)**; component choices: **[`../DECISION_MATRIX.md`](../DECISION_MATRIX.md)**. Per-case raw predictions are in `results/structured_gpt4o_mini/`; generated summaries are rebuilt by `reproduce.py`.

## Layout

```
project_a/
├── rules/            official source extracts, FY24/FY25 rule text, change list
├── engine/           schema models, hand-coded engine + configs, compiled runtime
├── compiled/         LLM compile script, raw/reviewed rules, metadata, review logs
├── llm_query_time/   query-time LLM implementation (benchmark arm)
├── parser/           plain-language extraction + deterministic clarification
├── prompts/          LLM prompt templates (parser, query-time, rule compile)
├── schemas/          Pydantic engine + structured-output schemas (field descriptions live here)
├── scripts/          benchmarks, parser evaluator, law-change canary, official calculator
├── tests/            engine, compiled rules, canaries, LLM pipeline, evidence tests + fixtures
└── results/          deterministic metrics, saved prediction JSONLs, law-change logs
```

## Official sources and interpretation decisions

Official sources are kept as **plain-text extracts only** in `rules/official_source_texts/` (no PDFs/HTML in the repo). Curated LLM inputs are `rules/fy2024_25/rule_text.md` and `rules/fy2025_26/rule_text.md`.

| ID | Source | URL / local evidence | Used for |
|---|---|---|---|
| `FA2024` | Finance (No. 2) Act, 2024 (No. 15 of 2024), Gazette of India, 16 Aug 2024 | https://egazette.gov.in/WriteReadData/2024/256436.pdf · `official_source_texts/finance_no2_act_2024_official_gazette.txt` | s.10 proviso (₹75k new-regime standard deduction), s.37 (new slabs AY 2025-26), First Schedule (old slabs, surcharge, cess) |
| `FA2025` | Finance Act, 2025 (No. 7 of 2025), Gazette of India, 29 Mar 2025 | https://egazette.gov.in/WriteReadData/2025/262125.pdf · `official_source_texts/finance_act_2025_official_gazette.txt` | s.20 (s.87A amended to ₹12L / ₹60k), s.25 (new slabs AY 2026-27), First Schedule (surcharge, marginal relief, cess) |
| `FA2023` | Finance Act, 2023 (No. 8 of 2023), Gazette of India, 31 Mar 2023 | https://egazette.gov.in/WriteReadData/2023/244830.pdf · `official_source_texts/finance_act_2023_official_gazette.txt` | s.44 (s.87A new-regime proviso: ₹7L / ₹25k) |
| `CBDT-ITR1-VAL-25` | CBDT e-Filing ITR-1 Validation Rules, AY 2025-26 V1.1 | https://www.incometax.gov.in/iec/foportal/sites/default/files/2025-07/CBDT_e-Filing_ITR%201_Validation%20Rules_AY%202025-26_V1.1.pdf · `official_source_texts/cbdt_itr1_validation_rules_ay2025_26.txt` | confirms standard deduction ₹50k old / ₹75k new, HRA formula, 80C/80CCD(1B)/80D caps, 80D preventive ₹5k, 24(b) ₹2L, new-regime disallowances |
| `CBDT-ITR1-VAL-24` | CBDT e-Filing ITR-1 Validation Rules, AY 2024-25 V1.0 | https://www.incometax.gov.in/iec/foportal/sites/default/files/2024-04/CBDT_e-Filing_ITR%201_Validation%20Rules_AY2024-25_V1.0..pdf · `official_source_texts/cbdt_itr1_validation_rules_ay2024_25.txt` | baseline validation rules |
| `ITD-FAQ` | Income Tax Department, "FAQs on New Tax vs Old Tax Regime" | https://www.incometax.gov.in/iec/foportal/help/new-tax-vs-old-tax-regime-faqs · `official_source_texts/income_tax_dept_faq_new_vs_old_regime.txt` | 87A, HRA/self-occupied interest unavailable in new regime, senior basic exemption. One FAQ line says ₹50k standard deduction for both regimes; FA2024 s.10 and CBDT validation rules give ₹75k new — the Act/validation rules prevail |
| `ITD-RULE2A` | Income Tax Department, Rule 2A | https://www.incometaxindia.gov.in/w/rule-2a-1 · `official_source_texts/income_tax_rule_2a_hra.txt` | HRA least-of-three, 50%/40%, salary definition |
| `ITD-S87A` | Income Tax Department, Section 87A | https://incometaxindia.gov.in/w/section-87a-23 · `official_source_texts/income_tax_act_section_87a.txt` | old ₹5L / ₹12,500 rebate; new-regime provisos |
| `ITD-S80CCD` | Income Tax Department, Section 80CCD | https://www.incometaxindia.gov.in/w/section-80ccd-24 · `official_source_texts/income_tax_act_section_80ccd.txt` | 80CCD(1B) extra ₹50,000 deduction |
| `ITD-S288B` | Income Tax Department, Section 288B | https://www.incometaxindia.gov.in/w/section-288b-21 · `official_source_texts/income_tax_act_section_288b.txt` | statutory rounding to nearest ₹10 |
| `ITD-CALC` | Official Income Tax Calculator (Act 1961 version; AY 2025-26 & 2026-27) | https://www.incometaxindia.gov.in/income-tax-calculator | official cross-check: 34 AY 2025-26 + 34 AY 2026-27 checks, 68/68 total-tax matches (`tests/official_calculator_checks*.csv`) |
| `ITD-CALC-FAQ` | Income Tax Calculator FAQs | https://www.incometax.gov.in/iec/foportal/income-tax-calculator-faqs | indicative-tool caveat |
| `BUDGET-MEMO` | Union Budget 2024-25 / 2025-26 explanatory memoranda and 2025-26 Budget Speech | https://www.indiabudget.gov.in/budget2024-25/doc/memo.pdf · https://www.indiabudget.gov.in/budget2025-26/doc/memo.pdf · https://www.indiabudget.gov.in/doc/bspeech/bs2025_26.pdf · corresponding `.txt` extracts | corroborating official explanation |

**Key interpretation decisions (audit trail):**

1. **Financial year labels:** `FY2024-25` = AY 2025-26; `FY2025-26` = AY 2026-27. Official calculator uses assessment years `2025-26` and `2026-27`.
2. **Resident individual assumed**; non-resident cases are out of scope.
3. **Salary scope:** gross salary includes basic, DA, HRA and other taxable salary; HRA salary base = basic + DA. No professional tax, gratuity, leave encashment, perquisites or employer NPS 80CCD(2).
4. **HRA exemption:** least of HRA received; rent paid − 10% of salary; 50% of salary for Delhi/Mumbai/Kolkata/Chennai else 40%; rounded half-up to the rupee; not available in the new regime.
5. **Standard deduction:** old ₹50,000 or salary; new ₹75,000 or salary (base = salary after HRA exemption in old regime).
6. **Home-loan interest (self-occupied):** old regime only, capped at ₹2,00,000, limited to available salary income; not available in new regime.
7. **Chapter VI-A:** 80C cap ₹1,50,000; 80CCD(1B) cap ₹50,000 over 80C; 80D self/family cap ₹25,000 (₹50,000 if self/spouse senior) and parents cap ₹25,000 (₹50,000 if any parent senior), preventive check-up aggregate cap ₹5,000; total Chapter VI-A capped at gross total income; not allowed in new regime.
8. **s.87A rebate:** old ₹12,500 max up to ₹5,00,000 total income, no marginal relief (cliff); new FY24-25 ₹25,000 max up to ₹7,00,000, FY25-26 ₹60,000 max up to ₹12,00,000, with marginal relief above the limit; rebate cannot exceed tax payable.
9. **Surcharge:** on tax after rebate, based on total income. Old: 10% >₹50L, 15% >₹1Cr, 25% >₹2Cr, 37% >₹5Cr. New: 10% >₹50L, 15% >₹1Cr, 25% >₹2Cr (no 37%). Marginal relief caps tax+surcharge at threshold tax plus income above threshold.
10. **Cess:** 4% Health & Education Cess on tax after rebate plus surcharge, rounded half-up to nearest rupee.
11. **Rounding/display:** matches the official calculator — each line (income tax, rebate, surcharge, cess) rounded half-up to the nearest rupee and total is the sum of rounded lines. Section 288B separately requires nearest-₹10 payable rounding; the official calculator's total tax liability line does not apply s.288B, and the assignment asks for correctness to the rupee against the official calculator.
12. **Official calculator display quirk:** for old-regime senior/super-senior taxpayers with total income ≤₹5L, the calculator displays pre-rebate tax/rebate using the general exemption; total tax liability (₹0) matches. Our engine uses the statutory age-specific slab; official checks compare total tax liability.
13. **Regime recommendation:** lower total tax liability; tie → **new** regime; savings = absolute difference.

## Prompts and schemas

- Prompt templates live in `prompts/` and are loaded through `common.prompts.load_prompt`.
- Pydantic models live in `schemas/`: `engine.py` (TaxInput, TraceStep, RegimeResult, TaxResult), `compiled_rules.py` (CompiledRules), `query_time.py` (QueryTimeAnswer), `parser.py` (ParserExtraction).
- Schemas are passed to the provider as enforced structured-output JSON schemas and re-validated client-side by `common/llm_client.py`; field descriptions live in the schema, not duplicated as JSON skeletons in prompts.
