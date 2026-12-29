"""Shared input/output models for the Project A income-tax engine."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

FinancialYear = Literal["FY2024-25", "FY2025-26"]
AgeCategory = Literal["below60", "senior60to79", "super_senior80plus"]
Regime = Literal["old", "new"]


class TaxInput(BaseModel):
    """Structured salary-only tax input. All monetary values are whole rupees."""

    model_config = ConfigDict(extra="forbid")

    financial_year: FinancialYear
    age_category: AgeCategory = "below60"

    # Salary components (gross salary includes basic, DA, HRA and other taxable salary)
    gross_salary: int = Field(ge=0)
    basic_salary: int = Field(default=0, ge=0)
    dearness_allowance: int = Field(default=0, ge=0)
    hra_received: int = Field(default=0, ge=0)
    rent_paid: int = Field(default=0, ge=0)
    metro_city: bool = False  # Delhi, Mumbai, Kolkata or Chennai

    # Old-regime deductions (not available in new regime)
    deduction_80c: int = Field(default=0, ge=0)
    deduction_80ccd_1b: int = Field(default=0, ge=0)
    deduction_80d_self_family: int = Field(default=0, ge=0)
    deduction_80d_self_family_preventive: int = Field(default=0, ge=0)
    self_family_senior: bool = False
    deduction_80d_parents: int = Field(default=0, ge=0)
    deduction_80d_parents_preventive: int = Field(default=0, ge=0)
    parents_senior: bool = False
    home_loan_interest_self_occupied: int = Field(default=0, ge=0)

    @model_validator(mode="after")
    def _check_salary_components(self) -> "TaxInput":
        components = self.basic_salary + self.dearness_allowance + self.hra_received
        if components > self.gross_salary:
            raise ValueError(
                "basic_salary + dearness_allowance + hra_received cannot exceed gross_salary; "
                "gross salary should include these components"
            )
        if self.hra_received > 0 and self.rent_paid > 0 and (self.basic_salary + self.dearness_allowance) == 0:
            raise ValueError(
                "basic_salary + dearness_allowance is required to compute HRA exemption when "
                "hra_received > 0 and rent_paid > 0"
            )
        return self


class TraceStep(BaseModel):
    """One explainable step. Every rupee amount carries a clause citation."""

    step: str
    label: str
    clause_id: str
    amount: int | None = None
    formula: str | None = None
    detail: str = ""


class RegimeResult(BaseModel):
    regime: Regime
    gross_salary: int
    hra_exemption: int
    standard_deduction: int
    salary_after_exemptions: int
    home_loan_interest_deduction: int
    gross_total_income: int
    deduction_80c: int
    deduction_80ccd_1b: int
    deduction_80d: int
    deduction_80d_self_family: int
    deduction_80d_parents: int
    chapter_via_total: int
    total_income: int
    income_tax_before_rebate: int
    rebate_87a: int
    income_tax_after_rebate: int
    surcharge_before_relief: int
    surcharge_marginal_relief: int
    surcharge: int
    cess: int
    total_tax_liability: int
    trace: list[TraceStep]


class TaxResult(BaseModel):
    financial_year: FinancialYear
    assessment_year: str
    old_regime: RegimeResult
    new_regime: RegimeResult
    recommended_regime: Regime
    savings: int
    reasons: list[str]
    rule_version: str
    engine: str
    metadata: dict[str, Any] = Field(default_factory=dict)
