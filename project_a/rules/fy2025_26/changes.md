# FY 2025-26 (AY 2026-27) — Finance Act 2025 changes (Task 5)

**Base:** FY 2024-25 rule text must first be updated with the changes below. Only items that actually change are listed; everything else stays as for FY 2024-25.

## Changed provisions

### 1. New-regime slabs — s.115BAC(1A)(iii) inserted
[CLAUSE: FA2025:s25 | ITA:s115BAC(1A)(iii)]
Finance Act 2025 s.25 inserts clause (iii) in s.115BAC(1A), w.e.f. 1 April 2026 (i.e. FY 2025-26 / AY 2026-27):

| Total income | Rate |
|---|---|
| Up to ₹4,00,000 | Nil |
| ₹4,00,001 to ₹8,00,000 | 5% |
| ₹8,00,001 to ₹12,00,000 | 10% |
| ₹12,00,001 to ₹16,00,000 | 15% |
| ₹16,00,001 to ₹20,00,000 | 20% |
| ₹20,00,001 to ₹24,00,000 | 25% |
| Above ₹24,00,000 | 30% |

(Previous FY 2024-25 slabs: 3L nil, 3–7L 5%, 7–10L 10%, 10–12L 15%, 12–15L 20%, >15L 30%.)

### 2. Section 87A rebate — new-regime limits increased
[CLAUSE: FA2025:s20 | ITA:s87A-proviso]
Finance Act 2025 s.20 amends the new-regime proviso to s.87A, w.e.f. 1 April 2026:
- Total income limit increased from ₹7,00,000 to **₹12,00,000**.
- Maximum rebate increased from ₹25,000 to **₹60,000**.
- Marginal-relief clause (b) now uses ₹12,00,000 at both places:
  if total income exceeds ₹12,00,000 but income-tax payable exceeds (total income − ₹12,00,000), rebate = income-tax payable − (total income − ₹12,00,000).
- New second proviso: rebate under the first proviso cannot exceed income-tax payable as per s.115BAC(1A) rates.

## Explicitly unchanged (canary checks required)
- **Old-regime slabs, basic exemptions, standard deduction (₹50,000), HRA, 80C, 80CCD(1B), 80D, 24(b), old-regime s.87A (₹5L / ₹12,500, no marginal relief): unchanged.** [CLAUSE: FA2025:PartI-ParaA (same as FA2024)]
- **New-regime standard deduction: ₹75,000** (unchanged; FA2024 s.10). [CLAUSE: ITA:s16(ia)]
- **New-regime Chapter VI-A / HRA / self-occupied interest disallowances: unchanged** (still not allowed). [CLAUSE: ITA:s115BAC(2)]
- **Surcharge rates and marginal relief: unchanged** — old 10/15/25/37%, new 10/15/25% (no 37%). [CLAUSE: FA2025:PartI-ParaA-Surcharge]
- **Health and Education Cess 4%: unchanged.** [CLAUSE: FA2025:s2(11)]
- **Rounding for official-calculator comparison: unchanged** (nearest rupee per line, half-up). [CLAUSE: ITD-CALC:display-rounding]

## Expected effects to test (canaries against silent partial updates)
1. Salaried new-regime taxpayer with total income ≤ ₹12,00,000 has zero tax (rebate wipes slab tax).
2. Marginal relief works from ₹12,00,000 up to the band end: at total income x > 12,00,000, tax after rebate is capped at x − 12,00,000 until normal slab tax falls below x − 12,00,000.
3. Old-regime results for identical inputs are **bit-for-bit identical** between FY 2024-25 and FY 2025-26.
4. A partial update (new slabs but old ₹7L/₹25k rebate, or new rebate but old slabs, or updated old regime by mistake) must be caught by the canary cases in `tests/test_cases.json` tagged `fy2025_26_canary_old_unchanged`, `rebate_87a_new`, `new_slab_boundary`.
