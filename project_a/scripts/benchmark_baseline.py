"""Baseline (FY 2024-25) measurements for the two deterministic implementations.

Measures accuracy, 10x determinism, single-request latency, cost, and traceability for:
  - hand_coded_rules
  - llm_compiled_rules
and records the one-time LLM compile cost for the compiled implementation.
"""

from __future__ import annotations

import json
import math
import statistics
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from common.pricing import estimate_cost_usd  # noqa: E402
from project_a.engine.compiled_runtime import CompiledRulesEngine  # noqa: E402
from project_a.engine.hand_coded import HandCodedEngine  # noqa: E402
from project_a.tests.oracle import EXPECTED_FIELDS  # noqa: E402

OUT_PATH = ROOT / "project_a/results/baseline_deterministic_metrics.json"
CLOUD_USD_PER_VCPU_HOUR = 0.04  # stated assumption for a small cloud vCPU; API cost for rules is $0


def load_cases() -> list[dict[str, Any]]:
    data = json.loads((ROOT / "project_a/tests/test_cases.json").read_text(encoding="utf-8"))
    return [c for c in data["cases"] if c["input"]["financial_year"] == "FY2024-25"]


def p95(values: list[float]) -> float:
    s = sorted(values)
    idx = min(len(s) - 1, max(0, math.ceil(0.95 * len(s)) - 1))
    return s[idx]


def measure_engine(name: str, engine: Any, cases: list[dict[str, Any]], repeats: int = 10) -> dict[str, Any]:
    # Accuracy on one pass
    exact = 0
    total_exact = 0
    recommendation_exact = 0
    trace_steps = 0
    traced_amount_steps = 0
    case_latencies_ms: list[float] = []
    for case in cases:
        t0 = time.perf_counter()
        result = engine.calculate(case["input"])
        case_latencies_ms.append((time.perf_counter() - t0) * 1000.0)
        exp = case["expected"]
        fields_ok = all(
            getattr(result.old_regime, f) == exp["old"][f] and getattr(result.new_regime, f) == exp["new"][f]
            for f in EXPECTED_FIELDS
        )
        if fields_ok:
            exact += 1
        if (result.old_regime.total_tax_liability == exp["old"]["total_tax_liability"] and
                result.new_regime.total_tax_liability == exp["new"]["total_tax_liability"]):
            total_exact += 1
        if result.recommended_regime == exp["recommended_regime"] and result.savings == exp["savings"]:
            recommendation_exact += 1
        for reg in (result.old_regime, result.new_regime):
            for step in reg.trace:
                trace_steps += 1
                if step.amount is not None:
                    traced_amount_steps += 1
                    assert step.clause_id and step.clause_id.strip()
    # Determinism: repeat full suite `repeats` times and compare full dumps.
    det_start = time.perf_counter()
    deterministic_all = True
    first_dump = None
    for rep in range(repeats):
        dumps = [engine.calculate(c["input"]).model_dump() for c in cases]
        if first_dump is None:
            first_dump = dumps
        elif dumps != first_dump:
            deterministic_all = False
    det_elapsed = time.perf_counter() - det_start
    det_calls = repeats * len(cases)

    mean_ms = statistics.mean(case_latencies_ms)
    p50_ms = statistics.median(case_latencies_ms)
    p95_ms = p95(case_latencies_ms)
    # Cost estimate: API $0; compute at CLOUD_USD_PER_VCPU_HOUR for 1 CPU (conservative, single-threaded).
    cost_per_1000_api = 0.0
    cost_per_1000_compute = (mean_ms / 1000.0) * 1000.0 / 3600.0 * CLOUD_USD_PER_VCPU_HOUR
    return {
        "engine": name,
        "n_cases": len(cases),
        "exact_full_fields": exact,
        "exact_full_fields_rate": exact / len(cases),
        "exact_total_tax_old_and_new": total_exact,
        "exact_total_tax_rate": total_exact / len(cases),
        "recommendation_and_savings_exact_rate": recommendation_exact / len(cases),
        "determinism_repeats": repeats,
        "determinism_calls": det_calls,
        "deterministic_full_suite": deterministic_all,
        "determinism_elapsed_s": round(det_elapsed, 4),
        "determinism_throughput_cases_per_s": det_calls / det_elapsed if det_elapsed else None,
        "single_request_latency_ms_mean": mean_ms,
        "single_request_latency_ms_p50": p50_ms,
        "single_request_latency_ms_p95": p95_ms,
        "trace_steps_total": trace_steps,
        "trace_amount_steps_with_clause": traced_amount_steps,
        "trace_clause_coverage": traced_amount_steps / trace_steps if trace_steps else 1.0,
        "api_cost_per_1000_requests_usd": cost_per_1000_api,
        "compute_cost_per_1000_requests_usd_assumption": cost_per_1000_compute,
        "cloud_assumption_usd_per_vcpu_hour": CLOUD_USD_PER_VCPU_HOUR,
        "auditability": "100% of rupee lines carry a clause_id; trace generated for every result",
    }


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    cases = load_cases()
    hand = HandCodedEngine()
    compiled = CompiledRulesEngine()
    hand_metrics = measure_engine("hand_coded_rules", hand, cases)
    compiled_metrics = measure_engine("llm_compiled_rules", compiled, cases)

    # Compile cost from saved metadata
    meta_path = ROOT / "project_a/compiled/fy2024_25_llm_compile_call_metadata.json"
    compile_meta = json.loads(meta_path.read_text(encoding="utf-8"))
    model = compile_meta["model"]
    compile_cost = estimate_cost_usd(model, compile_meta["prompt_tokens"], compile_meta["completion_tokens"])
    compiled_metrics["compile"] = {
        "model": model,
        "prompt_tokens": compile_meta["prompt_tokens"],
        "completion_tokens": compile_meta["completion_tokens"],
        "latency_s": compile_meta["latency_s"],
        "attempts": compile_meta["attempts"],
        "one_time_cost_usd_list_price": compile_cost,
        "amortized_cost_per_1000_at_1k_requests_usd": compile_cost,
        "amortized_cost_per_1000_at_100k_requests_usd": compile_cost / 100.0,
        "amortized_cost_per_1000_at_1m_requests_usd": compile_cost / 1000.0,
    }
    out = {
        "financial_year": "FY2024-25",
        "n_cases": len(cases),
        "engines": {"hand_coded_rules": hand_metrics, "llm_compiled_rules": compiled_metrics},
    }
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
