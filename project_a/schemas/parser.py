"""Pydantic structured-output models for the plain-language parser extraction step.

Field descriptions are part of the provider-enforced schema, so the prompt does not need
to duplicate the JSON skeleton.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

AgeCategory = Literal["below60", "senior60to79", "super_senior80plus"]


class ExtractedFacts(BaseModel):
    """Facts stated by the user. Unknown or unstated values are null; the deterministic layer applies defaults."""

    gross_salary: int | None = Field(
        default=None,
        description="Annual gross taxable salary in whole rupees (not CTC or in-hand). Null if not stated or period unclear.",
    )
    age_category: AgeCategory | None = Field(
        default=None,
        description="below60 (<60), senior60to79 (60-79), super_senior80plus (80+). Null if not stated or uncertain.",
    )
    basic_salary: int | None = Field(default=None, description="Annual basic salary in whole rupees; null if not stated.")
    dearness_allowance: int | None = Field(default=None, description="Annual dearness allowance (DA) in whole rupees; null if not stated.")
    hra_received: int | None = Field(default=None, description="Annual HRA received in whole rupees; null if not stated.")
    rent_paid: int | None = Field(default=None, description="Annual rent paid in whole rupees; null if not stated.")
    metro_city: bool | None = Field(
        default=None,
        description="True only for Delhi, Mumbai, Kolkata or Chennai; false for any other named city; null if no city stated.",
    )
    deduction_80c: int | None = Field(
        default=None,
        description="Raw annual amount claimed under 80C (PPF, ELSS, LIC premium, tuition fees, home-loan principal, etc.) in rupees; null if none.",
    )
    deduction_80ccd_1b: int | None = Field(default=None, description="Annual self NPS contribution under 80CCD(1B) in rupees; null if not stated.")
    deduction_80d_self_family: int | None = Field(
        default=None, description="Annual 80D medical insurance/expenditure for self, spouse or children (excluding preventive check-up) in rupees; null if not stated."
    )
    deduction_80d_self_family_preventive: int | None = Field(
        default=None, description="Annual preventive health check-up amount for self/family in rupees; null if not stated."
    )
    self_family_senior: bool | None = Field(
        default=None, description="True if self or spouse is stated 60+; false if stated younger/not senior; null if unknown."
    )
    deduction_80d_parents: int | None = Field(
        default=None, description="Annual 80D medical insurance/expenditure for parents (excluding preventive check-up) in rupees; null if not stated."
    )
    deduction_80d_parents_preventive: int | None = Field(
        default=None, description="Annual preventive health check-up amount for parents in rupees; null if not stated."
    )
    parents_senior: bool | None = Field(
        default=None, description="True if any parent is stated 60+; false if stated not senior; null if unknown."
    )
    home_loan_interest_self_occupied: int | None = Field(
        default=None, description="Annual interest on a self-occupied home loan in rupees; null if not stated."
    )


class ContradictionItem(BaseModel):
    fields: list[str] = Field(description="Fields involved in the conflict.")
    reason: str = Field(description="Short description of the conflict.")


class AmbiguityItem(BaseModel):
    field: str = Field(description="Field whose value is unknown, approximate or ambiguous.")
    reason: str = Field(description="Short reason the field is ambiguous.")


class ParserExtraction(BaseModel):
    """Output of the plain-language extraction step; no tax is calculated here."""

    is_salaried_salary_only: bool = Field(
        description="True only if the description is within salary-only scope; false for out-of-scope income or items."
    )
    out_of_scope_reason: str | None = Field(
        default=None, description="Short reason when is_salaried_salary_only is false; otherwise null."
    )
    extracted: ExtractedFacts
    contradictions: list[ContradictionItem]
    ambiguities: list[AmbiguityItem]
    notes: str | None = Field(default=None, description="Optional short notes; otherwise null.")
