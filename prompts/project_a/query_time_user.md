=== OFFICIAL RULE TEXT ({{FINANCIAL_YEAR}} / {{ASSESSMENT_YEAR}}) ===
{{RULE_TEXT}}
=== END RULE TEXT ===

=== INPUT (structured, annual amounts in whole rupees) ===
{{INPUT_JSON}}
=== END INPUT ===

Return ONE JSON object with EXACTLY this structure:
{
  "old": {
    "hra_exemption": <int>, "standard_deduction": <int>, "home_loan_interest_deduction": <int>,
    "chapter_via_total": <int>, "total_income": <int>,
    "income_tax_before_rebate": <int>, "rebate_87a": <int>, "income_tax_after_rebate": <int>,
    "surcharge": <int>, "cess": <int>, "total_tax_liability": <int>,
    "citations": {
      "hra_exemption": "<clause id from [CLAUSE: ...] tags>",
      "standard_deduction": "<clause id>",
      "home_loan_interest_deduction": "<clause id>",
      "chapter_via_total": "<clause id>",
      "total_income": "<clause id>",
      "income_tax_before_rebate": "<clause id>",
      "rebate_87a": "<clause id>",
      "income_tax_after_rebate": "<clause id>",
      "surcharge": "<clause id>",
      "cess": "<clause id>",
      "total_tax_liability": "<clause id>"
    }
  },
  "new": { same keys as old },
  "recommended_regime": "old" or "new",
  "savings": <int, absolute difference in total tax liability>,
  "reasons": ["short explanation of why the recommended regime is cheaper"]
}

Rules for the output:
- Every monetary value is an integer number of rupees after the line-level rounding described in the rule text.
- Use 0 for any exemption/deduction not available in that regime or not claimed.
- citations must be clause IDs exactly as they appear inside [CLAUSE: ...] tags in the rule text (join multiple with ';').
- recommended_regime: lower total_tax_liability; on an exact tie choose "new".
- The response is validated against the QueryTimeAnswer JSON schema.
