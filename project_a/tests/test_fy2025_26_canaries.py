"""Stage 3 / Task 5 tests: FY 2025-26 law changes + silent-failure canaries.

Canary categories:
  - new-regime slabs, rebate and marginal relief changed
  - old regime + surcharge/deductions/standard deduction MUST stay identical across years
  - simulated partial-update mutants must be caught (no silent acceptance)
"""

from __future__ import annotations

import copy
import json
import shutil
from pathlib import Path

import pytest

from project_a.engine.compiled_runtime import CompiledRulesEngine
from project_a.engine.hand_coded import HandCodedEngine
from project_a.tests.oracle import EXPECTED_FIELDS

ROOT = Path(__file__).resolve().parents[2]
CASES = json.loads((ROOT / "project_a/tests/test_cases.json").read_text(encoding="utf-8"))["cases"]
FY24_CASES = [c for c in CASES if c["input"]["financial_year"] == "FY2024-25"]
FY25_CASES = [c for c in CASES if c["input"]["financial_year"] == "FY2025-26"]
HAND = HandCodedEngine()
COMPILED = CompiledRulesEngine()


def _numeric_match(result, expected: dict) -> bool:
    return (
        all(getattr(result.old_regime, f) == expected["old"][f] for f in EXPECTED_FIELDS)
        and all(getattr(result.new_regime, f) == expected["new"][f] for f in EXPECTED_FIELDS)
        and result.recommended_regime == expected["recommended_regime"]
        and result.savings == expected["savings"]
    )


def test_fy25_suite_size_and_slab_config() -> None:
    assert len(FY25_CASES) >= 150
    assert len(FY24_CASES) >= 200
    cfg25 = HAND.config_for("FY2025-26")
    assert [(s["up_to"], s["rate"]) for s in cfg25["new_slabs"]] == [
        (400000, "0"), (800000, "0.05"), (1200000, "0.10"), (1600000, "0.15"),
        (2000000, "0.20"), (2400000, "0.25"), (None, "0.30"),
    ]
    assert cfg25["rebate"]["new"]["income_limit"] == 1200000
    assert cfg25["rebate"]["new"]["max_rebate"] == 60000
    assert cfg25["rebate"]["new"]["marginal_relief"] is True


def test_fy25_new_regime_rebate_zero_tax_up_to_12L() -> None:
    for total in (400_000, 800_000, 1_000_000, 1_200_000):
        r = HAND.calculate({"financial_year": "FY2025-26", "gross_salary": total + 75_000})
        assert r.new_regime.total_tax_liability == 0, total
        assert r.new_regime.total_income == total
    # Just above the threshold: marginal relief caps tax at excess income
    r1 = HAND.calculate({"financial_year": "FY2025-26", "gross_salary": 1_200_001 + 75_000})
    assert r1.new_regime.total_tax_liability == 1
    # +50,000 excess: 50,000 tax + 4% cess = 52,000
    r50 = HAND.calculate({"financial_year": "FY2025-26", "gross_salary": 1_250_000 + 75_000})
    assert r50.new_regime.total_tax_liability == 52_000
    # Beyond the marginal-relief band: around 12,70,589 the normal slab tax applies
    r_end = HAND.calculate({"financial_year": "FY2025-26", "gross_salary": 1_270_589 + 75_000})
    assert r_end.new_regime.total_tax_liability > 70_589  # normal tax 70,588.35 + 4% cess
    # All FY 2025-26 expected cases with total income <= 12L have zero new-regime tax
    for case in FY25_CASES:
        if case["expected"]["new"]["total_income"] <= 1_200_000:
            assert case["expected"]["new"]["total_tax_liability"] == 0, case["id"]


