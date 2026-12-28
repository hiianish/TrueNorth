"""Stage 3 artifact checks: FY25 official checks, structured-output LLM results, Task 5 logs."""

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
        pytest.skip(f"artifact not generated yet: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def test_fy25_official_calculator_checks() -> None:
    csv_path = ROOT / "project_a/tests/official_calculator_checks_fy2025_26.csv"
    if not csv_path.exists():
        pytest.skip("FY25 official calculator checks not generated yet")
    with csv_path.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) >= 30
    assert len({r["case_id"] for r in rows}) >= 30
    assert {r["regime"] for r in rows} == {"old", "new"}
    assert {r["assessment_year"] for r in rows} == {"2026-27"}
    bad = [r["check_id"] for r in rows if r["match_total"].lower() != "true"]
    assert not bad, f"FY25 official total-tax mismatches: {bad}"
    for r in rows:
        if r["match_display_lines"].lower() != "true":
            assert r["match_total"].lower() == "true" and r["note"]


def test_stage3_deterministic_metrics() -> None:
    data = _load(RES / "stage3_deterministic_metrics.json")
    assert data["total_cases"] == 414
    assert data["by_year_cases"] == {"FY2024-25": 226, "FY2025-26": 188}
    for engine in ("hand_coded_rules", "llm_compiled_rules"):
        allm = data["engines"][engine]["all_cases"]
        assert allm["exact_full_fields_rate"] == 1.0
        assert allm["deterministic_full_suite"] is True
        assert allm["trace_clause_coverage"] == 1.0
        for fy in ("FY2024-25", "FY2025-26"):
            assert data["engines"][engine][fy]["exact_full_fields_rate"] == 1.0
    compiles = data["engines"]["llm_compiled_rules"]["compile_calls"]
    assert {c["financial_year"] for c in compiles} == {"FY2024-25", "FY2025-26"}
    by_fy = {c["financial_year"]: c for c in compiles}
    # FY25 compile uses provider-enforced structured output; FY24 baseline compile was prompt-only (historical).
    assert by_fy["FY2025-26"]["schema_enforced"] is True
    assert by_fy["FY2025-26"]["provider"] == "openai" and by_fy["FY2025-26"]["model"] == "gpt-4o-mini"


def test_task5_migration_and_canary_logs() -> None:
    hand = _load(RES / "task5_hand_coded_migration.json")
    assert hand["before"]["loud_errors"] == hand["before"]["canary_attempts"]
    assert hand["before"]["silent_wrong_answers"] == 0
    assert hand["after"]["accuracy"] == 1.0
    canaries = _load(RES / "task5_silent_failure_canaries.json")
    assert canaries["mutants_tested"] == canaries["mutants_caught"] == 3
    qt = _load(RES / "fy2025_26/task5_query_time_canary.json")
    assert qt["model"] == "gpt-4o-mini" and qt["provider"] == "openai"
    assert qt["before_silent_failures"] == qt["canary_cases"]  # stale FY24 rule text = silent wrong answers
    assert qt["after_schema_enforced_all"] is True


def test_structured_output_query_time_and_parser_artifacts() -> None:
    for fy, n_cases, dirname in [("FY2024-25", 226, "fy2024_25"), ("FY2025-26", 188, "fy2025_26")]:
        acc = _load(STRUCT / dirname / "accuracy_summary.json")
        assert acc["n_calls"] == n_cases
        assert acc["model"] == "gpt-4o-mini" and acc["provider"] == "openai"
        assert acc["schema_enforced_calls"] == acc["n_valid_json"]
        assert acc["schema_name"] == "QueryTimeAnswer"
        assert acc["prompt_version"] == "query_time_v3_structured"
        jsonl = STRUCT / dirname / "accuracy_predictions.jsonl"
        assert len([l for l in jsonl.read_text(encoding="utf-8").splitlines() if l.strip()]) == n_cases
        det = _load(STRUCT / dirname / "determinism_summary.json")
        assert det["repeats_per_case"] == 10 and det["n_calls"] == det["n_cases"] * 10
        assert det["model"] == "gpt-4o-mini"
        assert 0.0 <= det["share_cases_both_totals_deterministic"] <= 1.0

    par = _load(STRUCT / "parser/parser_summary.json")
    assert par["n_cases"] == 50
    assert par["provider"] == "openai" and par["model"] == "gpt-4o-mini"
    assert par["schema_enforced_calls"] == par["n_valid_responses"]
    assert par["schema_name"] == "ParserExtraction"
    assert par["prompt_version"] == "parser_v2_structured"
    assert 0.8 <= par["status_accuracy"] <= 1.0
    assert 0.85 <= par["ready_field_accuracy"] <= 1.0
    assert par["false_assumption_cases"] >= 0
    assert 0.6 <= par["clarification_case_hit_rate"] <= 1.0


def test_results_docs_exist() -> None:
    for path in [ROOT / "RESULTS_A.md", ROOT / "DECISION_MATRIX.md"]:
        assert path.exists() and path.stat().st_size > 500
