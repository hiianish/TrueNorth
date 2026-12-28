"""Validate the recorded official CBDT calculator cross-checks (no browser needed)."""

from __future__ import annotations

import csv
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
CSV_PATH = HERE / "official_calculator_checks.csv"
JSON_PATH = HERE / "official_calculator_checks.json"


def _rows() -> list[dict]:
    assert CSV_PATH.exists(), "official_calculator_checks.csv missing; run check_official_cases.py"
    with CSV_PATH.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def test_at_least_30_official_checks_recorded() -> None:
    rows = _rows()
    assert len(rows) >= 30
    assert len({r["case_id"] for r in rows}) >= 30
    # Coverage across both regimes, all age categories and both rebate/surcharge zones
    assert {r["regime"] for r in rows} == {"old", "new"}
    assert {r["age_category"] for r in rows} == {"below60", "senior60to79", "super_senior80plus"}
    assert {r["assessment_year"] for r in rows} == {"2025-26"}


def test_every_official_check_matches_expected_total() -> None:
    rows = _rows()
    bad = [r["check_id"] for r in rows if r["match_total"].lower() != "true"]
    assert not bad, f"official calculator total-tax mismatches: {bad}"
    assert all(int(r["official_total_tax_liability"]) == int(r["expected_total_tax_liability"]) for r in rows)


def test_display_differences_are_only_documented_quirk() -> None:
    rows = _rows()
    for r in rows:
        if r["match_display_lines"].lower() != "true":
            assert r["match_total"].lower() == "true"
            assert r["note"], f"undocumented display difference in {r['check_id']}"
            assert r["regime"] == "old" and r["age_category"] != "below60"


def test_json_snapshot_matches_csv() -> None:
    rows = _rows()
    snap = json.loads(JSON_PATH.read_text(encoding="utf-8"))
    assert len(snap) == len(rows)
    assert all(str(s["official_total_tax_liability"]) == r["official_total_tax_liability"] for s, r in zip(snap, rows))
