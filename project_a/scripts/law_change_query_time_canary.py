"""Law-change canary for the query-time LLM: demonstrate silent failure before the rule-text change and pass after.

Before the change, the query-time prompt always contained the FY 2024-25 rule text even for an
FY 2025-26 input -> no exception, but wrong tax (silent failure). After adding the financial-year
rule-text selector, the same FY 2025-26 inputs use the FY 2025-26 rule text.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from common.llm_client import LLMClient  # noqa: E402
from project_a.llm_query_time.engine import QueryTimeLLMEngine, rule_text_for  # noqa: E402

OUT = ROOT / "project_a/results/fy2025_26/law_change_query_time_canary.json"
CANARY_IDS = [
    "rebate_new_FY2025-26_1201000",
    "rebate_new_FY2025-26_1250000",
    "rebate_new_FY2025-26_1270000",
    "rebate_new_FY2025-26_1300000",
    "new_slab_FY2025-26_1200000_+0",
]


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    cases = {c["id"]: c for c in json.loads((ROOT / "project_a/tests/test_cases.json").read_text(encoding="utf-8"))["cases"]}
    missing = [cid for cid in CANARY_IDS if cid not in cases]
    if missing:
        raise RuntimeError(f"canary ids missing: {missing}")
    provider = "openai"
    model = "gpt-4o-mini"
    client = LLMClient(provider=provider, model=model, temperature=0.0, max_output_tokens=2048, max_attempts=4)
    engine = QueryTimeLLMEngine(client=client)
    fy24_rules = rule_text_for("FY2024-25")
    records = []
    t_after = 0.0
    for cid in CANARY_IDS:
        case = cases[cid]
        exp = case["expected"]
        # BEFORE: simulate the old implementation that always used FY 2024-25 rule text.
        r_before = engine.calculate_raw(case["input"], rule_text=fy24_rules)
        pred_b = r_before.parsed or {}
        new_b = (pred_b.get("new") or {}).get("total_tax_liability")
        silent_b = r_before.parsed is not None and new_b != exp["new"]["total_tax_liability"]
        # AFTER: current implementation selects the FY 2025-26 rule text from the input year.
        t0 = time.perf_counter()
        r_after = engine.calculate_raw(case["input"])
        t_after += time.perf_counter() - t0
        pred_a = r_after.parsed or {}
        new_a = (pred_a.get("new") or {}).get("total_tax_liability")
        records.append(
            {
                "case_id": cid,
                "gross_salary": case["input"]["gross_salary"],
                "expected_fy25_new_total": exp["new"]["total_tax_liability"],
                "expected_fy25_old_total": exp["old"]["total_tax_liability"],
                "before_rule_text": "FY2024-25",
                "before_ok": r_before.parsed is not None,
                "before_new_total": new_b,
                "before_old_total": ((pred_b.get("old") or {}).get("total_tax_liability")),
                "before_silent_failure": silent_b,
                "after_rule_text": "FY2025-26",
                "after_ok": r_after.parsed is not None,
                "after_new_total": new_a,
                "after_old_total": ((pred_a.get("old") or {}).get("total_tax_liability")),
                "after_new_exact": new_a == exp["new"]["total_tax_liability"],
                "after_old_exact": ((pred_a.get("old") or {}).get("total_tax_liability")) == exp["old"]["total_tax_liability"],
                "after_schema_enforced": r_after.schema_enforced,
                "before_tokens": [r_before.prompt_tokens, r_before.completion_tokens],
                "after_tokens": [r_after.prompt_tokens, r_after.completion_tokens],
                "after_latency_s": r_after.latency_s,
                "before_attempts": r_before.attempts,
                "after_attempts": r_after.attempts,
            }
        )
        print(
            f"{cid}: expected new={exp['new']['total_tax_liability']} | before(FY24 rules) new={new_b} silent_fail={silent_b} | "
            f"after(FY25 rules) new={new_a} exact={new_a == exp['new']['total_tax_liability']} schema={r_after.schema_enforced}",
            flush=True,
        )
    summary = {
        "task": "FY 2025-26 query-time LLM rule-text change canary",
        "provider": provider,
        "model": model,
        "prompt_version": engine.prompt_version,
        "canary_cases": len(records),
        "before_rule_text": "FY2024-25",
        "before_silent_failures": sum(1 for r in records if r["before_silent_failure"]),
        "after_new_exact": sum(1 for r in records if r["after_new_exact"]),
        "after_old_exact": sum(1 for r in records if r["after_old_exact"]),
        "after_schema_enforced_all": all(r["after_schema_enforced"] for r in records),
        "after_wall_seconds": round(t_after, 3),
        "records": records,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "records"}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
