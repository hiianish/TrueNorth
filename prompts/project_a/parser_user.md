USER DESCRIPTION:
{{TEXT}}

Return JSON matching this structure (nullable values are allowed; the response is validated against the ParserExtraction JSON schema):
{
  "is_salaried_salary_only": true/false,
  "out_of_scope_reason": null or "short reason",
  "extracted": {
    "gross_salary": null or int,
    "age_category": null or "below60" | "senior60to79" | "super_senior80plus",
    "basic_salary": null or int,
    "dearness_allowance": null or int,
    "hra_received": null or int,
    "rent_paid": null or int,
    "metro_city": null or true | false,
    "deduction_80c": null or int,
    "deduction_80ccd_1b": null or int,
    "deduction_80d_self_family": null or int,
    "deduction_80d_self_family_preventive": null or int,
    "self_family_senior": null or true | false,
    "deduction_80d_parents": null or int,
    "deduction_80d_parents_preventive": null or int,
    "parents_senior": null or true | false,
    "home_loan_interest_self_occupied": null or int
  },
  "contradictions": [{"fields": ["..."], "reason": "..."}],
  "ambiguities": [{"field": "...", "reason": "..."}],
  "notes": "optional short notes"
}

Extraction rules:
- All monetary values are ANNUAL amounts in whole rupees. Convert monthly amounts by multiplying by 12 when clearly monthly.
- "LPA", "lakh", "lac", "hazar", "crore", "k" shorthand: 1 lakh = 100000, 1 crore = 10000000, 1k = 1000.
- age_category: below 60 -> "below60"; 60 to 79 -> "senior60to79"; 80 or more -> "super_senior80plus". If age is not stated, leave null. If age is near a boundary (e.g., "around 60", "about 80") or two ages conflict, report it in ambiguities/contradictions and leave age_category null.
- gross_salary is annual gross taxable salary (not CTC, not in-hand/take-home). If only CTC or take-home/in-hand is given, leave gross_salary null and add an ambiguity for "gross_salary". If a salary figure has no period (monthly vs annual unclear), leave gross_salary null and add an ambiguity for "gross_salary". If both monthly and annual figures are given and conflict, add a contradiction for "gross_salary".
- basic_salary, dearness_allowance, hra_received, rent_paid are annual values; leave null if not stated. If text says the person does not know a value, add an ambiguity for that field.
- metro_city: true only for Delhi, Mumbai, Kolkata or Chennai; false when another city is named (Pune, Bengaluru, Hyderabad, etc. are NON-metro for this purpose); null if no city is stated. Add an ambiguity for "metro_city" only if HRA exemption calculation needs it (HRA and rent are known positive) and city is not stated.
- deduction_80c: sum of amounts stated for PPF, ELSS, LIC premium, tuition fees, home-loan principal, etc. Use the amount claimed (do not cap it; the calculator applies caps). Leave null if none mentioned.
- deduction_80ccd_1b: self NPS contribution. deduction_80d_self_family: health insurance/medical expenditure for self/spouse/children; deduction_80d_parents: for parents. Put preventive health check-up amounts in the separate *_preventive fields. Use raw claimed amounts (calculator caps them).
- self_family_senior: true if the user or their spouse is stated to be 60 or older; false if stated younger/not senior; otherwise null. parents_senior: true if any parent is stated to be 60 or older; false if stated not senior; otherwise null. If a parent premium above 25000 is claimed but their senior status is unknown, add an ambiguity for "parents_senior"; same for self_family_senior if self/spouse premium above 25000 and status unknown.
- home_loan_interest_self_occupied: annual interest on a self-occupied house loan. If the amount is approximate ("around", "about", "roughly"), add an ambiguity for this field. If the loan is for a rented/let-out property or the text mentions rental income from a house property, treat it as out of scope.
- Out of scope (set is_salaried_salary_only=false and give out_of_scope_reason): freelancing/consulting/business/professional income; capital gains (shares, mutual funds, property sale); rental income from a house/shop; any income other than salary. A gift from a relative is NOT taxable salary income: ignore it.
- Contradictions: two different values for the same field; stated age inconsistent with "senior citizen" or with age numbers; basic+DA+HRA greater than gross; HRA exemption claimed when HRA received is zero/none; monthly salary x12 inconsistent with annual salary. Report in contradictions and do not pick a value silently.
- Do NOT fill defaults; leave unmentioned fields null (the deterministic layer applies zero defaults for unclaimed deductions).
