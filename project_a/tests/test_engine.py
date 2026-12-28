"""Tests for the Project A hand-coded income-tax engine.

The expected values in test_cases.json were generated first from the independent
rule oracle (oracle.py) and, for 34 checks per financial year, verified against the
official CBDT Income Tax Calculator (official_calculator_checks*.csv).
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
VALID_INPUT_FIELDS = set(CASES[0]["input"].keys())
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


# ---------------------------------------------------------------------------
# Dataset & rule configuration checks (merged from dedicated test files)
# ---------------------------------------------------------------------------
ROOT = Path(__file__).resolve().parents[2]
LANG = json.loads((HERE / "plain_language_cases.json").read_text(encoding="utf-8"))
CONFIG24 = json.loads((ROOT / "project_a/engine/config/fy2024_25_hand_written_rules.json").read_text(encoding="utf-8"))
CONFIG25 = json.loads((ROOT / "project_a/engine/config/fy2025_26_hand_written_rules.json").read_text(encoding="utf-8"))


def test_structured_suite_complete_both_years() -> None:
    by_fy = {"FY2024-25": 0, "FY2025-26": 0}
    for c in CASES:
        assert c["input"]["financial_year"] in by_fy
        by_fy[c["input"]["financial_year"]] += 1
        for regime in ("old", "new"):
            assert set(c["expected"][regime].keys()) == set(EXPECTED_FIELDS), f"{c['id']} {regime}"
            assert all(isinstance(c["expected"][regime][f], int) for f in EXPECTED_FIELDS)
        assert c["expected"]["recommended_regime"] in ("old", "new")
        assert c["expected"]["savings"] >= 0 and c["tags"]
    assert by_fy["FY2024-25"] >= 200 and by_fy["FY2025-26"] >= 150


def test_structured_suite_threshold_coverage() -> None:
    all_tags = [t for c in CASES for t in c["tags"]]
    for required_tag in [
        "old_slab_boundary", "new_slab_boundary", "rebate_87a_old", "rebate_87a_new",
        "marginal_relief_87a", "hra", "deduction_80c", "deduction_80ccd_1b", "deduction_80d",
        "senior_citizen_parents", "home_loan_interest", "surcharge", "surcharge_marginal_relief",
        "standard_deduction_edge", "regime_comparison",
    ]:
        assert required_tag in all_tags, f"missing tag {required_tag}"


def test_50_plain_language_descriptions() -> None:
    cases = LANG["cases"]
    assert len(cases) == 50 and LANG["count"] == 50
    assert len({c["id"] for c in cases}) == 50
    from collections import Counter

    statuses = Counter(c["expected_status"] for c in cases)
    assert statuses["ready"] >= 20 and statuses["needs_clarification"] >= 10
    assert statuses["contradictory"] >= 5 and statuses["out_of_scope"] >= 3
    assert "hinglish" in " ".join(c["style"] for c in cases).lower()
    for c in cases:
        assert c["text"].strip() and isinstance(c["expected_fields"], dict)
        for k in c["expected_fields"]:
            assert k in VALID_INPUT_FIELDS, f"{c['id']} bad expected field {k}"
        if c["expected_status"] == "ready":
            assert "gross_salary" in c["expected_fields"] and "age_category" in c["expected_fields"]
            assert not c["expected_clarifications"]
        elif c["expected_status"] in ("needs_clarification", "contradictory"):
            assert c["expected_clarifications"], f"{c['id']} should specify clarification topics"
        elif c["expected_status"] == "out_of_scope":
            assert any(w in c["notes"].lower() for w in ("other income", "scope", "excluded"))


def test_rule_configs_official_values() -> None:
    assert CONFIG24["financial_year"] == "FY2024-25" and CONFIG25["financial_year"] == "FY2025-26"
    assert CONFIG24["standard_deduction"]["old"] == CONFIG25["standard_deduction"]["old"] == 50000
    assert CONFIG24["standard_deduction"]["new"] == CONFIG25["standard_deduction"]["new"] == 75000
    assert [(s["up_to"], s["rate"]) for s in CONFIG24["new_slabs"]] == [
        (300000, "0"), (700000, "0.05"), (1000000, "0.10"), (1200000, "0.15"), (1500000, "0.20"), (None, "0.30")
    ]
    assert [(s["up_to"], s["rate"]) for s in CONFIG25["new_slabs"]] == [
        (400000, "0"), (800000, "0.05"), (1200000, "0.10"), (1600000, "0.15"),
        (2000000, "0.20"), (2400000, "0.25"), (None, "0.30"),
    ]
    assert CONFIG24["rebate"]["old"]["income_limit"] == 500000
    assert CONFIG24["rebate"]["old"]["max_rebate"] == 12500 and CONFIG24["rebate"]["old"]["marginal_relief"] is False
    assert CONFIG24["rebate"]["new"] == {**CONFIG24["rebate"]["new"], "income_limit": 700000, "max_rebate": 25000, "marginal_relief": True}
    assert CONFIG25["rebate"]["new"]["income_limit"] == 1200000
    assert CONFIG25["rebate"]["new"]["max_rebate"] == 60000 and CONFIG25["rebate"]["new"]["marginal_relief"] is True
    assert CONFIG25["deductions"]["80c_cap"] == 150000 and CONFIG25["deductions"]["80ccd_1b_cap"] == 50000
    assert CONFIG25["deductions"]["80d_parents_senior_cap"] == 50000 and CONFIG25["deductions"]["80d_preventive_cap"] == 5000
    assert CONFIG25["deductions"]["home_loan_interest_cap"] == 200000
    assert [b["rate"] for b in CONFIG24["surcharge"]["old"]] == ["0.10", "0.15", "0.25", "0.37"]
    assert [b["rate"] for b in CONFIG24["surcharge"]["new"]] == ["0.10", "0.15", "0.25"]
