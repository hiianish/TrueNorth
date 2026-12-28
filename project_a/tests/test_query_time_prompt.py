"""Non-API tests for the query-time LLM implementation's prompt and parsing helpers."""

from __future__ import annotations

from project_a.llm_query_time.engine import OUTPUT_SPEC, build_prompt
from project_a.parser.extractor import OUTPUT_SPEC as PARSER_SPEC, validate_extraction


def test_query_prompt_contains_rule_text_input_and_output_contract() -> None:
    prompt = build_prompt({"financial_year": "FY2024-25", "gross_salary": 1_500_000, "age_category": "below60"})
    assert "OFFICIAL RULE TEXT" in prompt
    assert "[CLAUSE: ITA:s115BAC(1A)" in prompt
    assert "gross_salary" in prompt and "1500000" in prompt
    for key in ("recommended_regime", "total_tax_liability", "citations", "savings"):
        assert key in prompt and key in OUTPUT_SPEC
    # Prompt must not leak expected answers
    assert "expected" not in prompt.lower().split("=== END INPUT ===")[0]


def test_parser_output_spec_lists_every_extraction_field() -> None:
    for field in (
        "gross_salary", "age_category", "basic_salary", "dearness_allowance", "hra_received", "rent_paid",
        "metro_city", "deduction_80c", "deduction_80ccd_1b", "deduction_80d_self_family",
        "deduction_80d_self_family_preventive", "self_family_senior", "deduction_80d_parents",
        "deduction_80d_parents_preventive", "parents_senior", "home_loan_interest_self_occupied",
        "contradictions", "ambiguities", "is_salaried_salary_only",
    ):
        assert field in PARSER_SPEC


def test_validate_extraction_ignores_unknown_extra_fields() -> None:
    res = validate_extraction(
        {
            "is_salaried_salary_only": True,
            "extracted": {"gross_salary": 1_200_000, "age_category": "below60", "hallucinated_field": 99},
            "contradictions": [], "ambiguities": [],
        }
    )
    assert res.status == "ready"
    assert "hallucinated_field" not in res.structured_input
    assert res.structured_input["deduction_80c"] == 0
