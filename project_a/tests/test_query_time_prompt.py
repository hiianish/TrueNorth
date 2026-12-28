"""Non-API tests for the query-time LLM prompt, prompt files, and parser validation."""

from __future__ import annotations

from common.prompts import load_prompt
from project_a.llm_query_time.engine import build_prompt
from project_a.parser.extractor import validate_extraction


def test_query_prompt_contains_rule_text_input_and_output_contract() -> None:
    prompt = build_prompt({"financial_year": "FY2024-25", "gross_salary": 1_500_000, "age_category": "below60"})
    assert "OFFICIAL RULE TEXT" in prompt
    assert "[CLAUSE: ITA:s115BAC(1A)" in prompt
    assert "gross_salary" in prompt and "1500000" in prompt
    for key in ("recommended_regime", "total_tax_liability", "citations", "savings"):
        assert key in prompt
    # Prompt must not leak expected answers
    assert "expected" not in prompt.lower().split("=== END INPUT ===")[0]


def test_query_prompt_uses_fy2025_26_rule_text_when_input_is_fy2025_26() -> None:
    prompt25 = build_prompt({"financial_year": "FY2025-26", "gross_salary": 1_500_000, "age_category": "below60"})
    prompt24 = build_prompt({"financial_year": "FY2024-25", "gross_salary": 1_500_000, "age_category": "below60"})
    assert "FY2025-26" in prompt25 and "AY 2026-27" in prompt25
    assert "twelve hundred thousand" in prompt25 or "₹12,00,000" in prompt25
    assert prompt25 != prompt24
    assert "₹7,00,000" in prompt24 or "seven hundred thousand" in prompt24


def test_parser_prompt_file_lists_every_extraction_field() -> None:
    parser_prompt = load_prompt("project_a/parser_user.md")
    for field in (
        "gross_salary", "age_category", "basic_salary", "dearness_allowance", "hra_received", "rent_paid",
        "metro_city", "deduction_80c", "deduction_80ccd_1b", "deduction_80d_self_family",
        "deduction_80d_self_family_preventive", "self_family_senior", "deduction_80d_parents",
        "deduction_80d_parents_preventive", "parents_senior", "home_loan_interest_self_occupied",
        "contradictions", "ambiguities", "is_salaried_salary_only",
    ):
        assert field in parser_prompt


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
