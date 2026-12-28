"""Pydantic structured-output models for the query-time LLM income-tax implementation."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class RegimeCitations(BaseModel):
    hra_exemption: str
    standard_deduction: str
    home_loan_interest_deduction: str
    chapter_via_total: str
    total_income: str
    income_tax_before_rebate: str
    rebate_87a: str
    income_tax_after_rebate: str
    surcharge: str
    cess: str
    total_tax_liability: str


class RegimeAnswer(BaseModel):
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
    old: RegimeAnswer
    new: RegimeAnswer
    recommended_regime: Literal["old", "new"]
    savings: int
    reasons: list[str]
