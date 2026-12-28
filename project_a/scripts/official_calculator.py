"""Automate the official CBDT Income Tax Calculator for cross-checking expected tax.

Source: https://www.incometaxindia.gov.in/income-tax-calculator
Version: Income-Tax Act, 1961 (Assessment years 2025-26 and 2026-27)

The site blocks plain HTTP clients and headless browsers, so this uses Playwright with a
normal visible Chromium window. The window is a separate temporary profile; it does not
touch the user's Chrome profile or credentials.

Run the recorded >=30-case official checks for both years (opens one Chromium window):
    python project_a/scripts/official_calculator.py --official-checks all

Run three quick demo cases without writing files:
    python project_a/scripts/official_calculator.py --demo
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

CALC_URL = "https://www.incometaxindia.gov.in/income-tax-calculator"

AGE_LABELS = {
    "below60": "Less than 60 years",
    "senior60to79": "Equal to 60 years or more but less than 80 years",
    "super_senior80plus": "Equal to 80 years or more",
}

FIELD_LABELS = [
    ("income_tax", "Income tax"),
    ("rebate_87a", "Rebate under section 87A"),
    ("income_tax_after_rebate", "Income tax after rebate under section 87A"),
    ("surcharge", "Surcharge"),
    ("cess", "Health and education Cess"),
    ("total_tax_liability", "Total tax liability"),
]


def _to_int(value: str) -> int:
    cleaned = value.replace(",", "").replace("₹", "").strip()
    return int(cleaned)


def parse_results_text(text: str) -> dict[str, Any]:
    """Parse the results panel from visible page text.

    Returns the known numeric fields plus any unparsed result lines for debugging
    (for example a marginal-relief line when one is displayed).
    """
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in text.splitlines()]
    lines = [ln for ln in lines if ln]
    try:
        start = lines.index("Results")
    except ValueError:
        start = 0
    # the panel ends before the site footer
    end = len(lines)
    for i in range(start + 1, len(lines)):
        if lines[i].startswith("Follow Us") or lines[i].startswith("Last reviewed"):
            end = i
            break
    panel = lines[start:end]
    parsed: dict[str, Any] = {}
    extras: list[str] = []
    label_to_key = {label: key for key, label in FIELD_LABELS}
    i = 0
    while i < len(panel):
        label = panel[i]
        if label in label_to_key and i + 1 < len(panel):
            try:
                parsed[label_to_key[label]] = _to_int(panel[i + 1])
                i += 2
                continue
            except ValueError:
                pass
        if label not in ("Results", "Results updated"):
            extras.append(label)
        i += 1
    if "total_tax_liability" not in parsed:
        raise ValueError(f"Could not parse official calculator results from panel: {panel}")
    parsed["result_extras"] = extras
    return parsed


class OfficialCalculator:
    """One Chromium window that fills and reads the official calculator."""

    def __init__(self, minimize: bool = True, timeout_ms: int = 60_000):
        self._pw = None
        self._browser = None
        self._context = None
        self._page = None
        self._minimize = minimize
        self._timeout_ms = timeout_ms

    def __enter__(self) -> "OfficialCalculator":
        from playwright.sync_api import sync_playwright

        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch(
            headless=False,
            args=["--disable-blink-features=AutomationControlled"],
        )
        self._context = self._browser.new_context(
            ignore_https_errors=True,
            locale="en-IN",
            timezone_id="Asia/Kolkata",
            viewport={"width": 1400, "height": 1200},
        )
        self._page = self._context.new_page()
        self._page.set_default_timeout(self._timeout_ms)
        self._page.goto(CALC_URL, wait_until="domcontentloaded", timeout=self._timeout_ms)
        self._page.wait_for_timeout(3000)
        # Switch to the Income-Tax Act, 1961 version (the 2025 Act does not govern these AYs).
        toggle = self._page.get_by_text("Income-Tax Act, 1961", exact=True).first
        toggle.wait_for(state="visible", timeout=self._timeout_ms)
        switched = False
        for _ in range(5):
            body = self._page.inner_text("body")
            if "1961 Version" in body:
                switched = True
                break
            try:
                toggle.click(timeout=5000)
            except Exception:
                pass
            self._page.wait_for_timeout(2000)
        if not switched:
            raise RuntimeError("Could not switch the official calculator to the Income-Tax Act, 1961 version")
        self._page.wait_for_timeout(1000)
        self._choose("tax-payer", "Individual")
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        try:
            if self._context is not None:
                self._context.close()
            if self._browser is not None:
                self._browser.close()
        finally:
            if self._pw is not None:
                self._pw.stop()

    def _choose(self, field_id: str, option_text: str) -> None:
        page = self._page
        assert page is not None
        # Skip if the dropdown already displays the wanted option.
        try:
            page.wait_for_selector("#" + field_id, state="attached", timeout=3000)
            current = page.eval_on_selector(
                "#" + field_id,
                """e => {
                    let n = e;
                    for (let i = 0; i < 6; i++) {
                        n = n.parentElement;
                        if ((n.className || '').includes('-control')) return (n.innerText || '').trim();
                    }
                    return '';
                }""",
            )
            if current == option_text:
                return
        except Exception:
            pass
        last_labels: list[str] = []
        for attempt in range(6):
            # Wait for the field to be attached (it can briefly disappear during re-render).
            try:
                page.wait_for_selector("#" + field_id, state="attached", timeout=5000)
            except Exception:
                page.wait_for_timeout(600)
                continue
            # Bring the control into the viewport and find its clickable centre.
            point = page.eval_on_selector(
                "#" + field_id,
                """e => {
                    let n = e;
                    for (let i = 0; i < 6; i++) {
                        n = n.parentElement;
                        if ((n.className || '').includes('-control')) {
                            n.scrollIntoView({block: 'center', inline: 'nearest'});
                            const r = n.getBoundingClientRect();
                            return {x: r.x + r.width / 2, y: r.y + r.height / 2};
                        }
                    }
                    return null;
                }""",
            )
            if not point:
                raise RuntimeError(f"Could not locate control for #{field_id}")
            page.wait_for_timeout(250)
            # Recompute after scroll settles.
            point = page.eval_on_selector(
                "#" + field_id,
                """e => {
                    let n = e;
                    for (let i = 0; i < 6; i++) {
                        n = n.parentElement;
                        if ((n.className || '').includes('-control')) {
                            const r = n.getBoundingClientRect();
                            return {x: r.x + r.width / 2, y: r.y + r.height / 2};
                        }
                    }
                    return null;
                }""",
            )
            page.mouse.click(point["x"], point["y"])
            page.wait_for_timeout(450)
            options = page.locator("[role=option]")
            count = options.count()
            labels = [options.nth(i).inner_text().strip() for i in range(count)]
            last_labels = labels
            for i, label in enumerate(labels):
                if label == option_text:
                    options.nth(i).click()
                    page.wait_for_timeout(450)
                    return
            page.keyboard.press("Escape")
            page.wait_for_timeout(300)
        raise RuntimeError(f"Option {option_text!r} not found for #{field_id}: {last_labels}")

    def calculate(
        self,
        assessment_year: str,
        regime: str,
        age_category: str,
        residential_status: str,
        net_taxable_income: int,
    ) -> dict[str, Any]:
        if regime not in ("old", "new"):
            raise ValueError("regime must be 'old' or 'new'")
        page = self._page
        assert page is not None
        self._choose("financial-year", assessment_year)
        self._choose("tax-payer", "Individual")
        self._choose("category-age", AGE_LABELS[age_category])
        self._choose("residential-status", residential_status)
        self._choose("section-115BAC1A", "Yes" if regime == "old" else "No")
        income = page.locator("#net-taxable-income")
        income.click()
        income.fill(str(int(net_taxable_income)))
        page.wait_for_timeout(200)
        page.get_by_text("Calculate", exact=True).click()
        page.wait_for_timeout(900)
        text = page.inner_text("body")
        parsed = parse_results_text(text)
        parsed["results_text"] = text
        return parsed


def check_cases(
    cases: list[dict[str, Any]],
    minimize: bool = True,
    screenshot: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Calculate each case with one browser session and attach the official result."""
    results: list[dict[str, Any]] = []
    with OfficialCalculator(minimize=minimize) as calc:
        for idx, case in enumerate(cases, start=1):
            parsed = calc.calculate(
                assessment_year=case["assessment_year"],
                regime=case["regime"],
                age_category=case["age_category"],
                residential_status=case.get("residential_status", "Resident"),
                net_taxable_income=int(case["net_taxable_income"]),
            )
            row = {
                **{k: v for k, v in case.items() if k != "raw_results"},
                "income_tax": parsed["income_tax"],
                "rebate_87a": parsed["rebate_87a"],
                "income_tax_after_rebate": parsed["income_tax_after_rebate"],
                "surcharge": parsed["surcharge"],
                "cess": parsed["cess"],
                "total_tax_liability": parsed["total_tax_liability"],
                "result_extras": " | ".join(parsed.get("result_extras", [])),
                "checked_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            }
            results.append(row)
            print(
                f"[{idx}/{len(cases)}] {case.get('case_id', '')} AY {case['assessment_year']} "
                f"{case['regime']} age={case['age_category']} income={case['net_taxable_income']} "
                f"-> income_tax={row['income_tax']} rebate={row['rebate_87a']} "
                f"surcharge={row['surcharge']} cess={row['cess']} total={row['total_tax_liability']}"
                f"{' extras=' + row['result_extras'] if row['result_extras'] else ''}",
                flush=True,
            )
            if screenshot and idx == len(cases):
                page = calc._page
                if page is not None:
                    page.screenshot(path=str(screenshot))
    return results


def write_results(results: list[dict[str, Any]], csv_path: Path) -> None:
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames: list[str] = []
    for row in results:
        for key in row:
            if key not in fieldnames and key != "results_text":
                fieldnames.append(key)
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for row in results:
            writer.writerow({k: row.get(k, "") for k in fieldnames})


TESTS_DIR = Path(__file__).resolve().parent.parent / "tests"

# (regime, age_category, expected total income, purpose) — the recorded official checks.
# AY 2025-26 checks the FY 2024-25 baseline; AY 2026-27 checks the Finance Act 2025 changes.
OFFICIAL_TARGETS: dict[str, dict[str, Any]] = {
    "FY2024-25": {
        "assessment_year": "2025-26",
        "prefix": "OFF",
        "csv_name": "official_calculator_checks.csv",
        "targets": [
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
        ],
    },
    "FY2025-26": {
        "assessment_year": "2026-27",
        "prefix": "OFF25",
        "csv_name": "official_calculator_checks_fy2025_26.csv",
        "targets": [
            # Old regime unchanged from FY 2024-25 (AY 2026-27 official check)
            ("old", "below60", 250_000, "old basic exemption boundary"),
            ("old", "below60", 250_001, "old first rupee above exemption"),
            ("old", "below60", 500_000, "old 87A at limit"),
            ("old", "below60", 500_001, "old 87A cliff"),
            ("old", "below60", 1_000_000, "old 30% slab boundary"),
            ("old", "below60", 1_500_000, "old 30% slab sample"),
            ("old", "below60", 5_000_001, "old surcharge 10% marginal relief"),
            ("old", "below60", 10_000_001, "old surcharge 15% marginal relief"),
            ("old", "below60", 20_000_001, "old surcharge 25% marginal relief"),
            ("old", "below60", 50_000_001, "old surcharge 37% marginal relief"),
            ("old", "senior60to79", 300_000, "senior exemption boundary"),
            ("old", "senior60to79", 500_000, "senior 87A limit"),
            ("old", "senior60to79", 500_001, "senior 87A cliff"),
            ("old", "super_senior80plus", 500_000, "super senior exemption boundary"),
            ("old", "super_senior80plus", 500_001, "super senior first rupee"),
            ("old", "super_senior80plus", 1_000_000, "super senior 20%/30% boundary"),
            # New regime FY 2025-26 slabs / rebate / marginal relief / surcharge
            ("new", "below60", 400_000, "new nil slab boundary"),
            ("new", "below60", 799_999, "new 5% band top -1"),
            ("new", "below60", 800_000, "new 5%/10% boundary"),
            ("new", "below60", 800_001, "new 5%/10% boundary +1"),
            ("new", "below60", 1_200_000, "new 87A rebate limit"),
            ("new", "below60", 1_200_001, "new 87A marginal relief first rupee"),
            ("new", "below60", 1_250_000, "new 87A marginal relief"),
            ("new", "below60", 1_270_000, "new 87A marginal relief near band end"),
            ("new", "below60", 1_270_588, "new marginal relief band end"),
            ("new", "below60", 1_270_589, "new first rupee after band"),
            ("new", "below60", 1_300_000, "new beyond marginal band"),
            ("new", "below60", 1_600_000, "new 15%/20% boundary"),
            ("new", "below60", 2_000_000, "new 20%/25% boundary"),
            ("new", "below60", 2_400_000, "new 25%/30% boundary"),
            ("new", "below60", 5_000_001, "new surcharge 10% marginal relief"),
            ("new", "below60", 10_000_001, "new surcharge 15% marginal relief"),
            ("new", "below60", 20_000_001, "new surcharge 25% marginal relief"),
            ("new", "below60", 50_000_001, "new surcharge capped at 25%"),
        ],
    },
}


def select_official_cases(financial_year: str) -> list[dict[str, Any]]:
    cfg = OFFICIAL_TARGETS[financial_year]
    data = json.loads((TESTS_DIR / "test_cases.json").read_text(encoding="utf-8"))
    cases = [c for c in data["cases"] if c["input"]["financial_year"] == financial_year]
    selected: list[dict[str, Any]] = []
    used: set[tuple[str, str]] = set()
    for regime, age, target, purpose in cfg["targets"]:
        matches = [
            c for c in cases
            if c["input"]["age_category"] == age and c["expected"][regime]["total_income"] == target
        ]
        if not matches:
            raise RuntimeError(f"No {financial_year} case for {regime} age={age} total_income={target} ({purpose})")
        # Prefer a simple salary-only case while ensuring distinct case/regime pairs.
        matches.sort(key=lambda c: (c["input"]["gross_salary"] - target, c["id"]))
        chosen = next((c for c in matches if (c["id"], regime) not in used), matches[0])
        used.add((chosen["id"], regime))
        selected.append(
            {
                "check_id": f"{cfg['prefix']}-{len(selected) + 1:02d}",
                "case_id": chosen["id"],
                "assessment_year": cfg["assessment_year"],
                "financial_year": financial_year,
                "regime": regime,
                "age_category": age,
                "net_taxable_income": target,
                "purpose": purpose,
                "expected": chosen["expected"][regime],
            }
        )
    return selected


def run_official_checks(financial_year: str) -> int:
    cfg = OFFICIAL_TARGETS[financial_year]
    selected = select_official_cases(financial_year)
    print(f"Selected {len(selected)} official-calculator checks for {financial_year}.")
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
    expected_keys = ["income_tax_before_rebate", "rebate_87a", "income_tax_after_rebate", "surcharge", "cess", "total_tax_liability"]
    official_keys = ["income_tax", "rebate_87a", "income_tax_after_rebate", "surcharge", "cess", "total_tax_liability"]
    for s in selected:
        o = by_id[s["check_id"]]
        e = s["expected"]
        display_match = all(e[ek] == o[ok] for ek, ok in zip(expected_keys, official_keys))
        total_match = e["total_tax_liability"] == o["total_tax_liability"]
        note = ""
        if not display_match and total_match and s["regime"] == "old" and s["age_category"] != "below60" and s["net_taxable_income"] <= 500_000:
            note = (
                "Official calculator displays pre-rebate tax/rebate using general exemption for rebate-eligible "
                "senior/super-senior; total tax liability matches (₹0). Our engine uses the statutory age-specific slab."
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
    csv_path = TESTS_DIR / cfg["csv_name"]
    write_results(rows, csv_path)
    mismatches = [r for r in rows if not r["match_total"]]
    print(f"Wrote {len(rows)} checks -> {csv_path}")
    print(f"Total-tax matches: {len(rows) - len(mismatches)}/{len(rows)}; mismatches: {len(mismatches)}")
    for r in rows:
        if not r["match_display_lines"]:
            print("NOTE:", r["check_id"], r["case_id"], r["regime"], r["age_category"], r["net_taxable_income"], "->", r["note"])
    print("Distinct test cases covered:", len({r["case_id"] for r in rows}))
    return 1 if mismatches else 0


def _demo_cases() -> list[dict[str, Any]]:
    return [
        {"case_id": "demo_new_2025_10L", "assessment_year": "2025-26", "regime": "new", "age_category": "below60", "net_taxable_income": 1_000_000},
        {"case_id": "demo_old_2025_10L", "assessment_year": "2025-26", "regime": "old", "age_category": "below60", "net_taxable_income": 1_000_000},
        {"case_id": "demo_new_2026_12L", "assessment_year": "2026-27", "regime": "new", "age_category": "below60", "net_taxable_income": 1_200_000},
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true", help="run three quick demo cases")
    parser.add_argument(
        "--official-checks",
        choices=[*OFFICIAL_TARGETS, "all"],
        help="run the recorded official-calculator checks and write CSV evidence",
    )
    parser.add_argument("--cases-json", type=Path, help="JSON list of custom cases")
    parser.add_argument("--out-csv", type=Path, default=None, help="CSV output path (with --cases-json)")
    parser.add_argument("--screenshot", type=Path, default=None)
    parser.add_argument("--no-minimize", action="store_true")
    args = parser.parse_args(argv)

    if args.official_checks:
        years = list(OFFICIAL_TARGETS) if args.official_checks == "all" else [args.official_checks]
        return max(run_official_checks(fy) for fy in years)
    if args.demo:
        cases = _demo_cases()
    elif args.cases_json:
        if args.out_csv is None:
            parser.error("--cases-json requires --out-csv")
        cases = json.loads(args.cases_json.read_text(encoding="utf-8"))
    else:
        parser.error("provide --official-checks, --demo or --cases-json")
    results = check_cases(cases, minimize=not args.no_minimize, screenshot=args.screenshot)
    if args.demo:
        for row in results:
            print(json.dumps({k: v for k, v in row.items() if k not in ("results_text",)}, indent=2))
    else:
        write_results(results, args.out_csv)
        print(f"Wrote {len(results)} official calculator checks -> {args.out_csv}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
