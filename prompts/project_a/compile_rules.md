Compile the following official income-tax rule text into the JSON rule configuration.

=== RULE TEXT START ===
{{RULE_TEXT}}
=== RULE TEXT END ===

Return ONE JSON object with EXACTLY this structure (all keys required):

{
  "version": "rules-v1",
  "financial_year": "FY2024-25",
  "assessment_year": "AY2025-26",
  "sources": ["<short source strings from the rule text>"],
  "standard_deduction": {"old": <int>, "new": <int>, "clause_id": "<clause ids>"},
  "old_slabs": {
    "below60": [{"up_to": <int or null>, "rate": "<decimal string>"}, ...],
    "senior60to79": [...],
    "super_senior80plus": [...]
  },
  "new_slabs": [{"up_to": <int or null>, "rate": "<decimal string>"}, ...],
  "slab_clause_ids": {"old": "<clause ids>", "new": "<clause ids>"},
  "new_regime_disallowances_clause_id": "<clause id>",
  "hra": {
    "clause_id": "<clause id>",
    "metro_percent": "<decimal string>",
    "non_metro_percent": "<decimal string>",
    "rent_base_percent": "<decimal string>"
  },
  "deductions": {
    "80c_cap": <int>, "80c_clause_id": "<clause id>",
    "80ccd_1b_cap": <int>, "80ccd_1b_clause_id": "<clause id>",
    "80d_self_family_cap": <int>,
    "80d_self_family_senior_cap": <int>,
    "80d_parents_cap": <int>,
    "80d_parents_senior_cap": <int>,
    "80d_preventive_cap": <int>,
    "80d_clause_id": "<clause id>",
    "home_loan_interest_cap": <int>,
    "home_loan_clause_id": "<clause id>"
  },
  "rebate": {
    "old": {"income_limit": <int>, "max_rebate": <int>, "marginal_relief": <true|false>, "clause_id": "<clause id>"},
    "new": {"income_limit": <int>, "max_rebate": <int>, "marginal_relief": <true|false>, "clause_id": "<clause id>"}
  },
  "surcharge": {
    "old": [{"above": <int>, "rate": "<decimal string>"}, ...],
    "new": [{"above": <int>, "rate": "<decimal string>"}, ...],
    "clause_id": "<clause id>",
    "marginal_relief_clause_id": "<clause id>"
  },
  "cess": {"rate": "<decimal string>", "clause_id": "<clause id>"},
  "rounding": {"mode": "half_up_rupee_per_line", "clause_id": "<clause id>"}
}

Rules for filling it:
- Read ONLY the RULE TEXT provided. Do not use outside memory.
- Set "version" from the RULE TEXT title/version if stated: use "rules-v1" for FY2024-25 and "rules-v2" for FY2025-26.
- Fill "financial_year" and "assessment_year" exactly as stated in the RULE TEXT heading (e.g., FY2024-25 / AY2025-26, or FY2025-26 / AY2026-27).
- All monetary amounts are plain integers in rupees (no commas, no currency symbol).
- All percentages/rates are decimal strings: 5% -> "0.05", 50% -> "0.50", 4% -> "0.04".
- Slab arrays are ordered from lowest to highest income. `up_to` is the inclusive upper bound of the band; the last band has `up_to`: null.
- Surcharge `above` is the total-income threshold that must be EXCEEDED for that rate to apply (e.g., above 5000000 -> 10%).
- `marginal_relief` for a rebate is true only if the rule text gives marginal relief above the income limit.
- `clause_id` values must be taken from the [CLAUSE: ...] tags in the rule text (join multiple tags with ';' where several clauses apply to one field).
- Output strict JSON only (no markdown, no explanation). The response is validated against the CompiledRules JSON schema.
