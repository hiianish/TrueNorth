"""Independent expected-value oracle for Project A test generation.

This module encodes the official rules directly and is used ONLY to generate the
expected values stored in tests/test_cases.json.  It is intentionally separate from
the production engine in project_a/engine/ so a bug in the engine cannot silently
define its own expected answer.

Official sources are listed in project_a/rules/. Key provisions:
  - Old regime slabs / age basic exemptions: First Schedule Part I Paragraph A,
    Finance Act 2025 / Finance (No. 2) Act 2024 (unchanged for these years).
  - New regime slabs FY 2024-25 (AY 2025-26): s.115BAC(1A)(ii) inserted by Finance
    (No. 2) Act 2024 s.37, w.e.f. 1 Apr 2025.
  - New regime slabs FY 2025-26 (AY 2026-27): s.115BAC(1A)(iii) inserted by Finance
    Act 2025 s.25, w.e.f. 1 Apr 2026.
  - Standard deduction: s.16(ia) Rs 50,000; proviso (Finance (No. 2) Act 2024 s.10)
    Rs 75,000 where tax computed under s.115BAC(1A).
  - HRA: s.10(13A) read with Rule 2A.
  - s.80C Rs 1,50,000; s.80CCD(1B) Rs 50,000; s.80D caps Rs 25,000 / Rs 50,000
    (senior) for self/family and parents, preventive check-up Rs 5,000 overall.
  - s.24(b) self-occupied interest Rs 2,00,000 (old regime only).
  - s.87A old: Rs 12,500 rebate if total income <= Rs 5,00,000. New regime:
    Finance Act 2023 s.44 (7L / 25k) for FY 2024-25; Finance Act 2025 s.20
    (12L / 60k) for FY 2025-26, both with marginal relief.
  - Surcharge + marginal relief: Finance Act Part I First Schedule paragraphs;
    new regime capped at 25% (no 37%).
  - Health and education cess: 4% of income-tax plus surcharge.
  - Display rounding: official CBDT calculator rounds each line to the nearest rupee
    (half-up). Verified against official calculator probes; see official_calculator_checks.csv.
"""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from typing import Any

FY_2024_25 = "FY2024-25"
FY_2025_26 = "FY2025-26"
AGE_CATEGORIES = ("below60", "senior60to79", "super_senior80plus")
REGIMES = ("old", "new")

# Slab tables: list of (upper_bound_inclusive or None, marginal_rate)
OLD_SLABS: dict[str, list[tuple[int | None, Decimal]]] = {
    "below60": [(250_000, Decimal("0")), (500_000, Decimal("0.05")), (1_000_000, Decimal("0.20")), (None, Decimal("0.30"))],
    "senior60to79": [(300_000, Decimal("0")), (500_000, Decimal("0.05")), (1_000_000, Decimal("0.20")), (None, Decimal("0.30"))],
    "super_senior80plus": [(500_000, Decimal("0")), (1_000_000, Decimal("0.20")), (None, Decimal("0.30"))],
}

NEW_SLABS: dict[str, list[tuple[int | None, Decimal]]] = {
    FY_2024_25: [
        (300_000, Decimal("0")), (700_000, Decimal("0.05")), (1_000_000, Decimal("0.10")),
        (1_200_000, Decimal("0.15")), (1_500_000, Decimal("0.20")), (None, Decimal("0.30")),
    ],
    FY_2025_26: [
        (400_000, Decimal("0")), (800_000, Decimal("0.05")), (1_200_000, Decimal("0.10")),
        (1_600_000, Decimal("0.15")), (2_000_000, Decimal("0.20")), (2_400_000, Decimal("0.25")),
        (None, Decimal("0.30")),
    ],
}

REBATE_CONFIG = {
    # (regime, fy): (income_limit_for_full_rebate_section, max_rebate, marginal_relief_available)
    ("old", FY_2024_25): (500_000, 12_500, False),
    ("old", FY_2025_26): (500_000, 12_500, False),
    ("new", FY_2024_25): (700_000, 25_000, True),
    ("new", FY_2025_26): (1_200_000, 60_000, True),
}

# (threshold, rate); rate applies when total income EXCEEDS threshold.
SURCHARGE_BANDS = {
    "old": [(5_000_000, Decimal("0.10")), (10_000_000, Decimal("0.15")), (20_000_000, Decimal("0.25")), (50_000_000, Decimal("0.37"))],
    "new": [(5_000_000, Decimal("0.10")), (10_000_000, Decimal("0.15")), (20_000_000, Decimal("0.25"))],
}

STD_DEDUCTION_OLD = 50_000
STD_DEDUCTION_NEW = 75_000
CAP_80C = 150_000
CAP_80CCD_1B = 50_000
CAP_80D_NORMAL = 25_000
CAP_80D_SENIOR = 50_000
CAP_80D_PREVENTIVE = 5_000
CAP_HOME_LOAN_SELF_OCCUPIED = 200_000
CESS_RATE = Decimal("0.04")


