"""Artifact checks for generated Project B results (skip if the full pipeline has not been run)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "project_b/results"


def _load(name: str):
    path = RESULTS / name
    if not path.exists():
        pytest.skip(f"Project B artifact not generated yet: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def test_raw_profile_artifact_has_real_issues() -> None:
    prof = _load("raw_profile.json")
    assert prof["row_count"] == 3_224_723
    ids = {it["id"] for it in prof["issues"]}
    for required in (
        "exact_duplicates",
        "closed_before_created",
        "zip_borough_mismatch",
        "complaint_descriptor_mismatch",
        "resolution_status_contradiction",
        "pii_in_free_text",
    ):
        assert required in ids


def test_detector_metrics_cover_all_12_problems_and_two_families() -> None:
    from project_b.common import PROBLEM_TYPES

    metrics = _load("detector_metrics.json")
    for p in PROBLEM_TYPES:
        assert p in metrics["metrics"]
        for fam in ("rule", "statistical"):
            m = metrics["metrics"][p][fam]
            assert 0.0 <= m["detection_rate"] <= 1.0
            assert 0.0 <= m["false_alarm_rate"] <= 1.0
            assert m["throughput_rows_per_sec"] > 0
            assert m["api_cost_per_million_rows_usd"] == 0.0
            assert 0.0 <= m["explanation_clarity_mean"] <= 3.0
    assert (RESULTS / "detector_metrics.md").exists()
    assert (RESULTS / "sample_alerts.json").exists()
