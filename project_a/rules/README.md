# Project A — Official Rule Pack

**Scope:** Salaried resident individuals in India; salary income only; old and new regimes; FY 2024-25 (AY 2025-26) baseline and FY 2025-26 (AY 2026-27) Finance Act 2025 changes.
**Retrieved / verified:** 2026-12-28.
**Rule pack version:** `rules-v1` (FY 2024-25 baseline shipped in Stage 1-2) → `rules-v2` (FY 2025-26 changes added in Stage 3 / Task 5).

## Official sources used

| ID | Source | URL / local evidence | Used for |
|---|---|---|---|
| `FA2024` | Finance (No. 2) Act, 2024 (No. 15 of 2024), Gazette of India, 16 Aug 2024 | https://egazette.gov.in/WriteReadData/2024/256436.pdf — text extract: `official_source_texts/finance_no2_act_2024_official_gazette.txt` | s.10 proviso (₹75k new-regime standard deduction), s.37 (new-regime slabs for AY 2025-26), First Schedule (old slabs, surcharge, cess) |
| `FA2025` | Finance Act, 2025 (No. 7 of 2025), Gazette of India, 29 Mar 2025 | https://egazette.gov.in/WriteReadData/2025/262125.pdf — text extract: `official_source_texts/finance_act_2025_official_gazette.txt` | s.20 (s.87A amended to ₹12L / ₹60k w.e.f. 1 Apr 2026), s.25 (new-regime slabs for AY 2026-27), First Schedule (surcharge, marginal relief, cess) |
| `FA2023` | Finance Act, 2023 (No. 8 of 2023), Gazette of India, 31 Mar 2023 | https://egazette.gov.in/WriteReadData/2023/244830.pdf — text extract: `official_source_texts/finance_act_2023_official_gazette.txt` | s.44 (s.87A new-regime proviso: ₹7L / ₹25k w.e.f. 1 Apr 2024) |
| `CBDT-ITR1-VAL-25` | CBDT e-Filing ITR-1 Validation Rules, AY 2025-26, V1.1 | PDF URL in `official_source_texts/README.md` — text extract: `official_source_texts/cbdt_itr1_validation_rules_ay2025_26.txt` | Confirms standard deduction ₹50k old / ₹75k new, HRA formula, 80C/80CCD(1B)/80D caps, 80D preventive ₹5k, 24(b) ₹2L, new-regime disallowances |
| `ITD-FAQ` | Income Tax Department, "FAQs on New Tax vs Old Tax Regime" | https://www.incometax.gov.in/iec/foportal/help/new-tax-vs-old-tax-regime-faqs — text extract: `official_source_texts/income_tax_dept_faq_new_vs_old_regime.txt` | Old/new 87A, HRA unavailable in new regime, self-occupied interest unavailable in new regime, senior basic exemption. **Note:** one FAQ line still says ₹50k standard deduction for both regimes — contradicted by FA2024 s.10 and CBDT validation rules; the Act/validation rules prevail. |
| `ITD-RULE2A` | Income Tax Department, Rule 2A (limits for s.10(13A)) | https://www.incometaxindia.gov.in/w/rule-2a-1 — text extract: `official_source_texts/income_tax_rule_2a_hra.txt` | HRA exemption least-of-three, 50% (Bombay/Calcutta/Delhi/Madras) vs 40%, salary definition |
| `ITD-S87A` | Income Tax Department, Section 87A | https://incometaxindia.gov.in/w/section-87a-23 — text extract: `official_source_texts/income_tax_act_section_87a.txt` | Old-regime ₹5L / ₹12,500 rebate; new-regime proviso (FA2023) |
| `ITD-S80CCD` | Income Tax Department, Section 80CCD | https://www.incometaxindia.gov.in/w/section-80ccd-24 — text extract: `official_source_texts/income_tax_act_section_80ccd.txt` | s.80CCD(1B): additional ₹50,000 deduction over 80CCD(1) |
| `ITD-S288B` | Income Tax Department, Section 288B | https://www.incometaxindia.gov.in/w/section-288b-21 — text extract: `official_source_texts/income_tax_act_section_288b.txt` | Statutory rounding of amount payable to nearest ₹10 |
| `ITD-CALC` | Official Income Tax Calculator (Income-Tax Act, 1961 version; AY 2025-26 & 2026-27) | https://www.incometaxindia.gov.in/income-tax-calculator | Official cross-check: 34 AY 2025-26 checks (`tests/official_calculator_checks.csv`) + 34 AY 2026-27 checks (`tests/official_calculator_checks_fy2025_26.csv`), 68/68 total-tax matches |
| `ITD-CALC-FAQ` | Income Tax Calculator FAQs | https://www.incometax.gov.in/iec/foportal/income-tax-calculator-faqs | Notes calculator is an indicative tool; exact calculation as per Act |

**Official sources are kept as plain-text extracts only** in `project_a/rules/official_source_texts/` (no PDFs/HTML in the repo; text extracts are easier for both humans and models to read and diff). `official_source_texts/README.md` maps every text file to its official URL. The LLM input rule pack is the curated `fy2024_25/rule_text.md`.

