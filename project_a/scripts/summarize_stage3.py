"""Aggregate all Stage 3 / Task 5 artifacts into stage3_summary.{json,md}."""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
RES = ROOT / "project_a/results"
STRUCT = RES / "structured_gpt4o_mini"


def load(path: Path) -> dict[str, Any] | None:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def fmt(x: Any, pct: bool = False, digits: int = 2) -> str:
    if x is None:
        return "n/a"
    if isinstance(x, bool):
        return "yes" if x else "no"
    if pct:
        return f"{x * 100:.1f}%"
    if isinstance(x, float):
        return f"{x:.{digits}f}"
    return str(x)


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    det = load(RES / "stage3_deterministic_metrics.json") or {}
    acc24 = load(STRUCT / "fy2024_25/accuracy_summary.json") or {}
    acc25 = load(STRUCT / "fy2025_26/accuracy_summary.json") or {}
    det24 = load(STRUCT / "fy2024_25/determinism_summary.json") or {}
    det25 = load(STRUCT / "fy2025_26/determinism_summary.json") or {}
    par = load(STRUCT / "parser/parser_summary.json") or {}
    hand_log = load(RES / "task5_hand_coded_migration.json") or {}
    comp_log = load(RES / "task5_llm_compiled_migration.json") or {}
    qt_canary = load(RES / "fy2025_26/task5_query_time_canary.json") or {}
    mutants = load(RES / "task5_silent_failure_canaries.json") or {}
    off24_rows = list(csv.DictReader((ROOT / "project_a/tests/official_calculator_checks.csv").open(encoding="utf-8"))) if (ROOT / "project_a/tests/official_calculator_checks.csv").exists() else []
    off25_rows = list(csv.DictReader((ROOT / "project_a/tests/official_calculator_checks_fy2025_26.csv").open(encoding="utf-8"))) if (ROOT / "project_a/tests/official_calculator_checks_fy2025_26.csv").exists() else []

    # Query-time structured-output results summary
    qt_baseline = {
        "provider": acc24.get("provider"), "model": acc24.get("model"), "prompt_version": acc24.get("prompt_version"),
        "n_calls": acc24.get("n_calls"), "n_valid_json": acc24.get("n_valid_json"), "n_errors": acc24.get("n_errors"),
        "both_exact_rate": acc24.get("both_exact_rate"), "recommendation_exact_rate": acc24.get("recommendation_exact_rate"),
        "old_mae_rupees": acc24.get("old_mae_rupees"), "new_mae_rupees": acc24.get("new_mae_rupees"),
        "latency_s_mean": acc24.get("latency_s_mean"), "latency_s_p50": acc24.get("latency_s_p50"), "latency_s_p95": acc24.get("latency_s_p95"),
        "prompt_tokens_mean": acc24.get("prompt_tokens_mean"), "completion_tokens_mean": acc24.get("completion_tokens_mean"),
        "list_cost_per_1000_requests_usd": acc24.get("list_cost_per_1000_requests_usd"),
        "audit_citation_coverage_mean": acc24.get("audit_citation_coverage_mean"),
        "audit_citation_valid_rate_mean": acc24.get("audit_citation_valid_rate_mean"),
        "audit_key_match_rate_mean": acc24.get("audit_key_match_rate_mean"),
        "audit_full_pass_rate": acc24.get("audit_full_pass_rate"),
        "schema_enforced_calls": acc24.get("schema_enforced_calls"),
    }
    qt_fy25 = {**qt_baseline}
    for k in qt_fy25:
        if k in acc25:
            qt_fy25[k] = acc25[k]

    qt_change = {
        "implementation": "llm_query_time",
        "change": "Added financial-year rule-text selector (FY2024-25 vs FY2025-26) and moved prompts to prompts/project_a/; prompt includes the FY2025-26 rule text for FY2025-26 inputs. Output schema QueryTimeAnswer enforced.",
        "before": {
            "behavior": "Always sent FY2024-25 rule text even for FY2025-26 inputs",
            "canary_cases": qt_canary.get("canary_cases"),
            "silent_failures": qt_canary.get("before_silent_failures"),
        },
        "after": {
            "fy25_full_suite_cases": acc25.get("n_calls"),
            "fy25_both_exact_rate": acc25.get("both_exact_rate"),
            "fy25_recommendation_exact_rate": acc25.get("recommendation_exact_rate"),
            "fy25_schema_enforced_rate": (acc25.get("schema_enforced_calls") or 0) / max(1, acc25.get("n_valid_json") or 1),
            "canary_after_new_exact": qt_canary.get("after_new_exact"),
            "canary_after_cases": qt_canary.get("canary_cases"),
            "canary_after_schema_enforced_all": qt_canary.get("after_schema_enforced_all"),
            "canary_after_wall_seconds": qt_canary.get("after_wall_seconds"),
        },
        "note": "The rule-text update removes the stale-rules silent failure, but the model still returns wrong rupee amounts on the canary (caught by tests). This is why the query-time LLM is not shipped for tax arithmetic.",
    }

    summary = {
        "stage": 3,
        "legal_changes": "Finance Act 2025: new-regime slabs (s.25), s.87A rebate ₹12L/₹60k + marginal relief (s.20); old regime/surcharge/deductions unchanged",
        "test_suite": {"total": det.get("total_cases"), "by_year": det.get("by_year_cases"), "official_checks_baseline": len(off24_rows), "official_checks_fy25": len(off25_rows)},
        "deterministic": det,
        "query_time_structured": {"FY2024-25": qt_baseline, "FY2025-26": qt_fy25, "determinism": {"FY2024-25": det24, "FY2025-26": det25}},
        "parser_structured": par,
        "task5_change_log": {"hand_coded_rules": hand_log, "llm_compiled_rules": comp_log, "llm_query_time": qt_change},
        "silent_failure_canaries": mutants,
    }
    (RES / "stage3_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    lines: list[str] = []
    lines.append("# Stage 3 / Task 5 summary — FY 2025-26 (AY 2026-27)\n")
    lines.append("Finance Act 2025 changes applied: new-regime slabs (s.25) and s.87A rebate ₹12,00,000 / ₹60,000 with marginal relief (s.20). Everything else (old regime, deductions, surcharge, cess, standard deduction) stayed unchanged and is protected by canary tests.\n")
    lines.append("## Test suite and official checks\n")
    lines.append(f"- Structured cases: **{det.get('total_cases')}** total — FY 2024-25: {det.get('by_year_cases', {}).get('FY2024-25')}, FY 2025-26: {det.get('by_year_cases', {}).get('FY2025-26')}")
    lines.append(f"- Official CBDT calculator checks: **{len(off24_rows)}** FY 2024-25 + **{len(off25_rows)}** FY 2025-26 = **{len(off24_rows) + len(off25_rows)}** (all total-tax matches: "
                 f"{sum(1 for r in off24_rows if r['match_total'].lower() == 'true') + sum(1 for r in off25_rows if r['match_total'].lower() == 'true')})\n")
    lines.append("## Deterministic implementations (structured inputs)\n")
    lines.append("| Implementation | Cases exact (all 414) | FY24 exact | FY25 exact | Deterministic 10× | Mean latency | API cost/1,000 | Clause-traceable |")
    lines.append("|---|---|---|---|---|---|---|---|")
    for name, label in (("hand_coded_rules", "Hand-coded rules"), ("llm_compiled_rules", "LLM-compiled rules")):
        e = (det.get("engines") or {}).get(name) or {}
        allm = e.get("all_cases", {})
        lines.append(
            f"| {label} | {fmt(allm.get('exact_full_fields_rate'), pct=True)} ({allm.get('exact_full_fields')}/{allm.get('n_cases')}) "
            f"| {fmt((e.get('FY2024-25') or {}).get('exact_full_fields_rate'), pct=True)} | {fmt((e.get('FY2025-26') or {}).get('exact_full_fields_rate'), pct=True)} "
            f"| {fmt(allm.get('deterministic_full_suite'))} ({allm.get('determinism_repeats')}×, {allm.get('determinism_calls')} calls) "
            f"| {fmt(allm.get('single_request_latency_ms_mean'))} ms | $0 API | {fmt(allm.get('trace_clause_coverage'), pct=True)} |"
        )
    comp = (det.get("engines") or {}).get("llm_compiled_rules", {})
    lines.append(f"\nLLM compile calls: {json.dumps(comp.get('compile_calls', []), ensure_ascii=False)}\n")
    lines.append("## LLM at query time — structured output enforced (OpenAI `gpt-4o-mini`)\n")
    lines.append("| Metric | FY 2024-25 baseline | FY 2025-26 |")
    lines.append("|---|---|---|")
    for label, key, pct_mode in [
        ("Model", "model", False), ("Prompt version", "prompt_version", False),
        ("Calls / valid JSON (schema enforced)", "n_calls", False),
        ("Both regimes rupee-exact", "both_exact_rate", True),
        ("Recommendation exact", "recommendation_exact_rate", True),
        ("Old regime MAE (₹)", "old_mae_rupees", False), ("New regime MAE (₹)", "new_mae_rupees", False),
        ("Latency mean / p50 / p95 (s)", "latency_s_mean", False),
        ("Prompt / completion tokens mean", "prompt_tokens_mean", False),
        ("List cost / 1,000 requests ($)", "list_cost_per_1000_requests_usd", False),
        ("Citation coverage", "audit_citation_coverage_mean", True),
        ("Citation valid-clause rate", "audit_citation_valid_rate_mean", True),
        ("Full audit pass rate", "audit_full_pass_rate", True),
    ]:
        v24 = qt_baseline.get(key); v25 = qt_fy25.get(key)
        if key == "n_calls":
            v24 = f"{qt_baseline.get('n_calls')} / {qt_baseline.get('n_valid_json')}"
            v25 = f"{qt_fy25.get('n_calls')} / {qt_fy25.get('n_valid_json')}"
        elif key == "latency_s_mean":
            v24 = f"{fmt(qt_baseline.get('latency_s_mean'))} / {fmt(qt_baseline.get('latency_s_p50'))} / {fmt(qt_baseline.get('latency_s_p95'))}"
            v25 = f"{fmt(qt_fy25.get('latency_s_mean'))} / {fmt(qt_fy25.get('latency_s_p50'))} / {fmt(qt_fy25.get('latency_s_p95'))}"
        elif key == "prompt_tokens_mean":
            v24 = f"{fmt(qt_baseline.get('prompt_tokens_mean'))} / {fmt(qt_baseline.get('completion_tokens_mean'))}"
            v25 = f"{fmt(qt_fy25.get('prompt_tokens_mean'))} / {fmt(qt_fy25.get('completion_tokens_mean'))}"
        elif pct_mode:
            v24, v25 = fmt(v24, pct=True), fmt(v25, pct=True)
        elif isinstance(v24, float) or isinstance(v25, float):
            v24, v25 = fmt(v24, digits=4 if key == "list_cost_per_1000_requests_usd" else 2), fmt(v25, digits=4 if key == "list_cost_per_1000_requests_usd" else 2)
        lines.append(f"| {label} | {v24} | {v25} |")
    lines.append("\nStructured-output query-time determinism (10 repeats per case, `gpt-4o-mini`):")
    for label, d in (("FY 2024-25", det24), ("FY 2025-26", det25)):
        if d:
            lines.append(f"- {label}: {d.get('n_cases')} cases × {d.get('repeats_per_case')} = {d.get('n_calls')} calls; both totals identical in {fmt(d.get('share_cases_both_totals_deterministic'), pct=True)} of cases; full JSON identical in {fmt(d.get('share_cases_full_output_identical'), pct=True)} of cases.")
    lines.append("\n## Parser + clarification — structured output (OpenAI `gpt-4o-mini`)\n")
    pp = par or {}
    lines.append(f"- Valid responses: {pp.get('n_valid_responses')}/{pp.get('n_cases')}; schema enforced: {pp.get('schema_enforced_calls')}/{pp.get('n_cases')}; model: {pp.get('model')} / {pp.get('provider')}")
    lines.append(f"- Status accuracy: {fmt(pp.get('status_accuracy'), pct=True)}; ready cases fully correct: {pp.get('ready_fully_correct')}/{pp.get('ready_cases')}; ready field accuracy: {fmt(pp.get('ready_field_accuracy'), pct=True)}; cases with false assumptions: {pp.get('false_assumption_cases')}; clarification topic recall: {fmt(pp.get('clarification_topic_recall'), pct=True)}")
    lines.append(f"- Latency mean/p95: {fmt(pp.get('latency_s_mean'))}s / {fmt(pp.get('latency_s_p95'))}s; list cost/1,000 queries: ${fmt(pp.get('list_cost_per_1000_queries_usd'), digits=4)}\n")
    lines.append("## Task 5 change log\n")
    lines.append("| Implementation | Before change | Change applied / time | What broke | Silent failures | Final accuracy |")
    lines.append("|---|---|---|---|---|---|")
    hb = (hand_log.get("before") or {}); hc = (hand_log.get("change") or {}); ha = (hand_log.get("after") or {})
    lines.append(f"| Hand-coded rules | FY25 requests fail loudly: {hb.get('loud_errors')}/{hb.get('canary_attempts')} ValueError; silent: {hb.get('silent_wrong_answers')} | Added 1 config file; apply {hc.get('apply_config_seconds')}s + verify {hc.get('verify_all_cases_seconds')}s | None after config added | {hc.get('silent_failures')} (mutants: {mutants.get('mutants_caught')}/{mutants.get('mutants_tested')} caught) | {fmt(ha.get('accuracy'), pct=True)} ({hc.get('cases_verified')} cases) |")
    cb = (comp_log.get("before") or {}); cc = (comp_log.get("change") or {}); ca = (comp_log.get("after") or {})
    lines.append(f"| LLM-compiled rules | FY25 requests fail loudly: {cb.get('loud_errors')}/{cb.get('canary_attempts')} ValueError; silent: {cb.get('silent_wrong_answers')} | Recompiled rulebook with {cc.get('compile_model')} (schema enforced={cc.get('schema_enforced')}), {cc.get('compile_latency_s')}s, {cc.get('prompt_tokens')}+{cc.get('completion_tokens')} tokens, ${cc.get('compile_one_time_cost_usd_list_price')} list cost; verify {cc.get('verify_all_cases_seconds')}s | No numeric errors in LLM output; review normalized formatting only | {cc.get('silent_failures')} after review | {fmt(ca.get('accuracy'), pct=True)} ({cc.get('cases_verified')} cases) |")
    qb = (qt_change.get("before") or {}); qa = (qt_change.get("after") or {})
    lines.append(f"| LLM at query time (gpt-4o-mini) | {qb.get('silent_failures')}/{qb.get('canary_cases')} canary answers silently wrong (always used FY24 rule text) | Added FY rule-text selector + prompt files; canary after run {qa.get('canary_after_wall_seconds')}s | Stale rule text caused silent wrong answers; after fix canaries still wrong on {qa.get('canary_after_cases', 5) - (qa.get('canary_after_new_exact') or 0)}/{qa.get('canary_after_cases', 5)} due to model arithmetic | {qb.get('silent_failures')} before; canary tests detect model errors after (no false acceptance) | {fmt(qa.get('fy25_both_exact_rate'), pct=True)} both-exact on FY25 suite ({qa.get('fy25_full_suite_cases')} cases) |")
    lines.append("\n*Task 5 canary mutants (hand-coded config): " + ", ".join(mutants.get("mutant_names", [])) + f" — {mutants.get('mutants_caught')}/{mutants.get('mutants_tested')} caught.*\n")
    md = "\n".join(lines) + "\n"
    (RES / "stage3_summary.md").write_text(md, encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
