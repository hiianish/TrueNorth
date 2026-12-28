"""Stage 3 deterministic measurements: hand-coded vs LLM-compiled rules across all 414 cases."""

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

OUT = ROOT / "project_a/results/stage3_deterministic_metrics.json"
CLOUD_USD_PER_VCPU_HOUR = 0.04


def load_cases() -> list[dict[str, Any]]:
    return json.loads((ROOT / "project_a/tests/test_cases.json").read_text(encoding="utf-8"))["cases"]


def p95(values: list[float]) -> float:
    s = sorted(values)
    idx = min(len(s) - 1, max(0, math.ceil(0.95 * len(s)) - 1))
    return s[idx]


def measure(name: str, engine: Any, cases: list[dict[str, Any]], repeats: int = 10) -> dict[str, Any]:
    exact = 0
    lat_ms: list[float] = []
    trace_steps = 0
    for case in cases:
        t0 = time.perf_counter()
        r = engine.calculate(case["input"])
        lat_ms.append((time.perf_counter() - t0) * 1000.0)
        exp = case["expected"]
        ok = all(getattr(r.old_regime, f) == exp["old"][f] and getattr(r.new_regime, f) == exp["new"][f] for f in EXPECTED_FIELDS)
        ok = ok and r.recommended_regime == exp["recommended_regime"] and r.savings == exp["savings"]
        exact += int(ok)
        for reg in (r.old_regime, r.new_regime):
            for step in reg.trace:
                if step.amount is not None:
                    assert step.clause_id and step.clause_id.strip()
                    trace_steps += 1
    deterministic = True
    first = None
    t0 = time.perf_counter()
    for _ in range(repeats):
        dumps = [engine.calculate(c["input"]).model_dump() for c in cases]
        if first is None:
            first = dumps
        elif dumps != first:
            deterministic = False
    det_elapsed = time.perf_counter() - t0
    mean_ms = statistics.mean(lat_ms)
    return {
        "engine": name,
        "n_cases": len(cases),
        "exact_full_fields": exact,
        "exact_full_fields_rate": exact / len(cases),
        "determinism_repeats": repeats,
        "deterministic_full_suite": deterministic,
        "determinism_calls": repeats * len(cases),
        "determinism_elapsed_s": round(det_elapsed, 4),
        "single_request_latency_ms_mean": mean_ms,
        "single_request_latency_ms_p50": statistics.median(lat_ms),
        "single_request_latency_ms_p95": p95(lat_ms),
        "trace_amount_steps_with_clause": trace_steps,
        "trace_clause_coverage": 1.0,
        "api_cost_per_1000_requests_usd": 0.0,
        "compute_cost_per_1000_requests_usd_assumption": (mean_ms / 1000.0) * 1000.0 / 3600.0 * CLOUD_USD_PER_VCPU_HOUR,
        "cloud_assumption_usd_per_vcpu_hour": CLOUD_USD_PER_VCPU_HOUR,
    }


def main() -> int:
    cases = load_cases()
    by_fy = {fy: [c for c in cases if c["input"]["financial_year"] == fy] for fy in ("FY2024-25", "FY2025-26")}
    hand = HandCodedEngine()
    compiled = CompiledRulesEngine()
    out: dict[str, Any] = {"total_cases": len(cases), "by_year_cases": {k: len(v) for k, v in by_fy.items()}, "engines": {}}
    for name, engine in (("hand_coded_rules", hand), ("llm_compiled_rules", compiled)):
        out["engines"][name] = {
            "all_cases": measure(name, engine, cases),
            "FY2024-25": measure(name, engine, by_fy["FY2024-25"]),
            "FY2025-26": measure(name, engine, by_fy["FY2025-26"]),
        }
    # Compile costs (FY24 Gemini + FY25 OpenAI) from saved metadata.
    compile_meta = [
        ("FY2024-25", ROOT / "project_a/compiled/fy2024_25_llm_compile_call_metadata.json"),
        ("FY2025-26", ROOT / "project_a/compiled/fy2025_26_llm_compile_call_metadata.json"),
    ]
    compiles = []
    for fy, path in compile_meta:
        m = json.loads(path.read_text(encoding="utf-8"))
        cost = estimate_cost_usd(m["model"], m["prompt_tokens"], m["completion_tokens"])
        compiles.append({
            "financial_year": fy,
            "provider": m.get("provider"),
            "model": m["model"],
            "prompt_tokens": m["prompt_tokens"],
            "completion_tokens": m["completion_tokens"],
            "latency_s": m["latency_s"],
            "attempts": m["attempts"],
            "schema_enforced": m.get("schema_enforced", False),
            "one_time_cost_usd_list_price": cost,
        })
    out["engines"]["llm_compiled_rules"]["compile_calls"] = compiles
    out["engines"]["llm_compiled_rules"]["total_one_time_compile_cost_usd_list_price"] = sum(c["one_time_cost_usd_list_price"] for c in compiles)
    OUT.write_text(json.dumps(out, indent=2), encoding="utf-8")
    for name, data in out["engines"].items():
        print(name, "all:", data["all_cases"]["exact_full_fields"], "/", data["all_cases"]["n_cases"],
              "det10x:", data["all_cases"]["deterministic_full_suite"],
              "mean_ms:", round(data["all_cases"]["single_request_latency_ms_mean"], 3),
              "trace:", data["all_cases"]["trace_clause_coverage"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
