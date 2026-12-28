# Review log — LLM-compiled rules, FY 2024-25

- **Model:** `gemini-3.5-flash-lite` (temperature 0)
- **Input rule text:** `project_a/rules/fy2024_25/rule_text.md`
- **Raw LLM output:** `project_a/compiled/fy2024_25_llm_written_rules_RAW.json` (preserved)
- **Reviewed output:** `project_a/compiled/rules/fy2024_25_llm_written_rules_REVIEWED.json`
- **Compile metadata:** `project_a/compiled/fy2024_25_llm_compile_call_metadata.json` (tokens: 3,245 prompt + 1,713 completion; latency 3.71 s; 2 attempts — first attempt returned a transient error and was retried by the client)

## Review checklist (every field checked against the official rule text / Finance Act)

| Section | Reviewed against | Result |
|---|---|---|
| Standard deduction | s.16(ia) + FA2024 s.10: old ₹50,000, new ₹75,000 | Correct |
| Old slabs by age | FA2024 First Schedule Para A: 2.5L/3L/5L exemptions; 5/20/30% | Correct |
| New slabs | s.115BAC(1A)(ii) inserted by FA2024 s.37: 3L nil, 3–7L 5%, 7–10L 10%, 10–12L 15%, 12–15L 20%, >15L 30% | Correct |
| HRA | s.10(13A)/Rule 2A: 50% metro, 40% other, 10% salary base | Correct |
| Deduction caps | 80C ₹1,50,000; 80CCD(1B) ₹50,000; 80D ₹25k/₹50k senior self-family, ₹25k/₹50k parents, preventive ₹5,000; 24(b) ₹2,00,000 | Correct |
| Rebate 87A | Old ₹5L/₹12,500 no marginal relief; new (FA2023 s.44) ₹7L/₹25,000 with marginal relief | Correct |
| Surcharge | Old 10/15/25/37% thresholds 50L/1Cr/2Cr/5Cr; new 10/15/25% (no 37%) | Correct |
| Cess / rounding | 4% H&E cess; half-up rupee per line (official calculator) | Correct |

## Changes made during review (no numeric corrections)

1. Normalized clause-ID separators from `" | "` to `";"` for consistency with the hand-coded trace format.
2. Zero rates were emitted as `"0.00"`; numerically equivalent to `"0"` — left as strings, parsed by `Decimal`.
3. New-regime rebate clause ID order changed to match the trace convention (`FA2023:s44;ITA:s87A-proviso`).
4. `sources` was emitted as a list of clause tags; replaced in the reviewed copy with the official source document list (documentation only).

## Conclusion

The LLM compiled every monetary threshold, slab rate, cap and rebate/surcharge value correctly from the provided rule text. The reviewed JSON is used by the deterministic compiled-rules runtime (no LLM at runtime). Compile token/latency/cost is recorded as a one-time cost in `RESULTS_A.md`.