def round_rupee(x: Decimal) -> int:
    """Round a Decimal to the nearest rupee, half-up (matches official calculator)."""
    return int(x.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def slab_tax(total_income: int, regime: str, age_category: str, fy: str) -> Decimal:
    if total_income <= 0:
        return Decimal("0")
    slabs = OLD_SLABS[age_category] if regime == "old" else NEW_SLABS[fy]
    tax = Decimal("0")
    lower = 0
    for upper, rate in slabs:
        if upper is None:
            taxable_in_band = max(0, total_income - lower)
        else:
            taxable_in_band = max(0, min(total_income, upper) - lower)
        tax += Decimal(taxable_in_band) * rate
        if upper is None or total_income <= upper:
            break
        lower = upper
    return tax


def hra_exemption(inp: dict[str, Any]) -> int:
    """Old-regime HRA exemption under s.10(13A) / Rule 2A.

    Salary for HRA = basic salary + dearness allowance (assumed to form part of
    retirement benefits / terms of employment).  Metro = Delhi, Mumbai, Kolkata, Chennai (50%);
    other places 40%.  Rounded to the nearest rupee.
    """
    hra = int(inp.get("hra_received", 0))
    rent = int(inp.get("rent_paid", 0))
    salary = int(inp.get("basic_salary", 0)) + int(inp.get("dearness_allowance", 0))
    if hra <= 0 or rent <= 0 or salary <= 0:
        return 0
    percent = Decimal("0.50") if inp.get("metro_city", False) else Decimal("0.40")
    term_actual = Decimal(hra)
    term_rent = Decimal(rent) - Decimal("0.10") * Decimal(salary)
    term_percent = percent * Decimal(salary)
    exempt = min(term_actual, term_rent, term_percent)
    if exempt <= 0:
        return 0
    return round_rupee(exempt)


def deduction_80d(inp: dict[str, Any]) -> dict[str, int]:
    """Compute s.80D deduction for self/family and parents.

    Each bucket has a cap of Rs 25,000 (Rs 50,000 if senior citizen).  Preventive
    health check-up is capped at Rs 5,000 in aggregate across all buckets and is
    also constrained by each bucket's remaining room under its own cap.
    """
    sf_nonprev = max(0, int(inp.get("deduction_80d_self_family", 0)))
    sf_prev = max(0, int(inp.get("deduction_80d_self_family_preventive", 0)))
    p_nonprev = max(0, int(inp.get("deduction_80d_parents", 0)))
    p_prev = max(0, int(inp.get("deduction_80d_parents_preventive", 0)))
    cap_sf = CAP_80D_SENIOR if inp.get("self_family_senior", False) else CAP_80D_NORMAL
    cap_p = CAP_80D_SENIOR if inp.get("parents_senior", False) else CAP_80D_NORMAL
    sf_nonprev_allowed = min(sf_nonprev, cap_sf)
    p_nonprev_allowed = min(p_nonprev, cap_p)
    room_sf = max(0, cap_sf - sf_nonprev_allowed)
    room_p = max(0, cap_p - p_nonprev_allowed)
    usable_sf_prev = min(sf_prev, room_sf)
    usable_p_prev = min(p_prev, room_p)
    preventive_allowed = min(CAP_80D_PREVENTIVE, usable_sf_prev + usable_p_prev)
    # Deterministic allocation for trace: fill self/family first, then parents.
    prev_sf_allowed = min(usable_sf_prev, preventive_allowed)
    prev_p_allowed = min(usable_p_prev, preventive_allowed - prev_sf_allowed)
    sf_allowed = sf_nonprev_allowed + prev_sf_allowed
    p_allowed = p_nonprev_allowed + prev_p_allowed
    return {
        "self_family": sf_allowed,
        "parents": p_allowed,
        "total": sf_allowed + p_allowed,
        "preventive_allowed": preventive_allowed,
    }


def surcharge_and_relief(after_rebate_exact: Decimal, total_income: int, regime: str, age_category: str, fy: str) -> tuple[Decimal, Decimal]:
    """Return (surcharge_after_marginal_relief_exact, surcharge_before_relief_exact)."""
    bands = SURCHARGE_BANDS[regime]
    rate = Decimal("0")
    threshold = None
    for t, r in bands:
        if total_income > t:
            rate = r
            threshold = t
        else:
            break
    if rate == 0 or after_rebate_exact <= 0:
        return Decimal("0"), Decimal("0")
    surcharge_before_relief = after_rebate_exact * rate
    surcharge_exact = surcharge_before_relief
    assert threshold is not None
    # Tax (before surcharge) computed by the same regime/slabs at the threshold.
    tax_at_threshold = slab_tax(threshold, regime, age_category, fy)
    # Surcharge rate applicable AT the threshold (not exceeding it).
    rate_at_threshold = Decimal("0")
    for t, r in bands:
        if threshold > t:
            rate_at_threshold = r
    base_total = tax_at_threshold + tax_at_threshold * rate_at_threshold
    allowed_total = base_total + Decimal(total_income - threshold)
    max_surcharge = max(Decimal("0"), allowed_total - after_rebate_exact)
    if surcharge_exact > max_surcharge:
        surcharge_exact = max_surcharge
    return surcharge_exact, surcharge_before_relief


def compute_regime(inp: dict[str, Any], regime: str) -> dict[str, Any]:
    fy = inp["financial_year"]
    age = inp.get("age_category", "below60")
    gross = int(inp.get("gross_salary", 0))

    if regime == "old":
        hra_ex = hra_exemption(inp)
        std_cap = min(STD_DEDUCTION_OLD, max(0, gross - hra_ex))
        std_ded = std_cap
        after_std = max(0, gross - hra_ex - std_ded)
        home_loan_ded = min(CAP_HOME_LOAN_SELF_OCCUPIED, max(0, int(inp.get("home_loan_interest_self_occupied", 0))), after_std)
        gti = max(0, after_std - home_loan_ded)
        d80c = min(CAP_80C, max(0, int(inp.get("deduction_80c", 0))))
        d80ccd = min(CAP_80CCD_1B, max(0, int(inp.get("deduction_80ccd_1b", 0))))
        d80d = deduction_80d(inp)
        v80d = d80d["total"]
        # Aggregate Chapter VI-A deduction cannot exceed GTI. Deterministic order 80C -> 80CCD(1B) -> 80D.
        used = 0
        c80c = min(d80c, gti - used); used += c80c
        c80ccd = min(d80ccd, gti - used); used += c80ccd
        c80d = min(v80d, gti - used); used += c80d
        v80d_self = min(d80d["self_family"], c80d)
        v80d_parents = c80d - v80d_self
        chapter_via = used
        total_income = max(0, gti - chapter_via)
    else:
        hra_ex = 0
        std_ded = min(STD_DEDUCTION_NEW, gross)
        after_std = max(0, gross - std_ded)
        home_loan_ded = 0
        gti = after_std
        c80c = 0
        c80ccd = 0
        c80d = 0
        v80d_self = 0
        v80d_parents = 0
        chapter_via = 0
        total_income = gti

    tax_exact = slab_tax(total_income, regime, age, fy)
    limit, max_rebate, marginal_available = REBATE_CONFIG[(regime, fy)]
    if total_income <= limit:
        rebate_exact = min(tax_exact, Decimal(max_rebate))
        after_rebate_exact = tax_exact - rebate_exact
    elif marginal_available:
        excess = Decimal(total_income - limit)
        if tax_exact > excess:
            after_rebate_exact = excess
            rebate_exact = tax_exact - after_rebate_exact
        else:
            rebate_exact = Decimal("0")
            after_rebate_exact = tax_exact
    else:
        rebate_exact = Decimal("0")
        after_rebate_exact = tax_exact

    surcharge_after_exact, _ = surcharge_and_relief(after_rebate_exact, total_income, regime, age, fy)
    income_tax_before_rebate = round_rupee(tax_exact)
    rebate_87a = round_rupee(rebate_exact)
    income_tax_after_rebate = round_rupee(after_rebate_exact)
    surcharge = round_rupee(surcharge_after_exact)
    cess = round_rupee(CESS_RATE * Decimal(income_tax_after_rebate + surcharge))
    total_tax = income_tax_after_rebate + surcharge + cess

    return {
        "hra_exemption": hra_ex,
        "standard_deduction": std_ded,
        "salary_after_exemptions": after_std,
        "home_loan_interest_deduction": home_loan_ded,
        "gross_total_income": gti,
        "deduction_80c": c80c,
        "deduction_80ccd_1b": c80ccd,
        "deduction_80d": c80d,
        "deduction_80d_self_family": v80d_self,
        "deduction_80d_parents": v80d_parents,
        "chapter_via_total": chapter_via,
        "total_income": total_income,
        "income_tax_before_rebate": income_tax_before_rebate,
        "rebate_87a": rebate_87a,
        "income_tax_after_rebate": income_tax_after_rebate,
        "surcharge": surcharge,
        "cess": cess,
        "total_tax_liability": total_tax,
    }


EXPECTED_FIELDS = [
    "hra_exemption",
    "standard_deduction",
    "salary_after_exemptions",
    "home_loan_interest_deduction",
    "gross_total_income",
    "deduction_80c",
    "deduction_80ccd_1b",
    "deduction_80d",
    "deduction_80d_self_family",
    "deduction_80d_parents",
    "chapter_via_total",
    "total_income",
    "income_tax_before_rebate",
    "rebate_87a",
    "income_tax_after_rebate",
    "surcharge",
    "cess",
    "total_tax_liability",
]


def compute_expected(inp: dict[str, Any]) -> dict[str, Any]:
    old = compute_regime(inp, "old")
    new = compute_regime(inp, "new")
    if old["total_tax_liability"] < new["total_tax_liability"]:
        recommended = "old"
        savings = new["total_tax_liability"] - old["total_tax_liability"]
    else:
        recommended = "new"
        savings = old["total_tax_liability"] - new["total_tax_liability"]
    return {
        "old": {k: old[k] for k in EXPECTED_FIELDS},
        "new": {k: new[k] for k in EXPECTED_FIELDS},
        "recommended_regime": recommended,
        "savings": savings,
    }
