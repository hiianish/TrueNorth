"""Tests for LLM-facing components that do not require API calls.

Covers: prompt files/templates, structured-output schemas, deterministic parser validation,
and the scoring/audit logic used by the query-time benchmark.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from common.prompts import load_prompt
from project_a.llm_query_time.engine import build_prompt
from project_a.parser.extractor import validate_extraction
from project_a.scripts.benchmark_query_time import allowed_clause_ids, load_cases, score_prediction
from project_a.schemas.compiled_rules import CompiledRules
from project_a.schemas.parser import ExtractedFacts, ParserExtraction
from project_a.schemas.query_time import QueryTimeAnswer, RegimeAnswer, RegimeCitations

ROOT = Path(__file__).resolve().parents[2]


# ---------------------------------------------------------------------------
# Prompt files & templates
# ---------------------------------------------------------------------------
def test_query_prompt_contains_rule_text_input_and_output_contract() -> None:
    prompt = build_prompt({"financial_year": "FY2024-25", "gross_salary": 1_500_000, "age_category": "below60"})
    assert "<official_rule_text" in prompt
    assert "[CLAUSE: ITA:s115BAC(1A)" in prompt
    assert "gross_salary" in prompt and "1500000" in prompt
    assert "QueryTimeAnswer" in prompt
    assert "expected" not in prompt.lower().split("</input>")[0]


def test_query_prompt_selects_rule_text_by_financial_year() -> None:
    prompt25 = build_prompt({"financial_year": "FY2025-26", "gross_salary": 1_500_000, "age_category": "below60"})
    prompt24 = build_prompt({"financial_year": "FY2024-25", "gross_salary": 1_500_000, "age_category": "below60"})
    assert "FY2025-26" in prompt25 and "AY 2026-27" in prompt25
    assert "₹12,00,000" in prompt25
    assert prompt25 != prompt24
    assert "₹7,00,000" in prompt24


def test_parser_prompt_file_lists_every_extraction_field() -> None:
    parser_prompt = load_prompt("project_a/prompts/parser_system.md")
    for field in (
        "gross_salary", "age_category", "basic_salary", "dearness_allowance", "hra_received", "rent_paid",
        "metro_city", "deduction_80c", "deduction_80ccd_1b", "deduction_80d_self_family",
        "deduction_80d_self_family_preventive", "self_family_senior", "deduction_80d_parents",
        "deduction_80d_parents_preventive", "parents_senior", "home_loan_interest_self_occupied",
        "contradictions", "ambiguities", "is_salaried_salary_only",
    ):
        assert field in parser_prompt
    assert set(ExtractedFacts.model_fields) >= {
        "gross_salary", "age_category", "deduction_80d_parents_preventive", "home_loan_interest_self_occupied"
    }


# ---------------------------------------------------------------------------
# Pydantic structured-output schemas
# ---------------------------------------------------------------------------
def test_compiled_rules_model_validates_configs() -> None:
    hand = json.loads((ROOT / "project_a/engine/config/fy2024_25_hand_written_rules.json").read_text(encoding="utf-8"))
    model = CompiledRules.model_validate(hand)
    dumped = model.model_dump(by_alias=True)
    assert dumped["deductions"]["80c_cap"] == 150000
    assert dumped["financial_year"] == "FY2024-25"
    for fy in ("fy2024_25", "fy2025_26"):
        compiled = json.loads((ROOT / f"project_a/compiled/rules/{fy}_llm_written_rules_REVIEWED.json").read_text(encoding="utf-8"))
        m = CompiledRules.model_validate(compiled)
        assert m.standard_deduction.new == 75000
    compiled = json.loads((ROOT / "project_a/compiled/rules/fy2024_25_llm_written_rules_REVIEWED.json").read_text(encoding="utf-8"))
    compiled["standard_deduction"]["new"] = "not-a-number"
    with pytest.raises(ValidationError):
        CompiledRules.model_validate(compiled)


def test_query_time_answer_model_schema_and_validation() -> None:
    cit = {k: "ITA:s87A" for k in RegimeCitations.model_fields}
    reg = {
        "hra_exemption": 0, "standard_deduction": 75000, "home_loan_interest_deduction": 0,
        "chapter_via_total": 0, "total_income": 1000000, "income_tax_before_rebate": 50000,
        "rebate_87a": 0, "income_tax_after_rebate": 50000, "surcharge": 0, "cess": 2000,
        "total_tax_liability": 52000, "citations": cit,
    }
    ans = QueryTimeAnswer.model_validate({"old": reg, "new": reg, "recommended_regime": "new", "savings": 0, "reasons": ["tie"]})
    assert ans.new.total_tax_liability == 52000
    assert ans.model_dump()["new"]["citations"]["rebate_87a"] == "ITA:s87A"
    schema = QueryTimeAnswer.model_json_schema()
    assert {"old", "recommended_regime"} <= set(schema["properties"])
    with pytest.raises(ValidationError):
        QueryTimeAnswer.model_validate({"old": reg, "new": reg, "recommended_regime": "middle", "savings": 0, "reasons": []})


def test_parser_extraction_model_allows_nulls_and_validates() -> None:
    payload = {
        "is_salaried_salary_only": True,
        "out_of_scope_reason": None,
        "extracted": {"gross_salary": 1200000, "age_category": "below60", "hra_received": None},
        "contradictions": [],
        "ambiguities": [{"field": "gross_salary", "reason": "period unclear"}],
        "notes": None,
    }
    m = ParserExtraction.model_validate(payload)
    assert m.extracted.gross_salary == 1200000 and m.extracted.basic_salary is None
    assert m.ambiguities[0].field == "gross_salary"
    assert "extracted" in ParserExtraction.model_json_schema()["properties"]
    with pytest.raises(ValidationError):
        ParserExtraction.model_validate({**payload, "is_salaried_salary_only": "maybe"})


# ---------------------------------------------------------------------------
# Deterministic parser validation / clarification layer
# ---------------------------------------------------------------------------
def _ext(**kw):
    base = {"is_salaried_salary_only": True, "out_of_scope_reason": None, "extracted": {}, "contradictions": [], "ambiguities": []}
    base.update(kw)
    return base


def test_parser_ready_applies_zero_defaults() -> None:
    res = validate_extraction(_ext(extracted={"gross_salary": 1_500_000, "age_category": "below60"}))
    assert res.status == "ready"
    si = res.structured_input
    assert si["gross_salary"] == 1_500_000 and si["age_category"] == "below60"
    assert si["deduction_80c"] == 0 and si["hra_received"] == 0 and si["metro_city"] is False
    assert si["parents_senior"] is False and si["self_family_senior"] is False


def test_parser_missing_salary_and_age_clarify() -> None:
    res = validate_extraction(_ext(extracted={}))
    assert res.status == "needs_clarification"
    assert {"gross_salary", "age_category"} <= {c["field"] for c in res.clarifications}


def test_parser_ambiguous_period_clarifies_gross_salary() -> None:
    res = validate_extraction(_ext(extracted={"age_category": "below60"}, ambiguities=[{"field": "gross_salary", "reason": "period unclear"}]))
    assert res.status == "needs_clarification"
    fields = {c["field"] for c in res.clarifications}
    assert "gross_salary" in fields and "age_category" not in fields


def test_parser_bare_small_salary_text_guard() -> None:
    res = validate_extraction(_ext(extracted={"age_category": "below60", "gross_salary": 960000}), text="I earn 80,000 salary. Age 30. Calculate my tax.")
    assert res.status == "needs_clarification"
    assert "gross_salary" in {c["field"] for c in res.clarifications}
    # A clear period word does not trigger the guard.
    ok = validate_extraction(_ext(extracted={"age_category": "below60", "gross_salary": 960000}), text="I earn 80,000 per month salary. Age 30.")
    assert ok.status == "ready"


def test_parser_hra_dependencies() -> None:
    res = validate_extraction(_ext(extracted={"gross_salary": 1_500_000, "age_category": "below60", "hra_received": 300_000, "rent_paid": 250_000}))
    assert res.status == "needs_clarification"
    assert {"basic_salary", "metro_city"} <= {c["field"] for c in res.clarifications}
    # No rent -> no HRA exemption needed -> ready.
    res2 = validate_extraction(_ext(extracted={"gross_salary": 1_200_000, "age_category": "below60", "hra_received": 200_000, "rent_paid": 0}))
    assert res2.status == "ready"
    # HRA zero: a metro_city ambiguity from the LLM is irrelevant and dropped.
    res3 = validate_extraction(_ext(extracted={"gross_salary": 1_200_000, "age_category": "below60", "hra_received": 0, "rent_paid": 480_000}, ambiguities=[{"field": "metro_city", "reason": "irrelevant"}]))
    assert res3.status == "ready"


def test_parser_80d_parents_above_25k_requires_senior_flag() -> None:
    ext = {"gross_salary": 1_200_000, "age_category": "below60", "deduction_80d_parents": 30_000}
    res = validate_extraction(_ext(extracted=ext))
    assert res.status == "needs_clarification"
    assert {c["field"] for c in res.clarifications} == {"parents_senior"}
    res2 = validate_extraction(_ext(extracted={**ext, "parents_senior": True}))
    assert res2.status == "ready" and res2.structured_input["parents_senior"] is True


def test_parser_contradictions() -> None:
    res = validate_extraction(_ext(extracted={"gross_salary": 800_000, "basic_salary": 1_000_000, "hra_received": 200_000, "age_category": "below60"}))
    assert res.status == "contradictory"
    assert any(c["field"] == "gross_salary" for c in res.clarifications)
    res2 = validate_extraction(_ext(extracted={"age_category": "below60", "gross_salary": 1_200_000}, contradictions=[{"fields": ["gross_salary"], "reason": "two different salaries"}]))
    assert res2.status == "contradictory"
    assert res2.clarifications and res2.clarifications[0]["field"] == "gross_salary"


def test_parser_out_of_scope_and_negative_salary() -> None:
    res = validate_extraction(_ext(is_salaried_salary_only=False, out_of_scope_reason="capital gains", extracted={"gross_salary": 1_200_000, "age_category": "below60"}))
    assert res.status == "out_of_scope" and res.structured_input is None and "capital gains" in res.message.lower()
    neg = validate_extraction(_ext(extracted={"gross_salary": -5, "age_category": "below60"}))
    assert neg.status == "needs_clarification"


def test_parser_ignores_unknown_extra_fields() -> None:
    res = validate_extraction(_ext(extracted={"gross_salary": 1_200_000, "age_category": "below60", "hallucinated_field": 99}))
    assert res.status == "ready"
    assert "hallucinated_field" not in res.structured_input
    assert res.structured_input["deduction_80c"] == 0


# ---------------------------------------------------------------------------
# Benchmark scoring & audit logic
# ---------------------------------------------------------------------------
def _perfect_prediction(case: dict) -> dict:
    exp = case["expected"]
    cits = {
        "hra_exemption": "ITA:s10(13A);Rule:2A",
        "standard_deduction": "ITA:s16(ia);FA2024:s10",
        "home_loan_interest_deduction": "ITA:s24(b)",
        "chapter_via_total": "ITA:s80C;ITA:s80CCD(1B);ITA:s80D",
        "total_income": "ITA:s115BAC(1A)",
        "income_tax_before_rebate": "FA2024:FirstSchedule-PartI-ParaA",
        "rebate_87a": "ITA:s87A",
        "income_tax_after_rebate": "ITA:s87A",
        "surcharge": "FA2024:PartI-ParaA-Surcharge",
        "cess": "FA2024:s2(11)",
        "total_tax_liability": "ITA:s87A;FA2024:PartI-ParaA-Surcharge;FA2024:s2(11)",
    }
    return {
        "old": {**exp["old"], "citations": cits},
        "new": {**exp["new"], "citations": cits},
        "recommended_regime": exp["recommended_regime"],
        "savings": exp["savings"],
        "reasons": ["test"],
    }


def test_score_perfect_and_bad_predictions() -> None:
    cases = load_cases()
    allowed = allowed_clause_ids()
    for case in cases[:15]:
        score = score_prediction(case, _perfect_prediction(case), allowed)
        assert score["valid"] and score["both_exact"] and score["recommendation_exact"]
        assert score["citation_coverage"] == 1.0
        assert score["citation_key_match_rate"] == 1.0
        assert score["audit_complete"] is True
    case = cases[0]
    exp = case["expected"]
    bad = {
        "old": {"total_tax_liability": exp["old"]["total_tax_liability"] + 1},
        "new": {"total_tax_liability": exp["new"]["total_tax_liability"]},
        "recommended_regime": exp["recommended_regime"],
    }
    score = score_prediction(case, bad, allowed)
    assert score["valid"] and not score["both_exact"] and not score["audit_complete"]
    none_score = score_prediction(case, None, allowed)
    assert none_score["valid"] is False and none_score["both_exact"] is False
