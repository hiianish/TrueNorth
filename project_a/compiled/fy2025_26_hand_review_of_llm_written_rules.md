# Review log — LLM-compiled rules, FY 2025-26 (FY 2025-26 recompile)

- **Provider / model:** OpenAI `gpt-4o-mini` (structured output enforced with the `CompiledRules` Pydantic schema)
- **Input rule text:** `project_a/rules/fy2025_26/rule_text.md`
- **Raw LLM output:** `project_a/compiled/fy2025_26_llm_written_rules_RAW.json`
- **Reviewed output:** `project_a/compiled/rules/fy2025_26_llm_written_rules_REVIEWED.json`
- **Call metadata:** `project_a/compiled/fy2025_26_llm_compile_call_metadata.json` (4,232 prompt tokens + 988 completion tokens; 11.63 s; 1 attempt; schema enforced; compile prompt `compile_v2_structured`)

## Review checklist (every field checked against the FY 2025-26 official rule text / Finance Act 2025)

| Section | Reviewed against | Result |
|---|---|---|
| New slabs | FA2025 s.25 (s.115BAC(1A)(iii)): 4L nil, 4–8L 5%, 8–12L 10%, 12–16L 15%, 16–20L 20%, 20–24L 25%, >24L 30% | Correct |
| Old slabs by age | Unchanged from FY 2024-25; FA2025 First Schedule / s.2 | Correct |
| Standard deduction | s.16(ia) + FA2024 s.10: old ₹50,000, new ₹75,000 | Correct |
| HRA | s.10(13A)/Rule 2A: 50% metro, 40% non-metro, 10% salary | Correct |
| Deduction caps | 80C ₹1,50,000; 80CCD(1B) ₹50,000; 80D ₹25k/₹50k senior, parents ₹25k/₹50k, preventive ₹5,000; 24(b) ₹2,00,000 | Correct |
| Rebate 87A | Old ₹5L/₹12,500 no MR; new (FA2025 s.20) ₹12L/₹60,000 with marginal relief and tax-payable cap | Correct |
| Surcharge | Old 10/15/25/37%; new 10/15/25% (no 37%); thresholds 50L/1Cr/2Cr/5Cr | Correct |
| Cess / rounding | 4% H&E cess; half-up rupee per line (official calculator comparison) | Correct |

## Changes made during review (no numeric corrections)

1. Normalized clause-ID separators from `" | "` to `";"` and set `version` to `"rules-v2"`.
2. Replaced the LLM's short `sources` list (`["Finance Act, 2025", "Income Tax Act, 1961"]`) with the official source document list.
3. Kept clause IDs as emitted from the updated rule text (they reference `FA2025:...` / `ITA:...` tags from `fy2025_26/rule_text.md`).

## Law-change observations

- Before this recompile, the compiled-rules runtime had no FY 2025-26 rulebook and **failed loudly** (`ValueError: No rule configuration for FY2025-26`) — no silent wrong answers.
- The LLM's first-pass FY 2025-26 compile had **no numeric errors** (all values matched the official Finance Act 2025 changes and unchanged provisions).
- The compiled runtime matched the independent oracle on all **414** test cases (226 baseline + 188 FY 2025-26) after review.
- 3/3 simulated partial-update mutants (e.g., new slabs with old ₹7L rebate) are rejected by the FY 2025-26 canary tests (see `tests/test_fy2025_26_canaries.py`).
