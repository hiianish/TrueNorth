"""Automate the official CBDT Income Tax Calculator for cross-checking expected tax.

Source: https://www.incometaxindia.gov.in/income-tax-calculator
Version: Income-Tax Act, 1961 (Assessment years 2025-26 and 2026-27)

The site blocks plain HTTP clients and headless browsers, so this uses Playwright with a
normal visible Chromium window. The window is a separate temporary profile; it does not
touch the user's Chrome profile or credentials.

Run standalone:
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


def write_results(results: list[dict[str, Any]], csv_path: Path, json_path: Path | None = None) -> None:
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
    if json_path is not None:
        json_path.parent.mkdir(parents=True, exist_ok=True)
        json_path.write_text(
            json.dumps([{k: v for k, v in r.items() if k != "results_text"} for r in results], indent=2),
            encoding="utf-8",
        )


def _demo_cases() -> list[dict[str, Any]]:
    return [
        {"case_id": "demo_new_2025_10L", "assessment_year": "2025-26", "regime": "new", "age_category": "below60", "net_taxable_income": 1_000_000},
        {"case_id": "demo_old_2025_10L", "assessment_year": "2025-26", "regime": "old", "age_category": "below60", "net_taxable_income": 1_000_000},
        {"case_id": "demo_new_2026_12L", "assessment_year": "2026-27", "regime": "new", "age_category": "below60", "net_taxable_income": 1_200_000},
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true", help="run three quick demo cases")
    parser.add_argument("--cases-json", type=Path, help="JSON list of cases")
    parser.add_argument("--out-csv", type=Path, default=Path("project_a/tests/official_calculator_checks.csv"))
    parser.add_argument("--out-json", type=Path, default=Path("project_a/tests/official_calculator_checks.json"))
    parser.add_argument("--screenshot", type=Path, default=None)
    parser.add_argument("--no-minimize", action="store_true")
    args = parser.parse_args(argv)

    if args.demo:
        cases = _demo_cases()
    elif args.cases_json:
        cases = json.loads(args.cases_json.read_text(encoding="utf-8"))
    else:
        parser.error("provide --demo or --cases-json")
    results = check_cases(cases, minimize=not args.no_minimize, screenshot=args.screenshot)
    if args.demo:
        for row in results:
            print(json.dumps({k: v for k, v in row.items() if k not in ("results_text",)}, indent=2))
    else:
        write_results(results, args.out_csv, args.out_json)
        print(f"Wrote {len(results)} official calculator checks -> {args.out_csv}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
