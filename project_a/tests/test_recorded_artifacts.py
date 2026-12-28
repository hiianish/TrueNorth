"""Checks that the committed measurement artifacts exist and are internally consistent.

These tests do NOT call any LLM; they validate the saved raw predictions/summaries.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
RES = ROOT / "project_a/results"


def _load(path: Path):
    if not path.exists():
        pytest.skip(f"artifact not generated yet: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def test_deterministic_baseline_metrics() -> None:
    data = _load(RES / "baseline_deterministic_metrics.json")
    assert data["n_cases"] >= 200
    for engine in ("hand_coded_rules", "llm_compiled_rules"):
        m = data["engines"][engine]
        assert m["exact_full_fields_rate"] == 1.0
        assert m["exact_total_tax_rate"] == 1.0
        assert m["deterministic_full_suite"] is True
        assert m["determinism_repeats"] == 10
        assert m["trace_clause_coverage"] == 1.0
        assert m["api_cost_per_1000_requests_usd"] == 0.0
    assert "compile" in data["engines"]["llm_compiled_rules"]


def test_query_time_accuracy_artifact() -> None:
    summary = _load(RES / "query_time_baseline/accuracy_summary.json")
    jsonl = RES / "query_time_baseline/accuracy_predictions.jsonl"
    records = [json.loads(l) for l in jsonl.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(records) == summary["n_calls"] >= 200
    assert summary["model"] == "gemini-3.5-flash-lite"
    assert 0.0 <= summary["both_exact_rate"] <= 1.0
    assert summary["n_valid_json"] + summary["n_errors"] == summary["n_calls"]
    assert len(summary["scored"]) == summary["n_calls"]
    assert summary["actual_free_tier_cost_usd"] == 0.0
    assert summary["list_cost_per_1000_requests_usd"] > 0


def test_query_time_determinism_artifact() -> None:
    summary = _load(RES / "query_time_baseline/determinism_summary.json")
    jsonl = RES / "query_time_baseline/determinism_predictions.jsonl"
    records = [json.loads(l) for l in jsonl.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert summary["repeats_per_case"] == 10
    assert summary["n_cases"] >= 5
    assert len(records) == summary["n_calls"] == summary["n_cases"] * 10
    assert 0.0 <= summary["share_cases_both_totals_deterministic"] <= 1.0
    assert 0.0 <= summary["mean_full_output_mode_share"] <= 1.0


def test_parser_artifact() -> None:
    summary = _load(RES / "parser_baseline/parser_summary.json")
    jsonl = RES / "parser_baseline/parser_predictions.jsonl"
    records = [json.loads(l) for l in jsonl.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert summary["n_cases"] == 50
    assert len(records) == 50
    assert 0.0 <= summary["status_accuracy"] <= 1.0
    assert summary["false_assumption_cases"] >= 0
    assert summary["list_cost_per_1000_queries_usd"] > 0


def test_stage2_summary_generated() -> None:
    summary = _load(RES / "stage2_summary.json")
    assert summary["financial_year"] == "FY2024-25"
    assert (RES / "stage2_summary.md").exists()