## Version files

- `fy2024_25/rule_text.md` — official rule text for FY 2024-25 (AY 2025-26) used by all three baseline implementations.
- **Hand-written rule config (implementation A):** `project_a/engine/config/fy2024_25_hand_written_rules.json`.
- **LLM-written rule files (implementation C):** `project_a/compiled/fy2024_25_llm_written_rules_RAW.json` (raw unreviewed output), `project_a/compiled/fy2024_25_llm_written_rules_REVIEWED.json` inside `compiled/rules/` (reviewed executable rules), `project_a/compiled/fy2024_25_llm_compile_call_metadata.json`, `project_a/compiled/fy2024_25_hand_review_of_llm_written_rules.md`.
- **FY 2025-26 files:** `project_a/rules/fy2025_26/rule_text.md` + `changes.md` (LLM input and change list); hand-written config `project_a/engine/config/fy2025_26_hand_written_rules.json`; LLM-written files `project_a/compiled/fy2025_26_llm_written_rules_RAW.json`, `project_a/compiled/rules/fy2025_26_llm_written_rules_REVIEWED.json`, `project_a/compiled/fy2025_26_llm_compile_call_metadata.json`, `project_a/compiled/fy2025_26_hand_review_of_llm_written_rules.md`.

## Explicit interpretation decisions (documented for audit)

1. **Financial year labels:** engine input uses `FY2024-25` (= AY 2025-26) and `FY2025-26` (= AY 2026-27). Official calculator uses assessment years `2025-26` and `2026-27`.
2. **Resident individual assumed.** s.87A rebate applies to resident individuals; non-resident cases are out of scope.
3. **Salary scope:** gross salary includes basic, DA, HRA and other taxable salary; `salary for HRA = basic + DA` (DA assumed part of salary terms). No professional tax, gratuity, leave encashment, perquisites or employer NPS 80CCD(2) (all outside assignment scope).
4. **HRA exemption:** least of (a) HRA received, (b) rent paid − 10% of salary, (c) 50% of salary for Delhi/Mumbai/Kolkata/Chennai else 40%. Rounded half-up to the nearest rupee. Not available in the new regime.
5. **Standard deduction:** old ₹50,000 or salary, whichever is lower; new ₹75,000 or salary, whichever is lower (FA2024 s.10 proviso). Base is salary after HRA exemption (old regime).
6. **Home-loan interest (self-occupied):** old regime only, capped at ₹2,00,000, allowed against salary up to available salary income (no negative total income / no carry-forward modelled). New regime: not allowed (`s.115BAC(2)`, ITD-FAQ).
7. **Chapter VI-A:** 80C cap ₹1,50,000; 80CCD(1B) cap ₹50,000 over and above 80C; 80D self/family cap ₹25,000 (₹50,000 if self/spouse senior) + parents cap ₹25,000 (₹50,000 if any parent senior), preventive check-up aggregate cap ₹5,000 (also limited by each bucket's remaining cap). Aggregate Chapter VI-A deduction capped at gross total income. Not allowed in new regime. Pre-construction interest / 80EE/80EEA not modelled (outside listed scope).
8. **s.87A rebate:** old regime ₹12,500 max if total income ≤ ₹5,00,000, **no marginal relief** (cliff). New regime: FY 2024-25 ₹25,000 max if total income ≤ ₹7,00,000; FY 2025-26 ₹60,000 max if total income ≤ ₹12,00,000; marginal relief above the limit per the proviso. Rebate cannot exceed income tax payable.
9. **Surcharge:** on income tax after rebate, based on total income. Old: 10% >₹50L, 15% >₹1Cr, 25% >₹2Cr, 37% >₹5Cr. New: 10% >₹50L, 15% >₹1Cr, 25% >₹2Cr (no 37%). Marginal relief caps tax+surcharge at the threshold amount plus income above the threshold; baseline at threshold uses the rate not exceeding that threshold (no surcharge at exactly ₹50L).
10. **Cess:** Health & Education Cess at 4% of income tax after rebate plus surcharge, rounded half-up to the nearest rupee.
11. **Rounding / display:** engine matches the **official calculator**: each line (income tax, rebate, surcharge, cess) is rounded half-up to the nearest rupee and total tax liability is the sum of the rounded lines. Section 288B separately requires the amount payable to be rounded to the nearest ₹10; the official calculator's "Total tax liability" line does not apply s.288B, and the assignment asks for correctness to the rupee against the official calculator. This is an explicit, documented interpretation.
12. **Official calculator display quirk:** for senior/super-senior taxpayers with total income ≤ ₹5,00,000 under the old regime, the official calculator displays pre-rebate tax/rebate computed with the general exemption (e.g., ₹12,500 at ₹5L for a senior citizen) even though the age-specific slab gives ₹10,000; the rebate wipes out the tax either way, so **total tax liability (₹0) matches**. Our engine uses the statutory age-specific slab; official cross-checks compare total tax liability.
13. **Regime recommendation:** lower total tax liability; on a tie the new regime (default regime) is recommended. Savings = absolute difference.
