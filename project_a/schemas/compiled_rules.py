"""Pydantic structured-output models for LLM-compiled rules (Implementation C).

Field descriptions travel with the provider-enforced JSON schema, so the compile prompt
does not need to duplicate the JSON skeleton.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class Slab(BaseModel):
    up_to: int | None = Field(description="Inclusive upper bound of the income band in rupees; null for the last open-ended band.")
    rate: str = Field(description="Marginal tax rate as a decimal string, e.g. '0.05' for 5%.")


class StandardDeduction(BaseModel):
    old: int = Field(description="Standard deduction for the old regime, in whole rupees.")
    new: int = Field(description="Standard deduction for the new regime, in whole rupees.")
    clause_id: str = Field(description="Clause ID(s) from the rule text, joined with ';' if several apply.")


class OldSlabSet(BaseModel):
    below60: list[Slab] = Field(description="Old-regime slabs for age below 60, ordered low to high income.")
    senior60to79: list[Slab] = Field(description="Old-regime slabs for age 60 to 79, ordered low to high income.")
    super_senior80plus: list[Slab] = Field(description="Old-regime slabs for age 80+, ordered low to high income.")


class SlabClauseIds(BaseModel):
    old: str = Field(description="Clause ID(s) for old-regime slabs.")
    new: str = Field(description="Clause ID(s) for new-regime slabs.")


class HraRules(BaseModel):
    clause_id: str = Field(description="Clause ID(s) for HRA exemption.")
    metro_percent: str = Field(description="Metro-city HRA limit as a decimal string, e.g. '0.50'.")
    non_metro_percent: str = Field(description="Non-metro HRA limit as a decimal string, e.g. '0.40'.")
    rent_base_percent: str = Field(description="Rent-paid threshold as a decimal fraction of salary, e.g. '0.10'.")


class DeductionRules(BaseModel):
    c80c_cap: int = Field(alias="80c_cap", description="Section 80C cap in rupees.")
    c80c_clause_id: str = Field(alias="80c_clause_id", description="Clause ID(s) for 80C.")
    c80ccd_1b_cap: int = Field(alias="80ccd_1b_cap", description="Section 80CCD(1B) cap in rupees.")
    c80ccd_1b_clause_id: str = Field(alias="80ccd_1b_clause_id", description="Clause ID(s) for 80CCD(1B).")
    c80d_self_family_cap: int = Field(alias="80d_self_family_cap", description="80D self/family cap (non-senior) in rupees.")
    c80d_self_family_senior_cap: int = Field(alias="80d_self_family_senior_cap", description="80D self/family senior-citizen cap in rupees.")
    c80d_parents_cap: int = Field(alias="80d_parents_cap", description="80D parents cap (non-senior) in rupees.")
    c80d_parents_senior_cap: int = Field(alias="80d_parents_senior_cap", description="80D parents senior-citizen cap in rupees.")
    c80d_preventive_cap: int = Field(alias="80d_preventive_cap", description="80D preventive health check-up sub-limit in rupees.")
    c80d_clause_id: str = Field(alias="80d_clause_id", description="Clause ID(s) for 80D.")
    home_loan_interest_cap: int = Field(description="Self-occupied home-loan interest cap in rupees.")
    home_loan_clause_id: str = Field(description="Clause ID(s) for home-loan interest.")


class RebateRule(BaseModel):
    income_limit: int = Field(description="Total-income limit for the section 87A rebate, in rupees.")
    max_rebate: int = Field(description="Maximum rebate amount in rupees.")
    marginal_relief: bool = Field(description="True only if the rule text provides marginal relief above the income limit.")
    clause_id: str = Field(description="Clause ID(s) for the rebate.")


class RebateRules(BaseModel):
    old: RebateRule
    new: RebateRule


class SurchargeBand(BaseModel):
    above: int = Field(description="Total income threshold in rupees that must be EXCEEDED for this surcharge rate.")
    rate: str = Field(description="Surcharge rate as a decimal string, e.g. '0.10' for 10%.")


class SurchargeRules(BaseModel):
    old: list[SurchargeBand] = Field(description="Old-regime surcharge bands, ordered low to high threshold.")
    new: list[SurchargeBand] = Field(description="New-regime surcharge bands, ordered low to high threshold.")
    clause_id: str = Field(description="Clause ID(s) for surcharge.")
    marginal_relief_clause_id: str = Field(description="Clause ID(s) for surcharge marginal relief.")


class CessRule(BaseModel):
    rate: str = Field(description="Health and education cess rate as a decimal string, e.g. '0.04'.")
    clause_id: str = Field(description="Clause ID(s) for cess.")


class RoundingRule(BaseModel):
    mode: Literal["half_up_rupee_per_line"] = Field(description="Rounding mode stated in the rule text.")
    clause_id: str = Field(description="Clause ID(s) for rounding.")


class CompiledRules(BaseModel):
    """Full executable rulebook compiled from official rule text (fields match engine config schema)."""

    version: str = Field(description="'rules-v1' for FY2024-25 or 'rules-v2' for FY2025-26.") 
    financial_year: Literal["FY2024-25", "FY2025-26"]
    assessment_year: str = Field(description="Assessment year label stated in the rule text, e.g. 'AY2025-26'.")
    sources: list[str] = Field(description="Short source strings taken from the rule text.")
    standard_deduction: StandardDeduction
    old_slabs: OldSlabSet
    new_slabs: list[Slab] = Field(description="New-regime slabs, ordered low to high income.")
    slab_clause_ids: SlabClauseIds
    new_regime_disallowances_clause_id: str = Field(description="Clause ID(s) for deductions disallowed in the new regime.")
    hra: HraRules
    deductions: DeductionRules
    rebate: RebateRules
    surcharge: SurchargeRules
    cess: CessRule
    rounding: RoundingRule
