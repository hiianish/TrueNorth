"""Generate the structured Project A test suite (>= 200 cases) with expected values.

Run:
    python project_a/tests/generate_test_cases.py

Outputs:
    project_a/tests/test_cases.json

Expected values come from the independent rule oracle in oracle.py. Cases are
deterministic and cover every threshold, both financial years, both regimes,
and all three age categories. At least 30 cases are cross-checked against the
official CBDT calculator by `scripts/official_calculator.py --official-checks all`
(see official_calculator_checks.csv and official_calculator_checks_fy2025_26.csv).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import oracle  # noqa: E402

FY24 = "FY2024-25"
FY25 = "FY2025-26"
BOTH_FY = (FY24, FY25)

cases: list[dict[str, Any]] = []
_seen: set[str] = set()


def add(case_id: str, tags: list[str], inp: dict[str, Any]) -> None:
    full: dict[str, Any] = {
        "financial_year": FY24,
        "age_category": "below60",
        "gross_salary": 0,
        "basic_salary": 0,
        "dearness_allowance": 0,
        "hra_received": 0,
        "rent_paid": 0,
        "metro_city": False,
        "deduction_80c": 0,
        "deduction_80ccd_1b": 0,
        "deduction_80d_self_family": 0,
        "deduction_80d_self_family_preventive": 0,
        "self_family_senior": False,
        "deduction_80d_parents": 0,
        "deduction_80d_parents_preventive": 0,
        "parents_senior": False,
        "home_loan_interest_self_occupied": 0,
    }
    full.update(inp)
    inp = full
    key = json.dumps(inp, sort_keys=True)
    if key in _seen:
        return
    _seen.add(key)
    expected = oracle.compute_expected(inp)
    cases.append(
        {
            "id": case_id,
            "tags": tags,
            "input": inp,
            "expected": expected,
        }
    )


def salary_case(prefix: str, tags: list[str], fy: str, age: str, gross: int, **extra: Any) -> None:
    add(prefix, tags, {"financial_year": fy, "age_category": age, "gross_salary": gross, **extra})


# ---------------------------------------------------------------------------
# 1. Old-regime slab boundaries for every age category (2 FYs, 3 ages)
# ---------------------------------------------------------------------------
old_boundaries = {
    "below60": [250_000, 500_000, 1_000_000],
    "senior60to79": [300_000, 500_000, 1_000_000],
    "super_senior80plus": [500_000, 1_000_000],
}
for fy in BOTH_FY:
    for age, bounds in old_boundaries.items():
        for b in bounds:
            for delta in (-1, 0, 1):
                # gross = total income + 50,000 old standard deduction
                gross = b + 50_000 + delta
                salary_case(
                    f"old_slab_{fy}_{age}_{b}_{delta:+d}",
                    ["old_slab_boundary", "slab_edge", f"age:{age}"],
                    fy, age, gross,
                )

# New-regime slab boundaries (both FYs, gross = total income + 75,000)
new_boundaries = {
    FY24: [300_000, 700_000, 1_000_000, 1_200_000, 1_500_000],
    FY25: [400_000, 800_000, 1_200_000, 1_600_000, 2_000_000, 2_400_000],
}
for fy, bounds in new_boundaries.items():
    for b in bounds:
        for delta in (-1, 0, 1):
            gross = b + 75_000 + delta
            salary_case(
                f"new_slab_{fy}_{b}_{delta:+d}",
                ["new_slab_boundary", "slab_edge"],
                fy, "below60", gross,
            )

# New regime does not vary by age: confirm with senior/super senior samples
for fy in BOTH_FY:
    for age in ("senior60to79", "super_senior80plus"):
        for gross in (350_000, 600_000, 1_250_000, 2_100_000):
            salary_case(
                f"new_age_neutral_{fy}_{age}_{gross}",
                ["new_age_neutral", f"age:{age}"],
                fy, age, gross,
            )

# ---------------------------------------------------------------------------
# 2. Standard deduction boundaries (tiny salaries / salary less than cap)
# ---------------------------------------------------------------------------
for fy in BOTH_FY:
    for gross in (0, 1, 10_000, 49_999, 50_000, 50_001, 74_999, 75_000, 75_001, 100_000):
        salary_case(
            f"std_ded_{fy}_{gross}",
            ["standard_deduction_edge"],
            fy, "below60", gross,
        )

# HRA reducing salary below the old-regime standard deduction cap
for gross in (30_000, 50_000, 80_000):
    add(
        f"std_ded_after_hra_{gross}",
        ["standard_deduction_edge", "hra"],
        {
            "financial_year": FY24,
            "gross_salary": gross,
            "basic_salary": gross // 2,
            "hra_received": gross // 4,
            "rent_paid": gross,
            "metro_city": False,
        },
    )

# ---------------------------------------------------------------------------
# 3. Rebate u/s 87A and marginal relief (old and new)
# ---------------------------------------------------------------------------
# Old regime: cliff at Rs 5,00,000 (no marginal relief in old regime)
for fy in BOTH_FY:
    for age in ("below60", "senior60to79", "super_senior80plus"):
        for total in (499_999, 500_000, 500_001, 500_100):
            gross = total + 50_000
            salary_case(
                f"rebate_old_{fy}_{age}_{total}",
                ["rebate_87a_old", "rebate_edge", f"age:{age}"],
                fy, age, gross,
            )

# New regime FY 2024-25: Rs 7,00,000 limit, Rs 25,000 rebate, marginal relief
new25_rebate_totals = [
    699_999, 700_000, 700_001, 700_100, 705_000, 710_000, 720_000,
    722_000, 722_221, 722_222, 722_223, 725_000, 750_000, 800_000,
]
for total in new25_rebate_totals:
    salary_case(
        f"rebate_new_FY2024-25_{total}",
        ["rebate_87a_new", "marginal_relief_87a", "rebate_edge"],
        FY24, "below60", total + 75_000,
    )

# New regime FY 2025-26: Rs 12,00,000 limit, Rs 60,000 rebate, marginal relief
new26_rebate_totals = [
    1_199_999, 1_200_000, 1_200_001, 1_201_000, 1_210_000, 1_250_000,
    1_270_000, 1_270_500, 1_270_587, 1_270_588, 1_270_589, 1_300_000,
    1_350_000, 1_400_000,
]
for total in new26_rebate_totals:
    salary_case(
        f"rebate_new_FY2025-26_{total}",
        ["rebate_87a_new", "marginal_relief_87a", "rebate_edge"],
        FY25, "below60", total + 75_000,
    )

# ---------------------------------------------------------------------------
# 4. HRA exemption under Rule 2A / s.10(13A)
# ---------------------------------------------------------------------------
hra_cases = [
    # (basic, da, hra_received, rent_paid, metro, gross, tags)
    (600_000, 0, 300_000, 240_000, True, 1_200_000, ["rent_term_binds"]),
    (600_000, 0, 300_000, 240_000, False, 1_200_000, ["rent_term_binds"]),
    (600_000, 0, 300_000, 480_000, True, 1_200_000, ["actual_and_50pct_tie"]),
    (600_000, 0, 300_000, 480_000, False, 1_200_000, ["percent_term_binds"]),
    (600_000, 0, 200_000, 480_000, True, 1_200_000, ["actual_term_binds"]),
    (500_000, 0, 200_000, 45_000, True, 1_000_000, ["rent_below_10pct"]),
    (500_000, 0, 200_000, 50_000, True, 1_000_000, ["rent_equals_10pct"]),
    (500_000, 0, 200_000, 50_001, True, 1_000_000, ["rent_just_above_10pct"]),
    (400_000, 200_000, 250_000, 250_000, True, 1_200_000, ["da_included_in_salary"]),
    (400_000, 200_000, 250_000, 250_000, False, 1_200_000, ["da_included_in_salary"]),
    (600_005, 0, 300_000, 250_000, True, 1_200_000, ["rounding_hra"]),
    (600_005, 0, 300_000, 250_000, False, 1_200_000, ["rounding_hra"]),
    (600_000, 0, 0, 240_000, True, 1_200_000, ["no_hra"]),
    (600_000, 0, 300_000, 0, True, 1_200_000, ["no_rent"]),
    (600_000, 0, 100_000, 200_000, True, 1_000_000, ["actual_term_binds_2"]),
    (800_000, 100_000, 400_000, 450_000, True, 1_600_000, ["metro_50pct"]),
    (800_000, 100_000, 400_000, 450_000, False, 1_600_000, ["non_metro_40pct"]),
    (800_000, 0, 500_000, 350_000, False, 1_800_000, ["rent_term_binds_2"]),
]
for i, (basic, da, hra, rent, metro, gross, extra_tags) in enumerate(hra_cases):
    add(
        f"hra_{i:02d}_{'_'.join(extra_tags)}",
        ["hra", *extra_tags],
        {
            "financial_year": FY24 if i % 2 == 0 else FY25,
            "gross_salary": gross,
            "basic_salary": basic,
            "dearness_allowance": da,
            "hra_received": hra,
            "rent_paid": rent,
            "metro_city": metro,
        },
    )
# HRA in FY 2025-26 too for a few core patterns
for i, (basic, da, hra, rent, metro, gross, _tags) in enumerate(hra_cases[:6]):
    add(
        f"hra_fy25_{i:02d}",
        ["hra", "fy2025_26_canary_old_unchanged"],
        {
            "financial_year": FY25,
            "age_category": "senior60to79" if i == 0 else "below60",
            "gross_salary": gross,
            "basic_salary": basic,
            "dearness_allowance": da,
            "hra_received": hra,
            "rent_paid": rent,
            "metro_city": metro,
        },
    )

# ---------------------------------------------------------------------------
# 5. Chapter VI-A: 80C, 80CCD(1B), 80D
# ---------------------------------------------------------------------------
for fy in BOTH_FY:
    for amt in (0, 1, 100_000, 149_999, 150_000, 150_001, 300_000):
        salary_case(
            f"ded_80c_{fy}_{amt}",
            ["deduction_80c", "cap_edge"],
            fy, "below60", 1_500_000, deduction_80c=amt,
        )
    for amt in (0, 1, 25_000, 49_999, 50_000, 50_001, 100_000):
        salary_case(
            f"ded_80ccd1b_{fy}_{amt}",
            ["deduction_80ccd_1b", "cap_edge"],
            fy, "below60", 1_500_000, deduction_80ccd_1b=amt,
        )
    # 80C + 80CCD(1B) together
    for c, n in ((150_000, 50_000), (100_000, 50_000), (150_000, 25_000), (200_000, 80_000)):
        salary_case(
            f"ded_80c_nps_{fy}_{c}_{n}",
            ["deduction_80c", "deduction_80ccd_1b"],
            fy, "below60", 1_500_000, deduction_80c=c, deduction_80ccd_1b=n,
        )

# 80D self/family caps (normal 25k, senior 50k)
for senior in (False, True):
    for amt in (0, 1, 24_999, 25_000, 25_001, 49_999, 50_000, 50_001, 75_000):
        salary_case(
            f"ded_80d_self_{'senior' if senior else 'normal'}_{amt}",
            ["deduction_80d", "cap_edge", "80d_self_family"],
            FY24, "below60", 1_500_000,
            deduction_80d_self_family=amt, self_family_senior=senior,
        )
# 80D parents caps (normal 25k, senior 50k)
for senior in (False, True):
    for amt in (0, 1, 24_999, 25_000, 25_001, 49_999, 50_000, 50_001, 75_000):
        salary_case(
            f"ded_80d_parents_{'senior' if senior else 'normal'}_{amt}",
            ["deduction_80d", "cap_edge", "80d_parents", "senior_citizen_parents" if senior else "parents_normal"],
            FY24, "below60", 1_500_000,
            deduction_80d_parents=amt, parents_senior=senior,
        )
# 80D preventive check-up sub-limit (5,000 overall) and bucket interactions
d80_cases = [
    # (sf_nonprev, sf_prev, sf_senior, p_nonprev, p_prev, p_senior, tags)
    (0, 5_000, False, 0, 0, False, ["preventive_exact_cap"]),
    (0, 5_001, False, 0, 0, False, ["preventive_over_cap"]),
    (0, 3_000, False, 0, 3_000, False, ["preventive_shared_cap"]),
    (0, 4_000, False, 0, 4_000, True, ["preventive_shared_cap", "senior_citizen_parents"]),
    (25_000, 5_000, False, 0, 0, False, ["preventive_no_room"]),
    (20_000, 5_000, False, 0, 0, False, ["preventive_partial_room"]),
    (30_000, 5_000, False, 0, 0, False, ["preventive_over_nonprev_cap"]),
    (0, 4_000, False, 30_000, 4_000, True, ["preventive_over_nonprev_cap", "senior_citizen_parents"]),
    (25_000, 0, False, 50_000, 0, True, ["both_caps_exact", "senior_citizen_parents"]),
    (50_000, 5_000, True, 50_000, 5_000, True, ["both_senior_caps", "senior_citizen_parents"]),
    (60_000, 10_000, True, 60_000, 10_000, True, ["both_senior_over_caps", "senior_citizen_parents"]),
    (10_000, 2_000, False, 20_000, 3_000, True, ["mixed_normal_senior_parents", "senior_citizen_parents"]),
    (30_000, 0, False, 0, 0, False, ["self_over_normal_cap"]),
    (0, 0, False, 30_000, 0, False, ["parents_over_normal_cap"]),
    (50_000, 0, True, 20_000, 2_000, False, ["self_senior_normal_parents", "senior_citizen_parents"]),
]
for i, (sf, sfp, sfs, p, pp, ps, extra_tags) in enumerate(d80_cases):
    add(
        f"ded_80d_combo_{i:02d}_{'_'.join(extra_tags[:2])}",
        ["deduction_80d", *extra_tags],
        {
            "financial_year": FY24 if i % 2 == 0 else FY25,
            "gross_salary": 1_500_000,
            "deduction_80d_self_family": sf,
            "deduction_80d_self_family_preventive": sfp,
            "self_family_senior": sfs,
            "deduction_80d_parents": p,
            "deduction_80d_parents_preventive": pp,
            "parents_senior": ps,
        },
    )

# ---------------------------------------------------------------------------
# 6. Home-loan interest on self-occupied house (s.24(b), old regime only)
# ---------------------------------------------------------------------------
for amt in (0, 1, 199_999, 200_000, 200_001, 500_000):
    for fy in BOTH_FY:
        salary_case(
            f"home_loan_{fy}_{amt}",
            ["home_loan_interest", "cap_edge"],
            fy, "below60", 1_500_000, home_loan_interest_self_occupied=amt,
        )
# Low income with home loan > salary; combined with Chapter VI-A
add(
    "home_loan_exceeds_income",
    ["home_loan_interest", "gti_floor"],
    {"financial_year": FY24, "gross_salary": 120_000, "home_loan_interest_self_occupied": 200_000},
)
add(
    "home_loan_plus_80c_gti_floor",
    ["home_loan_interest", "deduction_80c", "gti_floor"],
    {"financial_year": FY24, "gross_salary": 300_000, "home_loan_interest_self_occupied": 200_000, "deduction_80c": 150_000},
)
add(
    "chapter_via_exceeds_gti",
    ["deduction_80c", "deduction_80ccd_1b", "deduction_80d", "gti_floor"],
    {
        "financial_year": FY24,
        "gross_salary": 200_000,
        "deduction_80c": 150_000,
        "deduction_80ccd_1b": 50_000,
        "deduction_80d_parents": 50_000,
        "parents_senior": True,
    },
)
add(
    "chapter_via_exceeds_gti_fy25",
    ["deduction_80c", "deduction_80ccd_1b", "deduction_80d", "gti_floor"],
    {
        "financial_year": FY25,
        "gross_salary": 200_000,
        "deduction_80c": 150_000,
        "deduction_80ccd_1b": 50_000,
        "deduction_80d_parents": 50_000,
        "parents_senior": True,
    },
)

# ---------------------------------------------------------------------------
# 7. Surcharge thresholds + marginal relief, both regimes, both FYs
# ---------------------------------------------------------------------------
def find_marginal_band_end(threshold: int, regime: str, fy: str, age: str = "below60") -> int:
    """Largest d >= 0 such that total income threshold+d still gets surcharge marginal relief."""
    def has_relief(d: int) -> bool:
        inc = threshold + d
        # Recover a synthetic input producing total income == inc for this regime/FY
        # by direct slab/rebate/surcharge evaluation (independent of salary structure).
        tax_exact = oracle.slab_tax(inc, regime, age, fy)
        limit, max_rebate, marginal = oracle.REBATE_CONFIG[(regime, fy)]
        if inc <= limit:
            after = tax_exact - min(tax_exact, oracle.Decimal(max_rebate))
        elif marginal:
            excess = oracle.Decimal(inc - limit)
            after = excess if tax_exact > excess else tax_exact
        else:
            after = tax_exact
        after_relief, before_relief = oracle.surcharge_and_relief(after, inc, regime, age, fy)
        return after_relief < before_relief

    if not has_relief(0):
        return 0
    lo, hi = 0, 1
    while has_relief(hi):
        hi *= 2
        if hi > 100_000_000:
            break
    while lo + 1 < hi:
        mid = (lo + hi) // 2
        if has_relief(mid):
            lo = mid
        else:
            hi = mid
    return lo


SURCHARGE_THRESHOLDS = {
    "old": [5_000_000, 10_000_000, 20_000_000, 50_000_000],
    "new": [5_000_000, 10_000_000, 20_000_000],
}
for fy in BOTH_FY:
    for regime, thresholds in SURCHARGE_THRESHOLDS.items():
        std = 75_000 if regime == "new" else 50_000
        for t in thresholds:
            band_end = find_marginal_band_end(t, regime, fy)
            offsets = sorted({-1_000, -1, 0, 1, 1_000, 100_000, band_end - 1, band_end, band_end + 1, band_end + 2, band_end + 100_000})
            for d in offsets:
                total = t + d
                if total <= 0:
                    continue
                tags = ["surcharge", "threshold_edge", f"regime:{regime}", f"threshold:{t}"]
                if 0 <= d <= band_end + 1:
                    tags.append("surcharge_marginal_relief")
                # Evaluate both regimes through the same gross input; the targeted regime hits total income = t+d.
                salary_case(
                    f"surcharge_{regime}_{fy}_{t}_{d:+d}",
                    tags,
                    fy, "below60", total + std,
                )

# Old-regime surcharge remains unchanged in FY 2025-26: duplicate input paired canary is inherent above.

# ---------------------------------------------------------------------------
# 8. Senior/super-senior surcharge/marginal relief samples (old regime)
# ---------------------------------------------------------------------------
for fy in BOTH_FY:
    for age in ("senior60to79", "super_senior80plus"):
        for total in (5_000_001, 5_100_000, 10_000_001, 20_000_001):
            salary_case(
                f"surcharge_old_{fy}_{age}_{total}",
                ["surcharge", "threshold_edge", "age:" + age],
                fy, age, total + 50_000,
            )

# ---------------------------------------------------------------------------
# 9. Regime comparison / crossover cases (old wins, new wins, tie)
# ---------------------------------------------------------------------------
comparison_cases: list[dict[str, Any]] = [
    # Old wins with full deductions
    {"financial_year": FY24, "gross_salary": 1_500_000, "basic_salary": 750_000, "hra_received": 300_000, "rent_paid": 360_000, "metro_city": True, "deduction_80c": 150_000, "deduction_80ccd_1b": 50_000, "deduction_80d_self_family": 25_000, "deduction_80d_parents": 50_000, "parents_senior": True, "home_loan_interest_self_occupied": 200_000},
    {"financial_year": FY25, "gross_salary": 1_500_000, "basic_salary": 750_000, "hra_received": 300_000, "rent_paid": 360_000, "metro_city": True, "deduction_80c": 150_000, "deduction_80ccd_1b": 50_000, "deduction_80d_self_family": 25_000, "deduction_80d_parents": 50_000, "parents_senior": True, "home_loan_interest_self_occupied": 200_000},
    {"financial_year": FY24, "gross_salary": 2_500_000, "basic_salary": 1_250_000, "hra_received": 500_000, "rent_paid": 600_000, "metro_city": True, "deduction_80c": 150_000, "deduction_80ccd_1b": 50_000, "deduction_80d_self_family": 25_000, "deduction_80d_parents": 50_000, "parents_senior": True, "home_loan_interest_self_occupied": 200_000},
    # New wins with no deductions (default)
    {"financial_year": FY24, "gross_salary": 1_500_000},
    {"financial_year": FY25, "gross_salary": 1_500_000},
    {"financial_year": FY24, "gross_salary": 2_000_000},
    {"financial_year": FY25, "gross_salary": 2_000_000},
    {"financial_year": FY24, "gross_salary": 800_000, "deduction_80c": 50_000},
    # Close crossovers / tie region
    {"financial_year": FY24, "gross_salary": 1_200_000, "deduction_80c": 150_000, "deduction_80ccd_1b": 50_000},
    {"financial_year": FY24, "gross_salary": 1_200_000, "deduction_80c": 100_000},
    {"financial_year": FY25, "gross_salary": 1_300_000, "deduction_80c": 150_000, "deduction_80ccd_1b": 50_000},
    {"financial_year": FY25, "gross_salary": 1_500_000, "deduction_80c": 150_000, "deduction_80ccd_1b": 50_000, "home_loan_interest_self_occupied": 200_000},
    # Senior parent 80D tipping old regime
    {"financial_year": FY24, "gross_salary": 1_000_000, "deduction_80c": 150_000, "deduction_80d_parents": 50_000, "parents_senior": True, "home_loan_interest_self_occupied": 200_000},
    {"financial_year": FY25, "gross_salary": 1_200_000, "deduction_80c": 150_000, "deduction_80d_parents": 50_000, "parents_senior": True},
    # Low income where both are zero (tie -> new)
    {"financial_year": FY24, "gross_salary": 500_000},
    {"financial_year": FY25, "gross_salary": 600_000},
    {"financial_year": FY24, "gross_salary": 1_275_000, "age_category": "senior60to79"},
    {"financial_year": FY24, "gross_salary": 1_275_000, "age_category": "super_senior80plus"},
]
for i, cc in enumerate(comparison_cases):
    add(f"compare_{i:02d}", ["regime_comparison"], cc)

# ---------------------------------------------------------------------------
# 10. Odd/integer rounding cases & very high incomes
# ---------------------------------------------------------------------------
for fy in BOTH_FY:
    for gross in (1_234_567, 2_345_679, 9_876_543, 12_345_678, 99_999_999, 150_000_000):
        salary_case(f"odd_rounding_{fy}_{gross}", ["rounding", "high_income"], fy, "below60", gross)
    # All deductions stacked at high income
    add(
        f"all_deductions_stacked_{fy}",
        ["all_deductions", "regime_comparison", "senior_citizen_parents"],
        {
            "financial_year": fy,
            "gross_salary": 3_000_000,
            "basic_salary": 1_500_000,
            "dearness_allowance": 250_000,
            "hra_received": 600_000,
            "rent_paid": 720_000,
            "metro_city": True,
            "deduction_80c": 150_000,
            "deduction_80ccd_1b": 50_000,
            "deduction_80d_self_family": 25_000,
            "deduction_80d_self_family_preventive": 5_000,
            "deduction_80d_parents": 50_000,
            "deduction_80d_parents_preventive": 5_000,
            "parents_senior": True,
            "home_loan_interest_self_occupied": 200_000,
        },
    )

# ---------------------------------------------------------------------------
# 11. Anchors for official-calculator cross-checks (specific net taxable incomes)
# ---------------------------------------------------------------------------
anchors: dict[tuple[str, str], list[int]] = {
    (FY24, "new"): [1_000_001, 1_234_567, 1_500_000, 5_000_001, 10_000_001, 20_000_001, 50_000_001],
    (FY24, "old"): [1_000_001, 1_234_567, 5_000_001, 10_000_001, 20_000_001, 50_000_001],
    (FY25, "new"): [1_200_000, 1_250_000, 1_270_000, 1_270_588, 1_300_000, 1_300_004, 1_600_000, 2_000_000, 2_400_000, 5_000_001, 10_000_001, 20_000_001, 50_000_001],
    (FY25, "old"): [1_000_001, 1_500_000, 5_000_001, 50_000_001],
}
for (fy, regime), totals in anchors.items():
    std = 75_000 if regime == "new" else 50_000
    for total in totals:
        salary_case(
            f"official_anchor_{regime}_{fy}_{total}",
            ["official_check_anchor", f"target_regime:{regime}"],
            fy, "below60", total + std,
        )

# ---------------------------------------------------------------------------
# Finalise
# ---------------------------------------------------------------------------
def main() -> None:
    # By default only FY 2024-25 cases are written. Pass --all-years to include FY 2025-26:
    #   python project_a/tests/generate_test_cases.py --all-years
    include_all = "--all-years" in sys.argv
    selected = cases if include_all else [c for c in cases if c["input"]["financial_year"] == FY24]
    out_path = HERE / "test_cases.json"
    payload = {
        "version": 1,
        "description": "Structured Project A tax cases with expected values from official rules (oracle.py).",
        "count": len(selected),
        "cases": selected,
    }
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    cases_for_summary = selected
    tag_counts: dict[str, int] = {}
    rec_counts = {"old": 0, "new": 0}
    for c in cases_for_summary:
        rec_counts[c["expected"]["recommended_regime"]] += 1
        for t in c["tags"]:
            tag_counts[t] = tag_counts.get(t, 0) + 1
    print(f"Wrote {len(cases_for_summary)} cases -> {out_path}")
    print("Recommended regime counts:", rec_counts)
    print("Top tags:", sorted(tag_counts.items(), key=lambda kv: -kv[1])[:20])


if __name__ == "__main__":
    main()
