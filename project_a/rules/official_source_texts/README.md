# Official source texts (plain text extracts)

These are **plain-text extracts** of the official Government of India sources used to build the FY 2024-25 and FY 2025-26 rule packs. We keep text (not PDFs) because it is smaller, diffable, searchable, and easier for both humans and models to read. All files were extracted on **2026-12-28** from the official sources below and are kept only as source evidence.

| Local text file | Official source | URL |
|---|---|---|
| `finance_no2_act_2024_official_gazette.txt` | Finance (No. 2) Act, 2024 (No. 15 of 2024), Gazette of India, 16 Aug 2024 | https://egazette.gov.in/WriteReadData/2024/256436.pdf |
| `finance_act_2025_official_gazette.txt` | Finance Act, 2025 (No. 7 of 2025), Gazette of India, 29 Mar 2025 | https://egazette.gov.in/WriteReadData/2025/262125.pdf |
| `finance_act_2023_official_gazette.txt` | Finance Act, 2023 (No. 8 of 2023), Gazette of India, 31 Mar 2023 | https://egazette.gov.in/WriteReadData/2023/244830.pdf |
| `finance_bill_2024_explanatory_memorandum.txt` | Memorandum explaining the provisions of Finance (No. 2) Bill, 2024 | https://www.indiabudget.gov.in/budget2024-25/doc/memo.pdf |
| `finance_bill_2025_explanatory_memorandum.txt` | Memorandum explaining the provisions of Finance Bill, 2025 | https://www.indiabudget.gov.in/budget2025-26/doc/memo.pdf |
| `budget_2025_26_speech.txt` | Union Budget 2025-26 Budget Speech | https://www.indiabudget.gov.in/doc/bspeech/bs2025_26.pdf |
| `cbdt_itr1_validation_rules_ay2025_26.txt` | CBDT e-Filing ITR-1 Validation Rules, AY 2025-26 V1.1 | https://www.incometax.gov.in/iec/foportal/sites/default/files/2025-07/CBDT_e-Filing_ITR%201_Validation%20Rules_AY%202025-26_V1.1.pdf |
| `cbdt_itr1_validation_rules_ay2024_25.txt` | CBDT e-Filing ITR-1 Validation Rules, AY 2024-25 V1.0 | https://www.incometax.gov.in/iec/foportal/sites/default/files/2024-04/CBDT_e-Filing_ITR%201_Validation%20Rules_AY2024-25_V1.0..pdf |
| `income_tax_dept_faq_new_vs_old_regime.txt` | Income Tax Department, FAQs on New Tax vs Old Tax Regime | https://www.incometax.gov.in/iec/foportal/help/new-tax-vs-old-tax-regime-faqs |
| `income_tax_dept_salaried_individuals_help.txt` | Income Tax Department, Salaried Individuals help page (snapshot) | https://www.incometax.gov.in/iec/foportal/help/individual/return-applicable-1 |
| `income_tax_rule_2a_hra.txt` | Income Tax Department, Rule 2A (HRA limits for s.10(13A)) | https://www.incometaxindia.gov.in/w/rule-2a-1 |
| `income_tax_act_section_87a.txt` | Income Tax Department, Section 87A | https://incometaxindia.gov.in/w/section-87a-23 |
| `income_tax_act_section_80ccd.txt` | Income Tax Department, Section 80CCD (incl. 80CCD(1B)) | https://www.incometaxindia.gov.in/w/section-80ccd-24 |
| `income_tax_act_section_288b.txt` | Income Tax Department, Section 288B (rounding) | https://www.incometaxindia.gov.in/w/section-288b-21 |

Notes:
- The official CBDT Income Tax Calculator used for cross-checks is a live interactive page: https://www.incometaxindia.gov.in/income-tax-calculator (Income-Tax Act, 1961 version). Recorded results are in `project_a/tests/official_calculator_checks.csv`.
- One official FAQ line says the standard deduction is ₹50,000 for both regimes; this is stale/contradicted by Finance (No. 2) Act 2024 s.10 and CBDT validation rules (₹75,000 new regime). We rely on the Act, validation rules, and official calculator; see `project_a/rules/README.md`.
- Raw PDFs/HTML are not kept in the repo to avoid binary clutter; they can be re-downloaded from the URLs above.
- The curated LLM input is `project_a/rules/fy2024_25/rule_text.md`, derived from these official texts with clause IDs.
