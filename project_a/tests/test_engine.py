"""Tests for the Project A hand-coded income-tax engine.

The expected values in test_cases.json were generated first from the independent
rule oracle (oracle.py) and, for 40+ checks, verified against the official CBDT
Income Tax Calculator (official_calculator_checks.csv).
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from project_a.engine import HandCodedEngine, TaxInput
from project_a.tests.oracle import EXPECTED_FIELDS

HERE = Path(__file__).resolve().parent
CASES_FILE = HERE / "test_cases.json"
DATA = json.loads(CASES_FILE.read_text(encoding="utf-8"))
CASES = DATA["cases"]
ENGINE = HandCodedEngine()


def _case(case_id: str) -> dict:
    for c in CASES:
        if c["id"] == case_id:
            return c
    raise KeyError(case_id)


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_case_matches_expected(case: dict) -> None:
    result = ENGINE.calculate(case["input"])
    expected = case["expected"]
    assert result.old_regime.total_tax_liability == expected["old"]["total_tax_liability"]
    assert result.new_regime.total_tax_liability == expected["new"]["total_tax_liability"]
    assert result.recommended_regime == expected["recommended_regime"]
    assert result.savings == expected["savings"]
    for field in EXPECTED_FIELDS:
        assert getattr(result.old_regime, field) == expected["old"][field], f"old.{field} mismatch for {case['id']}"
        assert getattr(result.new_regime, field) == expected["new"][field], f"new.{field} mismatch for {case['id']}"


def test_suite_size_requirement() -> None:
    assert len(CASES) >= 200
    # Ensure both recommendation outcomes appear in the suite.
    recs = {c["expected"]["recommended_regime"] for c in CASES}
    assert recs == {"old", "new"}


def test_every_amount_line_is_traced_to_a_clause() -> None:
    traced_fields = [
        "gross_salary", "hra_exemption", "standard_deduction", "salary_after_exemptions",
        "home_loan_interest_deduction", "gross_total_income", "chapter_via_total", "total_income",
        "income_tax_before_rebate", "rebate_87a", "income_tax_after_rebate", "surcharge", "cess",
        "total_tax_liability",
    ]
    seen_steps: set[str] = set()
    for case in CASES:
        result = ENGINE.calculate(case["input"])
        for regime_result in (result.old_regime, result.new_regime):
            by_step = {step.step: step for step in regime_result.trace}
            for step in regime_result.trace:
                assert step.clause_id and step.clause_id.strip(), f"missing clause id in {step.step}"
                assert step.label
            for field in traced_fields:
                assert field in by_step, f"{field} missing from trace"
                assert by_step[field].amount == getattr(regime_result, field), f"trace amount mismatch {field}"
                seen_steps.add(field)
            # arithmetic identities
            assert regime_result.total_tax_liability == (
                regime_result.income_tax_after_rebate + regime_result.surcharge + regime_result.cess
            )
            assert regime_result.income_tax_after_rebate == (
                regime_result.income_tax_before_rebate - regime_result.rebate_87a
            )
            assert regime_result.surcharge == (
                regime_result.surcharge_before_relief - regime_result.surcharge_marginal_relief
            )
            assert regime_result.cess == round((regime_result.income_tax_after_rebate + regime_result.surcharge) * 0.04 + 1e-9)
            assert regime_result.gross_total_income == max(
                0, regime_result.salary_after_exemptions - regime_result.home_loan_interest_deduction
            )
            assert regime_result.total_income == regime_result.gross_total_income - regime_result.chapter_via_total
    assert seen_steps == set(traced_fields)


def test_10x_determinism() -> None:
    sample_ids = ["compare_00", "rebate_new_FY2024-25_750000", "surcharge_new_FY2024-25_5000000_+1", "hra_00_rent_term_binds"]
    for case_id in sample_ids:
        case = _case(case_id)
        outputs = [ENGINE.calculate(case["input"]).model_dump() for _ in range(10)]
        assert all(o == outputs[0] for o in outputs), f"non-deterministic output for {case_id}"


def test_fy24_new_regime_7L_rebate_and_marginal_relief() -> None:
    base = {"financial_year": "FY2024-25", "gross_salary": 700_000 + 75_000}
    assert ENGINE.calculate(base).new_regime.total_tax_liability == 0
    r_10k = ENGINE.calculate({**base, "gross_salary": base["gross_salary"] + 10_000})
    assert r_10k.new_regime.total_tax_liability == 10_400  # 10,000 tax + 400 cess
    r_50k = ENGINE.calculate({**base, "gross_salary": base["gross_salary"] + 50_000})
    assert r_50k.new_regime.total_tax_liability == 26_000  # 25,000 + 1,000 cess


def test_old_regime_87a_cliff() -> None:
    at_limit = {"financial_year": "FY2024-25", "gross_salary": 500_000 + 50_000}
    r = ENGINE.calculate(at_limit)
    assert r.old_regime.total_tax_liability == 0
    assert r.old_regime.rebate_87a == 12_500
    r2 = ENGINE.calculate({**at_limit, "gross_salary": at_limit["gross_salary"] + 1})
    assert r2.old_regime.rebate_87a == 0
    assert r2.old_regime.total_tax_liability == 13_000  # 12,500 + 4% cess (12,500.2 rounds to 12,500)


def test_surcharge_marginal_relief_values() -> None:
    # New regime FY 2024-25 at total income 50,00,001 (gross = total + 75,000)
    r = ENGINE.calculate({"financial_year": "FY2024-25", "gross_salary": 5_000_001 + 75_000})
    assert r.new_regime.surcharge == 1
    assert r.new_regime.surcharge_marginal_relief > 0
    assert r.new_regime.total_tax_liability == 1_237_601
    # Old regime at 50,00,001 total income (gross = total + 50,000)
    r_old = ENGINE.calculate({"financial_year": "FY2024-25", "gross_salary": 5_000_001 + 50_000})
    assert r_old.old_regime.total_tax_liability == 1_365_001
    # Old regime > 5 crore: 37% applies but marginal relief caps it at threshold+excess
    r_old5 = ENGINE.calculate({"financial_year": "FY2024-25", "gross_salary": 50_000_001 + 50_000})
    assert r_old5.old_regime.surcharge == 3_703_126
    assert r_old5.old_regime.total_tax_liability == 19_256_251
    # New regime never uses 37% above 5 crore
    r_new5 = ENGINE.calculate({"financial_year": "FY2024-25", "gross_salary": 50_000_001 + 75_000})
    assert r_new5.new_regime.surcharge == 3_672_500
    assert r_new5.new_regime.total_tax_liability == 19_097_000


def test_tie_breaks_to_new_regime() -> None:
    r = ENGINE.calculate({"financial_year": "FY2024-25", "gross_salary": 100_000})
    assert r.old_regime.total_tax_liability == r.new_regime.total_tax_liability == 0
    assert r.recommended_regime == "new"
    assert r.savings == 0
    assert any("same total tax liability" in reason for reason in r.reasons)


def test_reasons_explain_winner() -> None:
    r_old = ENGINE.calculate(_case("compare_00")["input"])
    assert r_old.recommended_regime == "old"
    assert any("old regime is cheaper" in x.lower() for x in r_old.reasons)
    assert any("chapter vi-a" in x.lower() for x in r_old.reasons)
    r_new = ENGINE.calculate({"financial_year": "FY2024-25", "gross_salary": 1_500_000})
    assert r_new.recommended_regime == "new"
    assert any("new regime is cheaper" in x.lower() for x in r_new.reasons)


@pytest.mark.parametrize(
    "bad_input",
    [
        {"financial_year": "FY2024-25", "gross_salary": -1},
        {"financial_year": "FY2024-25", "gross_salary": 100_000, "basic_salary": 90_000, "hra_received": 20_000},
        {"financial_year": "FY2024-25", "gross_salary": 100_000, "hra_received": 20_000, "rent_paid": 10_000},
        {"financial_year": "FY2024-25", "gross_salary": 100_000, "deduction_80c": -5},
        {"financial_year": "FY2023-24", "gross_salary": 100_000},
        {"financial_year": "FY2024-25", "gross_salary": 100_000, "unknown_field": 1},
    ],
)
def test_invalid_inputs_rejected(bad_input: dict) -> None:
    with pytest.raises(ValidationError):
        TaxInput.model_validate(bad_input)


def test_dict_and_model_inputs_equivalent() -> None:
    case = _case("all_deductions_stacked_FY2024-25")
    r1 = ENGINE.calculate(case["input"])
    r2 = ENGINE.calculate(TaxInput.model_validate(case["input"]))
    assert r1.model_dump() == r2.model_dump()
