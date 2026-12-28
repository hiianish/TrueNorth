"""Unit tests for the deterministic validation/clarification layer of the parser (no API calls)."""

from __future__ import annotations

from project_a.parser.extractor import validate_extraction


def _ext(**kw):
    base = {"is_salaried_salary_only": True, "out_of_scope_reason": None, "extracted": {}, "contradictions": [], "ambiguities": []}
    base.update(kw)
    return base


def test_ready_applies_zero_defaults() -> None:
    res = validate_extraction(_ext(extracted={"gross_salary": 1_500_000, "age_category": "below60"}))
    assert res.status == "ready"
    si = res.structured_input
    assert si["gross_salary"] == 1_500_000 and si["age_category"] == "below60"
    assert si["deduction_80c"] == 0 and si["hra_received"] == 0 and si["metro_city"] is False
    assert si["parents_senior"] is False and si["self_family_senior"] is False


def test_missing_salary_and_age_clarify() -> None:
    res = validate_extraction(_ext(extracted={}))
    assert res.status == "needs_clarification"
    fields = {c["field"] for c in res.clarifications}
    assert {"gross_salary", "age_category"} <= fields


def test_ambiguous_period_clarifies_gross_salary() -> None:
    res = validate_extraction(_ext(extracted={"age_category": "below60"}, ambiguities=[{"field": "gross_salary", "reason": "period unclear"}]))
    assert res.status == "needs_clarification"
    fields = {c["field"] for c in res.clarifications}
    assert "gross_salary" in fields
    assert "age_category" not in fields


def test_hra_requires_basic_and_city_when_rent_positive() -> None:
    res = validate_extraction(_ext(extracted={"gross_salary": 1_500_000, "age_category": "below60", "hra_received": 300_000, "rent_paid": 250_000}))
    assert res.status == "needs_clarification"
    fields = {c["field"] for c in res.clarifications}
    assert {"basic_salary", "metro_city"} <= fields


def test_hra_no_rent_no_clarification_needed() -> None:
    res = validate_extraction(_ext(extracted={"gross_salary": 1_200_000, "age_category": "below60", "hra_received": 200_000, "rent_paid": 0}))
    assert res.status == "ready"


def test_80d_parents_above_25k_requires_senior_flag() -> None:
    ext = {"gross_salary": 1_200_000, "age_category": "below60", "deduction_80d_parents": 30_000}
    res = validate_extraction(_ext(extracted=ext))
    assert res.status == "needs_clarification"
    assert {c["field"] for c in res.clarifications} == {"parents_senior"}
    ext2 = {**ext, "parents_senior": True}
    res2 = validate_extraction(_ext(extracted=ext2))
    assert res2.status == "ready"
    assert res2.structured_input["parents_senior"] is True


def test_contradiction_detected_deterministically() -> None:
    res = validate_extraction(_ext(extracted={"gross_salary": 800_000, "basic_salary": 1_000_000, "hra_received": 200_000, "age_category": "below60"}))
    assert res.status == "contradictory"
    assert any(c["field"] == "gross_salary" for c in res.clarifications)


def test_llm_reported_contradiction() -> None:
    res = validate_extraction(_ext(extracted={"age_category": "below60", "gross_salary": 1_200_000}, contradictions=[{"fields": ["gross_salary"], "reason": "two different salaries"}]))
    assert res.status == "contradictory"
    assert res.clarifications and res.clarifications[0]["field"] == "gross_salary"


def test_out_of_scope() -> None:
    res = validate_extraction(_ext(is_salaried_salary_only=False, out_of_scope_reason="capital gains", extracted={"gross_salary": 1_200_000, "age_category": "below60"}))
    assert res.status == "out_of_scope"
    assert res.structured_input is None
    assert "capital gains" in res.message.lower()


def test_negative_salary_becomes_clarification() -> None:
    res = validate_extraction(_ext(extracted={"gross_salary": -5, "age_category": "below60"}))
    assert res.status == "needs_clarification"
