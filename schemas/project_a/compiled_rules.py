"""Pydantic structured-output models for LLM-compiled rules (Implementation C)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class Slab(BaseModel):
    up_to: int | None = Field(description="Inclusive upper bound of the income band in rupees; null for the last open-ended band.")
    rate: str = Field(description="Marginal tax rate as a decimal string, e.g. '0.05' for 5%.")


class StandardDeduction(BaseModel):
    old: int
    new: int
    clause_id: str


class OldSlabSet(BaseModel):
    below60: list[Slab]
    senior60to79: list[Slab]
    super_senior80plus: list[Slab]


class SlabClauseIds(BaseModel):
    old: str
    new: str


class HraRules(BaseModel):
    clause_id: str
    metro_percent: str
    non_metro_percent: str
    rent_base_percent: str


class DeductionRules(BaseModel):
    c80c_cap: int = Field(alias="80c_cap")
    c80c_clause_id: str = Field(alias="80c_clause_id")
    c80ccd_1b_cap: int = Field(alias="80ccd_1b_cap")
    c80ccd_1b_clause_id: str = Field(alias="80ccd_1b_clause_id")
    c80d_self_family_cap: int = Field(alias="80d_self_family_cap")
    c80d_self_family_senior_cap: int = Field(alias="80d_self_family_senior_cap")
    c80d_parents_cap: int = Field(alias="80d_parents_cap")
    c80d_parents_senior_cap: int = Field(alias="80d_parents_senior_cap")
    c80d_preventive_cap: int = Field(alias="80d_preventive_cap")
    c80d_clause_id: str = Field(alias="80d_clause_id")
    home_loan_interest_cap: int
    home_loan_clause_id: str


class RebateRule(BaseModel):
    income_limit: int
    max_rebate: int
    marginal_relief: bool
    clause_id: str


class RebateRules(BaseModel):
    old: RebateRule
    new: RebateRule


class SurchargeBand(BaseModel):
    above: int = Field(description="Total income threshold that must be exceeded for this surcharge rate.")
    rate: str


class SurchargeRules(BaseModel):
    old: list[SurchargeBand]
    new: list[SurchargeBand]
    clause_id: str
    marginal_relief_clause_id: str


class CessRule(BaseModel):
    rate: str
    clause_id: str


class RoundingRule(BaseModel):
    mode: Literal["half_up_rupee_per_line"]
    clause_id: str


class CompiledRules(BaseModel):
    """Full executable rulebook compiled from official rule text (fields match engine config schema)."""

    version: str
    financial_year: Literal["FY2024-25", "FY2025-26"]
    assessment_year: str
    sources: list[str]
    standard_deduction: StandardDeduction
    old_slabs: OldSlabSet
    new_slabs: list[Slab]
    slab_clause_ids: SlabClauseIds
    new_regime_disallowances_clause_id: str
    hra: HraRules
    deductions: DeductionRules
    rebate: RebateRules
    surcharge: SurchargeRules
    cess: CessRule
    rounding: RoundingRule