def test_old_regime_unchanged_across_years_for_all_baseline_inputs() -> None:
    for case in FY24_CASES:
        inp25 = copy.deepcopy(case["input"])
        inp25["financial_year"] = "FY2025-26"
        for engine in (HAND, COMPILED):
            r25 = engine.calculate(inp25)
            r24 = engine.calculate(case["input"])
            assert r25.old_regime.model_dump(exclude={"trace"}) == r24.old_regime.model_dump(exclude={"trace"}), case["id"]
    # Configuration values for the old regime are identical (clause IDs may cite the latest Act).
    c24 = HAND.config_for("FY2024-25")
    c25 = HAND.config_for("FY2025-26")
    assert c24["old_slabs"] == c25["old_slabs"]
    assert c24["rebate"]["old"] == c25["rebate"]["old"]
    assert c24["surcharge"]["old"] == c25["surcharge"]["old"]
    assert c24["deductions"] == c25["deductions"]
    assert c24["hra"] == c25["hra"]
    assert c24["standard_deduction"] == c25["standard_deduction"]
    assert c24["cess"]["rate"] == c25["cess"]["rate"] == "0.04"


def test_new_regime_actually_changes_for_fy25() -> None:
    changed = 0
    for case in FY24_CASES:
        # compare the same gross input across years under new regime
        inp25 = copy.deepcopy(case["input"])
        inp25["financial_year"] = "FY2025-26"
        t24 = HAND.calculate(case["input"]).new_regime.total_tax_liability
        t25 = HAND.calculate(inp25).new_regime.total_tax_liability
        if t24 != t25:
            changed += 1
    assert changed > 100  # the reform should change most baseline inputs


def test_partial_update_mutants_are_caught_by_canaries(tmp_path: Path) -> None:
    """Simulate buggy FY 2025-26 updates; canary comparison must detect every mutant."""
    config_src = ROOT / "project_a/engine/config"
    base25 = json.loads((config_src / "fy2025_26_hand_written_rules.json").read_text(encoding="utf-8"))
    base24 = json.loads((config_src / "fy2024_25_hand_written_rules.json").read_text(encoding="utf-8"))

    mutants: dict[str, dict] = {}
    # M1: new FY25 slabs but old (7L / 25k) rebate
    m1 = copy.deepcopy(base25)
    m1["rebate"]["new"]["income_limit"] = 700000
    m1["rebate"]["new"]["max_rebate"] = 25000
    mutants["M1_new_slabs_old_rebate"] = m1
    # M2: new rebate but old FY24-25 slabs
    m2 = copy.deepcopy(base25)
    m2["new_slabs"] = copy.deepcopy(base24["new_slabs"])
    mutants["M2_new_rebate_old_slabs"] = m2
    # M3: old regime accidentally changed (break old slab boundary)
    m3 = copy.deepcopy(base25)
    m3["old_slabs"]["below60"][1]["up_to"] = 550000
    mutants["M3_old_regime_accidentally_changed"] = m3

    mutants_caught = 0
    for name, mutant in mutants.items():
        d = tmp_path / name
        d.mkdir()
        (d / "fy2024_25_hand_written_rules.json").write_text(json.dumps(base24), encoding="utf-8")
        (d / "fy2025_26_hand_written_rules.json").write_text(json.dumps(mutant), encoding="utf-8")
        eng = HandCodedEngine(config_dir=d)
        mismatches = [c["id"] for c in FY25_CASES if not _numeric_match(eng.calculate(c["input"]), c["expected"])]
        assert mismatches, f"mutant {name} was not caught by FY25 canaries!"
        mutants_caught += 1
    assert mutants_caught == 3
    log = {
        "mutants_tested": 3,
        "mutants_caught": mutants_caught,
        "mutant_names": list(mutants),
        "canary_cases_per_mutant": len(FY25_CASES),
        "note": "Each mutant silently returns wrong numbers at runtime (no exception); the canary comparison catches it.",
    }
    (ROOT / "project_a/results/task5_silent_failure_canaries.json").write_text(json.dumps(log, indent=2), encoding="utf-8")
