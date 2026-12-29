"""Pydantic structured-output models for the query-time LLM income-tax implementation.

Field descriptions travel with the provider-enforced JSON schema, so prompt text does not
need to repeat the JSON skeleton.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field

ClauseId = Annotated[
    str,
    Field(description="Clause ID(s) exactly as they appear inside [CLAUSE: ...] tags in the rule text; join multiple IDs with ';'."),
]


class RegimeCitations(BaseModel):
    """Clause ID for each rupee line in a regime answer."""

    hra_exemption: ClauseId
    standard_deduction: ClauseId
    home_loan_interest_deduction: ClauseId
    chapter_via_total: ClauseId
    total_income: ClauseId
    income_tax_before_rebate: ClauseId
    rebate_87a: ClauseId
    income_tax_after_rebate: ClauseId
    surcharge: ClauseId
    cess: ClauseId
    total_tax_liability: ClauseId


class RegimeAnswer(BaseModel):
    """One regime's tax breakdown; every amount is a whole-rupee integer after line-level rounding."""

    hra_exemption: int
    standard_deduction: int
    home_loan_interest_deduction: int
    chapter_via_total: int
    total_income: int
    income_tax_before_rebate: int
    rebate_87a: int
    income_tax_after_rebate: int
    surcharge: int
    cess: int
    total_tax_liability: int
    citations: RegimeCitations


class QueryTimeAnswer(BaseModel):
    """Complete query-time tax answer for both regimes."""

    old: RegimeAnswer
    new: RegimeAnswer
    recommended_regime: Literal["old", "new"] = Field(
        description="Regime with the lower total_tax_liability; choose 'new' on an exact tie."
    )
    savings: int = Field(description="Absolute difference between the two regimes' total_tax_liability, in rupees.")
    reasons: list[str] = Field(description="Short explanation of why the recommended regime is cheaper.")
