"""Cross-check baseline test cases against the official CBDT Income Tax Calculator.

Selects FY 2024-25 (AY 2025-26) test cases spanning both regimes, all age categories,
slab edges, 87A rebate/marginal relief, surcharge/marginal relief and rounding anchors,
then opens the official calculator once and records the results.

Run (opens one Chromium window):
    python project_a/tests/check_official_cases.py
Outputs:
    project_a/tests/official_calculator_checks.csv
    project_a/tests/official_calculator_checks.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

try:  # Windows consoles may default to cp1252; notes contain the rupee sign.
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "project_a" / "scripts"))

from official_calculator import check_cases  # noqa: E402

# (regime, age_category, expected total income, purpose)
TARGETS: list[tuple[str, str, int, str]] = [
    ("old", "below60", 250_000, "old basic exemption boundary"),
    ("old", "below60", 250_001, "old first rupee above basic exemption"),
    ("old", "below60", 499_999, "old 87A just below limit"),
    ("old", "below60", 500_000, "old 87A at limit"),
    ("old", "below60", 500_001, "old 87A cliff"),
    ("old", "below60", 1_000_000, "old 30% slab boundary"),
    ("old", "below60", 1_000_001, "old 20%/30% slab edge"),
    ("old", "below60", 1_234_567, "old rounding anchor"),
    ("old", "below60", 5_000_001, "old surcharge 10% marginal relief"),
    ("old", "below60", 10_000_001, "old surcharge 15% marginal relief"),
    ("old", "below60", 20_000_001, "old surcharge 25% marginal relief"),
    ("old", "below60", 50_000_001, "old surcharge 37% marginal relief"),
    ("old", "senior60to79", 300_000, "senior basic exemption boundary"),
    ("old", "senior60to79", 500_000, "senior 87A limit (official display quirk)"),
    ("old", "senior60to79", 500_001, "senior 87A cliff"),
    ("old", "super_senior80plus", 500_000, "super senior exemption boundary"),
    ("old", "super_senior80plus", 500_001, "super senior first rupee above exemption"),
    ("old", "super_senior80plus", 1_000_000, "super senior 20%/30% boundary"),
    ("new", "below60", 300_000, "new FY24-25 nil slab boundary"),
    ("new", "below60", 699_999, "new 87A just below limit"),
    ("new", "below60", 700_000, "new 87A at limit"),
    ("new", "below60", 710_000, "new 87A marginal relief"),
    ("new", "below60", 722_222, "new marginal relief band end"),
    ("new", "below60", 722_223, "new first rupee after marginal band"),
    ("new", "below60", 750_000, "new beyond marginal band"),
    ("new", "below60", 1_000_000, "new 15%/20% slab boundary"),
    ("new", "below60", 1_000_001, "new rounding anchor"),
    ("new", "below60", 1_200_000, "new 15%/20% slab start"),
    ("new", "below60", 1_500_000, "new top slab boundary"),
    ("new", "below60", 1_234_567, "new rounding anchor"),
    ("new", "below60", 5_000_001, "new surcharge 10% marginal relief"),
    ("new", "below60", 10_000_001, "new surcharge 15% marginal relief"),
    ("new", "below60", 20_000_001, "new surcharge 25% marginal relief"),
    ("new", "below60", 50_000_001, "new surcharge capped at 25% above 5Cr"),
]


def select_cases() -> list[dict[str, Any]]:
    data = json.loads((HERE / "test_cases.json").read_text(encoding="utf-8"))
    cases = [c for c in data["cases"] if c["input"]["financial_year"] == "FY2024-25"]
    selected: list[dict[str, Any]] = []
    used: set[tuple[str, int]] = set()
    for regime, age, target, purpose in TARGETS:
        matches = [
            c for c in cases
            if c["input"]["age_category"] == age and c["expected"][regime]["total_income"] == target
        ]
        if not matches:
            raise RuntimeError(f"No baseline case found for {regime} age={age} total_income={target} ({purpose})")
        # Prefer a simple salary-only case (fewer moving parts) while ensuring distinct case/regime pairs.
        matches.sort(key=lambda c: (c["input"]["gross_salary"] - target, c["id"]))
        chosen = next((c for c in matches if (c["id"], 0 if regime == "old" else 1) not in used), matches[0])
        used.add((chosen["id"], 0 if regime == "old" else 1))
        selected.append(
            {
                "check_id": f"OFF-{len(selected) + 1:02d}",
                "case_id": chosen["id"],
                "assessment_year": "2025-26",
                "financial_year": "FY2024-25",
                "regime": regime,
                "age_category": age,
                "net_taxable_income": target,
                "purpose": purpose,
                "expected": chosen["expected"][regime],
            }
        )
    return selected


def main() -> int:
    selected = select_cases()
    print(f"Selected {len(selected)} official-calculator checks from baseline test cases.")
    # official_calculator.check_cases expects case keys assessment_year/regime/age_category/net_taxable_income.
    browser_cases = [
        {
            "case_id": s["check_id"],
            "assessment_year": s["assessment_year"],
            "regime": s["regime"],
            "age_category": s["age_category"],
            "residential_status": "Resident",
            "net_taxable_income": s["net_taxable_income"],
        }
        for s in selected
    ]
    official = check_cases(browser_cases)
    by_id = {row["case_id"]: row for row in official}
    rows: list[dict[str, Any]] = []
    for s in selected:
        o = by_id[s["check_id"]]
        e = s["expected"]
        line_keys = ["income_tax_before_rebate", "rebate_87a", "income_tax_after_rebate", "surcharge", "cess", "total_tax_liability"]
        official_keys = ["income_tax", "rebate_87a", "income_tax_after_rebate", "surcharge", "cess", "total_tax_liability"]
        display_match = all(e[ek] == o[ok] for ek, ok in zip(line_keys, official_keys))
        total_match = e["total_tax_liability"] == o["total_tax_liability"]
        note = ""
        if not display_match and total_match and s["regime"] == "old" and s["age_category"] != "below60" and s["net_taxable_income"] <= 500_000:
            note = (
                "Official calculator displays pre-rebate tax/rebate using general exemption for rebate-eligible "
                "senior/super-senior; total tax liability matches (₹0). Our engine uses statutory age-specific slab."
            )
        elif not display_match and total_match:
            note = "Display line rounding differs by ₹1 from engine; total tax liability matches."
        rows.append(
            {
                "check_id": s["check_id"],
                "case_id": s["case_id"],
                "purpose": s["purpose"],
                "assessment_year": s["assessment_year"],
                "financial_year": s["financial_year"],
                "regime": s["regime"],
                "age_category": s["age_category"],
                "net_taxable_income": s["net_taxable_income"],
                "expected_income_tax_before_rebate": e["income_tax_before_rebate"],
                "expected_rebate_87a": e["rebate_87a"],
                "expected_income_tax_after_rebate": e["income_tax_after_rebate"],
                "expected_surcharge": e["surcharge"],
                "expected_cess": e["cess"],
                "expected_total_tax_liability": e["total_tax_liability"],
                "official_income_tax": o["income_tax"],
                "official_rebate_87a": o["rebate_87a"],
                "official_income_tax_after_rebate": o["income_tax_after_rebate"],
                "official_surcharge": o["surcharge"],
                "official_cess": o["cess"],
                "official_total_tax_liability": o["total_tax_liability"],
                "match_total": total_match,
                "match_display_lines": display_match,
                "note": note,
                "checked_at_utc": o["checked_at_utc"],
            }
        )

    import csv

    csv_path = HERE / "official_calculator_checks.csv"
    json_path = HERE / "official_calculator_checks.json"
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    json_path.write_text(json.dumps(rows, indent=2), encoding="utf-8")
    mismatch = [r for r in rows if not r["match_total"]]
    print(f"Wrote {len(rows)} checks -> {csv_path}")
    print(f"Total-tax matches: {len(rows) - len(mismatch)}/{len(rows)}; mismatches: {len(mismatch)}")
    for r in rows:
        if not r["match_display_lines"]:
            print("NOTE:", r["check_id"], r["case_id"], r["regime"], r["age_category"], r["net_taxable_income"], "->", r["note"])
    print("Distinct test cases covered:", len({r["case_id"] for r in rows}))
    return 1 if mismatch else 0


if __name__ == "__main__":
    raise SystemExit(main())
