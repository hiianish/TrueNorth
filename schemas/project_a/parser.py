"""Pydantic structured-output models for the plain-language parser extraction step."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class ExtractedFacts(BaseModel):
    gross_salary: int | None = None
    age_category: Literal["below60", "senior60to79", "super_senior80plus"] | None = None
    basic_salary: int | None = None
    dearness_allowance: int | None = None
    hra_received: int | None = None
    rent_paid: int | None = None
    metro_city: bool | None = None
    deduction_80c: int | None = None
    deduction_80ccd_1b: int | None = None
    deduction_80d_self_family: int | None = None
    deduction_80d_self_family_preventive: int | None = None
    self_family_senior: bool | None = None
    deduction_80d_parents: int | None = None
    deduction_80d_parents_preventive: int | None = None
    parents_senior: bool | None = None
    home_loan_interest_self_occupied: int | None = None


class ContradictionItem(BaseModel):
    fields: list[str]
    reason: str


class AmbiguityItem(BaseModel):
    field: str
    reason: str


class ParserExtraction(BaseModel):
    is_salaried_salary_only: bool
    out_of_scope_reason: str | None = None
    extracted: ExtractedFacts
    contradictions: list[ContradictionItem]
    ambiguities: list[AmbiguityItem]
    notes: str | None = None
