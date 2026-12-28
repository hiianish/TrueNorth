"""Tests for provider-enforced structured output models (no API calls)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from schemas.project_a.compiled_rules import CompiledRules
from schemas.project_a.parser import ParserExtraction
from schemas.project_a.query_time import QueryTimeAnswer, RegimeAnswer, RegimeCitations

ROOT = Path(__file__).resolve().parents[2]


def test_compiled_rules_model_validates_hand_config_and_baseline_compiled() -> None:
    hand = json.loads((ROOT / "project_a/engine/config/fy2024_25_hand_written_rules.json").read_text(encoding="utf-8"))
    # Hand config has same semantic fields; sources list / clause ids fit and aliases map back.
    model = CompiledRules.model_validate(hand)
    dumped = model.model_dump(by_alias=True)
    assert dumped["deductions"]["80c_cap"] == 150000
    assert dumped["financial_year"] == "FY2024-25"
    compiled = json.loads((ROOT / "project_a/compiled/rules/fy2024_25_llm_written_rules_REVIEWED.json").read_text(encoding="utf-8"))
    m2 = CompiledRules.model_validate(compiled)
    assert m2.new_slabs[0].up_to == 300000 and m2.rebate.new.income_limit == 700000


def test_compiled_rules_model_rejects_bad_types() -> None:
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
    assert "properties" in schema and "old" in schema["properties"] and "recommended_regime" in schema["properties"]
    bad = {"old": reg, "new": reg, "recommended_regime": "middle", "savings": 0, "reasons": []}
    with pytest.raises(ValidationError):
        QueryTimeAnswer.model_validate(bad)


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
    schema = ParserExtraction.model_json_schema()
    assert "extracted" in schema["properties"]
    with pytest.raises(ValidationError):
        ParserExtraction.model_validate({**payload, "is_salaried_salary_only": "maybe"})
