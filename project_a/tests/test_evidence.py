"""Evidence/artifact checks: official calculator cross-checks, deterministic metrics, LLM summaries, law-change logs."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
RES = ROOT / "project_a/results"
STRUCT = RES / "structured_gpt4o_mini"


def _load(path: Path):
    if not path.exists():
        pytest.skip(f"derived summary not generated yet (run reproduce.py): {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _official_rows(name: str) -> list[dict]:
    path = ROOT / "project_a/tests" / name
    if not path.exists():
        pytest.skip(f"official checks not generated yet: {name}")
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


@pytest.mark.parametrize("csv_name,expected_ay", [
    ("official_calculator_checks.csv", "2025-26"),
    ("official_calculator_checks_fy2025_26.csv", "2026-27"),
])
def test_official_calculator_checks(csv_name: str, expected_ay: str) -> None:
    rows = _official_rows(csv_name)
    assert len(rows) >= 30
    assert len({r["case_id"] for r in rows}) >= 30
    assert {r["regime"] for r in rows} == {"old", "new"}
    assert {r["assessment_year"] for r in rows} == {expected_ay}
    bad = [r["check_id"] for r in rows if r["match_total"].lower() != "true"]
    assert not bad, f"official total-tax mismatches: {bad}"
    for r in rows:
        if r["match_display_lines"].lower() != "true":
            assert r["match_total"].lower() == "true" and r["note"]
        assert r["expected_total_tax_liability"] == r["official_total_tax_liability"]


def test_deterministic_metrics() -> None:
    data = _load(RES / "deterministic_metrics.json")
    assert data["total_cases"] == 414
    assert data["by_year_cases"] == {"FY2024-25": 226, "FY2025-26": 188}
    for engine in ("hand_coded_rules", "llm_compiled_rules"):
        allm = data["engines"][engine]["all_cases"]
        assert allm["exact_full_fields_rate"] == 1.0
        assert allm["deterministic_full_suite"] is True
        assert allm["determinism_repeats"] == 10
        assert allm["trace_clause_coverage"] == 1.0
        assert allm["api_cost_per_1000_requests_usd"] == 0.0
        for fy in ("FY2024-25", "FY2025-26"):
            assert data["engines"][engine][fy]["exact_full_fields_rate"] == 1.0
    compiles = data["engines"]["llm_compiled_rules"]["compile_calls"]
    by_fy = {c["financial_year"]: c for c in compiles}
    assert set(by_fy) == {"FY2024-25", "FY2025-26"}
    assert by_fy["FY2025-26"]["schema_enforced"] is True
    assert by_fy["FY2025-26"]["provider"] == "openai" and by_fy["FY2025-26"]["model"] == "gpt-4o-mini"


def test_law_change_logs_and_canaries() -> None:
    hand = _load(RES / "law_change_hand_coded.json")
    assert hand["before"]["loud_errors"] == hand["before"]["canary_attempts"] == 5
    assert hand["before"]["silent_wrong_answers"] == 0
    assert hand["after"]["accuracy"] == 1.0 and hand["change"]["silent_failures"] == 0
    compiled = _load(RES / "law_change_llm_compiled.json")
    assert compiled["before"]["loud_errors"] == 5 and compiled["before"]["silent_wrong_answers"] == 0
    assert compiled["after"]["accuracy"] == 1.0 and compiled["change"]["review_numeric_corrections"] == 0
    canaries = _load(RES / "law_change_canaries.json")
    assert canaries["mutants_tested"] == canaries["mutants_caught"] == 3
    qt = _load(RES / "fy2025_26/law_change_query_time_canary.json")
    assert qt["model"] == "gpt-4o-mini" and qt["provider"] == "openai"
    assert qt["before_silent_failures"] == qt["canary_cases"] == 5
    assert qt["after_schema_enforced_all"] is True


def test_structured_llm_artifacts() -> None:
    for fy, n_cases, dirname in [("FY2024-25", 226, "fy2024_25"), ("FY2025-26", 188, "fy2025_26")]:
        acc = _load(STRUCT / dirname / "accuracy_summary.json")
        assert acc["n_calls"] == n_cases
        assert acc["model"] == "gpt-4o-mini" and acc["provider"] == "openai"
        assert acc["schema_enforced_calls"] == acc["n_valid_json"] == n_cases
        assert acc["schema_name"] == "QueryTimeAnswer"
        assert acc["prompt_version"] in ("query_time_v3_structured", "query_time_v4_structured")
        jsonl = STRUCT / dirname / "accuracy_predictions.jsonl"
        assert len([l for l in jsonl.read_text(encoding="utf-8").splitlines() if l.strip()]) == n_cases
        assert 0.0 <= acc["both_exact_rate"] <= 1.0
        assert acc["actual_free_tier_cost_usd"] == 0.0
        assert acc["list_cost_per_1000_requests_usd"] > 0
        det = _load(STRUCT / dirname / "determinism_summary.json")
        assert det["repeats_per_case"] == 10 and det["n_cases"] >= 5
        assert det["n_calls"] == det["n_cases"] * 10
        assert det["model"] == "gpt-4o-mini"
        assert 0.0 <= det["share_cases_both_totals_deterministic"] <= 1.0
        assert 0.0 <= det["mean_full_output_mode_share"] <= 1.0
        det_lines = [l for l in (STRUCT / dirname / "determinism_predictions.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
        assert len(det_lines) == det["n_calls"]

    par = _load(STRUCT / "parser/parser_summary.json")
    assert par["n_cases"] == 50 and par["provider"] == "openai" and par["model"] == "gpt-4o-mini"
    assert par["schema_enforced_calls"] == par["n_valid_responses"]
    assert par["schema_name"] == "ParserExtraction"
    assert par["prompt_version"] in ("parser_v2_structured", "parser_v3_structured")
    assert 0.8 <= par["status_accuracy"] <= 1.0
    assert 0.85 <= par["ready_field_accuracy"] <= 1.0
    assert par["false_assumption_cases"] >= 0
    assert 0.6 <= par["clarification_case_hit_rate"] <= 1.0
    assert len([l for l in (STRUCT / "parser/parser_predictions.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]) == 50


def test_docs_exist() -> None:
    for path in [ROOT / "RESULTS_A.md", ROOT / "DECISION_MATRIX.md", ROOT / "README.md"]:
        assert path.exists() and path.stat().st_size > 500
