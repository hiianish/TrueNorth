"""Fast tests for Project B LLM review prompts/schema/mapping, hybrid routing and budget estimates (no API calls)."""

from __future__ import annotations

import json

import pandas as pd

from common.llm_client import LLMResponse
from project_b.common import BATCH_LEVEL_PROBLEMS, PROBLEM_TYPES
from project_b.detectors.base import Alert
from project_b.hybrid import batch_report, merge_hybrid_alerts, plan_hybrid, audit_rows
from project_b.llm_review import (
    DEFAULT_MODEL,
    DEFAULT_PROVIDER,
    LLMReviewDetector,
    build_review_prompt,
)
from project_b.eval.evaluate_llm import EvalPlan, RequestSpec, _spec_estimate, budget_summary
from project_b.tests.helpers import make_synthetic


class MockClient:
    def __init__(self, answer: dict):
        self.answer = answer
        self.calls = 0

    def generate(self, prompt, system=None, json_mode=True, response_schema=None):
        self.calls += 1
        return LLMResponse(
            text=json.dumps(self.answer),
            parsed=self.answer,
            provider="mock",
            model="mock-model",
            latency_s=0.01,
            prompt_tokens=120,
            completion_tokens=25,
            total_tokens=145,
            attempts=1,
            schema_enforced=True,
            schema_name="LLMReviewAnswer",
        )


def _base():
    df, ref = make_synthetic(240)
    df["latitude"] = pd.to_numeric(df["latitude"])
    df["longitude"] = pd.to_numeric(df["longitude"])
    return df, ref


def test_review_prompt_builds_for_all_12_problem_types() -> None:
    df, ref = _base()
    for problem in PROBLEM_TYPES:
        row_ids = [] if problem in BATCH_LEVEL_PROBLEMS else [0, 1, 2]
        prompt = build_review_prompt(problem, df, row_ids, ref, review_scope="test scope")
        assert problem in prompt.user
        assert "LLMReviewAnswer" in prompt.system or "output" in prompt.system.lower()
        assert prompt.estimated_prompt_tokens > 0
        if problem in BATCH_LEVEL_PROBLEMS:
            assert "(none - batch-level review)" in prompt.user
        else:
            assert '"row_id":0' in prompt.user


def test_llm_review_detector_maps_alerts_and_rejects_invalid_rows() -> None:
    df, ref = _base()
    answer = {
        "problem_detected": True,
        "alerts": [
            {"row_id": 1, "column": "latitude", "confidence": 0.9, "reason": "latitude -73.9 is outside NYC latitude bounds", "evidence": "lat=-73.9"},
            {"row_id": 999, "column": "latitude", "confidence": 0.8, "reason": "not in provided rows", "evidence": None},
        ],
        "notes": None,
    }
    client = MockClient(answer)
    det = LLMReviewDetector(client=client, provider="openai", model="mock-model")
    res = det.review("lat_lon_swapped", df, [0, 1, 2], ref, review_scope="test")
    assert res.error is None
    assert client.calls == 1
    assert len(res.alerts) == 1
    a = res.alerts[0]
    assert a.detector == "llm" and a.level == "row" and a.row_ids == [1]
    assert a.problem_type == "lat_lon_swapped" and a.columns == ["latitude"]
    assert res.invalid_row_ids == [999]
    assert res.total_tokens == 145


def test_llm_batch_review_creates_batch_alert_from_problem_detected() -> None:
    df, ref = _base()
    answer = {"problem_detected": True, "alerts": [], "notes": "rename likely"}
    client = MockClient(answer)
    det = LLMReviewDetector(client=client)
    res = det.review("renamed_or_dropped_column", df, [], ref, review_scope="batch")
    assert res.error is None and len(res.alerts) == 1
    a = res.alerts[0]
    assert a.level == "batch" and a.row_ids == [] and a.detector == "llm"


def test_hybrid_routing_and_merge_are_deterministic() -> None:
    df, ref = _base()
    r = [Alert(problem_type="lat_lon_swapped", detector="rule", level="row", row_ids=[1], columns=["latitude"], reason="rule reason", evidence={"expected": "NYC bounds"})]
    s = [Alert(problem_type="lat_lon_swapped", detector="statistical", level="row", row_ids=[1, 2], columns=["latitude"], reason="stat reason", evidence={"threshold": 10})]
    p1 = plan_hybrid("lat_lon_swapped", df, r, s, seed="seed", audit_n=3)
    p2 = plan_hybrid("lat_lon_swapped", df, r, s, seed="seed", audit_n=3)
    assert p1 == p2
    assert p1.ambiguous_row_ids == [2]
    assert len(p1.audit_row_ids) == 3
    assert set(p1.llm_row_ids) == set([2] + p1.audit_row_ids) and 1 not in p1.llm_row_ids
    merged = merge_hybrid_alerts("lat_lon_swapped", r, s, [])
    by_row = {a.row_ids[0]: a for a in merged}
    assert set(by_row) == {1, 2}
    assert by_row[1].detector == "hybrid" and "layers" in by_row[1].evidence
    rep = batch_report("lat_lon_swapped", merged)
    assert rep["n_alerts"] == 2
    # batch-level: LLM only called when rule/stat disagree
    br = [Alert(problem_type="date_format_switch", detector="rule", level="batch", columns=["created_date"], reason="x", evidence={})]
    assert plan_hybrid("date_format_switch", df, br, [], seed="s").llm_required is True
    assert plan_hybrid("date_format_switch", df, br, br, seed="s").llm_required is False


def test_spec_estimate_and_budget_summary_math() -> None:
    df, ref = _base()
    prompt = build_review_prompt("lat_lon_swapped", df, [0, 1], ref)
    spec = RequestSpec("k", "llm_only", "lat_lon_swapped", "injected", 0, [0, 1], "scope", prompt, _spec_estimate(prompt))
    plan = EvalPlan(reference=ref, clean_summary={})
    plan.specs["k"] = spec
    b = budget_summary(plan, max_estimate_tokens=10_000_000)
    assert b["n_calls_planned"] == 1
    assert b["estimated_total_tokens"] == spec.estimated_tokens
    assert b["within_budget_margin"] is True
    assert b["by_scope"]["llm_only"]["calls"] == 1


def test_no_real_client_created_when_mock_supplied() -> None:
    df, ref = _base()
    client = MockClient({"problem_detected": False, "alerts": [], "notes": None})
    det = LLMReviewDetector(client=client, provider=DEFAULT_PROVIDER, model=DEFAULT_MODEL)
    assert det.client is client
