"""Dataset completeness checks for the Project A test suites and baseline rule config."""

from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent

CASES = json.loads((HERE / "test_cases.json").read_text(encoding="utf-8"))
LANG = json.loads((HERE / "plain_language_cases.json").read_text(encoding="utf-8"))
CONFIG = json.loads((ROOT / "project_a/engine/config/fy2024_25_hand_written_rules.json").read_text(encoding="utf-8"))
ORACLE_FIELDS = [
    "hra_exemption", "standard_deduction", "salary_after_exemptions", "home_loan_interest_deduction",
    "gross_total_income", "deduction_80c", "deduction_80ccd_1b", "deduction_80d",
    "deduction_80d_self_family", "deduction_80d_parents", "chapter_via_total", "total_income",
    "income_tax_before_rebate", "rebate_87a", "income_tax_after_rebate", "surcharge", "cess",
    "total_tax_liability",
]
VALID_INPUT_FIELDS = set(CASES["cases"][0]["input"].keys())


def test_structured_suite_complete_both_years() -> None:
    cases = CASES["cases"]
    assert len(cases) >= 400
    by_fy = {"FY2024-25": 0, "FY2025-26": 0}
    ids = [c["id"] for c in cases]
    assert len(ids) == len(set(ids))
    for c in cases:
        assert c["input"]["financial_year"] in by_fy
        by_fy[c["input"]["financial_year"]] += 1
        assert set(c["input"].keys()) == VALID_INPUT_FIELDS
        for regime in ("old", "new"):
            assert set(c["expected"][regime].keys()) == set(ORACLE_FIELDS), f"{c['id']} {regime}"
            assert all(isinstance(c["expected"][regime][f], int) for f in ORACLE_FIELDS)
        assert c["expected"]["recommended_regime"] in ("old", "new")
        assert c["expected"]["savings"] >= 0
        assert c["tags"]
    assert by_fy["FY2024-25"] >= 200
    assert by_fy["FY2025-26"] >= 150


def test_structured_suite_threshold_coverage() -> None:
    all_tags = [t for c in CASES["cases"] for t in c["tags"]]
    for required_tag in [
        "old_slab_boundary", "new_slab_boundary", "rebate_87a_old", "rebate_87a_new",
        "marginal_relief_87a", "hra", "deduction_80c", "deduction_80ccd_1b", "deduction_80d",
        "senior_citizen_parents", "home_loan_interest", "surcharge", "surcharge_marginal_relief",
        "standard_deduction_edge", "regime_comparison",
    ]:
        assert required_tag in all_tags, f"missing tag {required_tag}"


def test_50_plain_language_descriptions() -> None:
    cases = LANG["cases"]
    assert len(cases) == 50
    assert LANG["count"] == 50
    assert len({c["id"] for c in cases}) == 50
    from collections import Counter

    statuses = Counter(c["expected_status"] for c in cases)
    assert statuses["ready"] >= 20
    assert statuses["needs_clarification"] >= 10
    assert statuses["contradictory"] >= 5
    assert statuses["out_of_scope"] >= 3
    styles = " ".join(c["style"] for c in cases).lower()
    assert "hinglish" in styles
    for c in cases:
        assert c["text"].strip()
        assert isinstance(c["expected_fields"], dict)
        for k in c["expected_fields"]:
            assert k in VALID_INPUT_FIELDS, f"{c['id']} bad expected field {k}"
        if c["expected_status"] == "ready":
            assert "gross_salary" in c["expected_fields"] and "age_category" in c["expected_fields"]
            assert not c["expected_clarifications"]
        elif c["expected_status"] in ("needs_clarification", "contradictory"):
            assert c["expected_clarifications"], f"{c['id']} should specify clarification topics"
        elif c["expected_status"] == "out_of_scope":
            assert "other income" in c["notes"].lower() or "scope" in c["notes"].lower() or "excluded" in c["notes"].lower()


def test_baseline_rule_config_official_values() -> None:
    assert CONFIG["financial_year"] == "FY2024-25"
    assert CONFIG["standard_deduction"]["old"] == 50000
    assert CONFIG["standard_deduction"]["new"] == 75000
    assert [(s["up_to"], s["rate"]) for s in CONFIG["new_slabs"]] == [
        (300000, "0"), (700000, "0.05"), (1000000, "0.10"), (1200000, "0.15"), (1500000, "0.20"), (None, "0.30")
    ]
    assert [(s["up_to"], s["rate"]) for s in CONFIG["old_slabs"]["below60"]] == [
        (250000, "0"), (500000, "0.05"), (1000000, "0.20"), (None, "0.30")
    ]
    assert CONFIG["rebate"]["old"]["income_limit"] == 500000
    assert CONFIG["rebate"]["old"]["max_rebate"] == 12500 and CONFIG["rebate"]["old"]["marginal_relief"] is False
    assert CONFIG["rebate"]["new"]["income_limit"] == 700000
    assert CONFIG["rebate"]["new"]["max_rebate"] == 25000 and CONFIG["rebate"]["new"]["marginal_relief"] is True
    assert CONFIG["deductions"]["80c_cap"] == 150000
    assert CONFIG["deductions"]["80ccd_1b_cap"] == 50000
    assert CONFIG["deductions"]["80d_parents_senior_cap"] == 50000
    assert CONFIG["deductions"]["80d_preventive_cap"] == 5000
    assert CONFIG["deductions"]["home_loan_interest_cap"] == 200000
    assert [b["rate"] for b in CONFIG["surcharge"]["old"]] == ["0.10", "0.15", "0.25", "0.37"]
    assert [b["rate"] for b in CONFIG["surcharge"]["new"]] == ["0.10", "0.15", "0.25"]
