"""Aggregate Stage 2 baseline measurement artifacts into one summary (JSON + Markdown)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
RES = ROOT / "project_a/results"


def load(path: Path) -> dict[str, Any] | None:
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return None


def fmt(x: Any, pct: bool = False, digits: int = 2) -> str:
    if x is None:
        return "pending"
    if isinstance(x, bool):
        return "yes" if x else "no"
    if pct:
        return f"{x * 100:.1f}%"
    if isinstance(x, float):
        return f"{x:.{digits}f}"
    return str(x)


def main() -> int:
    import sys

    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    det = load(RES / "baseline_deterministic_metrics.json") or {}
    acc = load(RES / "query_time_baseline/accuracy_summary.json") or {}
    dt = load(RES / "query_time_baseline/determinism_summary.json") or {}
    par = load(RES / "parser_baseline/parser_summary.json") or {}
    summary: dict[str, Any] = {"financial_year": "FY2024-25", "deterministic": det, "query_time_accuracy": acc, "query_time_determinism": dt, "parser": par}
    (RES / "stage2_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")

    hc = (det.get("engines") or {}).get("hand_coded_rules")
    cr = (det.get("engines") or {}).get("llm_compiled_rules")
    lines = []
    lines.append("# Stage 2 baseline measurements — FY 2024-25 (AY 2025-26)\n")
    lines.append("All numbers below are generated from raw artifacts in `project_a/results/`. Free-tier actual API spend is $0; list-price costs are shown for comparability.\n")
    lines.append("## Structured test suite (226 cases)\n")
    lines.append("| Implementation | Exact full breakdown | Deterministic 10× | Latency mean / p95 | Cost / 1,000 requests | Clause-traceable |")
    lines.append("|---|---|---|---|---|---|")
    for name, m in (("Hand-coded rules", hc), ("LLM-compiled rules", cr)):
        if not m:
            lines.append(f"| {name} | pending | pending | pending | pending | pending |")
            continue
        lines.append(
            f"| {name} | {fmt(m.get('exact_full_fields_rate'), pct=True)} ({m.get('exact_full_fields')}/{m.get('n_cases')}) "
            f"| {fmt(m.get('deterministic_full_suite'))} ({m.get('determinism_repeats')}× on {m.get('n_cases')} cases) "
            f"| {fmt(m.get('single_request_latency_ms_mean'))} ms / {fmt(m.get('single_request_latency_ms_p95'))} ms "
            f"| $0 API + ~${m.get('compute_cost_per_1000_requests_usd_assumption', 0):.6f} compute "
            f"| {fmt(m.get('trace_clause_coverage'), pct=True)} |"
        )
    if cr and cr.get("compile"):
        c = cr["compile"]
        lines.append(
            f"\nOne-time compile cost (LLM-compiled rules): {c['prompt_tokens']} input + {c['completion_tokens']} output tokens, "
            f"{c['latency_s']:.2f}s, ${c['one_time_cost_usd_list_price']:.6f} list price "
            f"(amortized: ${c['amortized_cost_per_1000_at_1k_requests_usd']:.6f}/1k at 1k requests; "
            f"${c['amortized_cost_per_1000_at_1m_requests_usd']:.8f}/1k at 1M requests).\n"
        )
    lines.append("\n## LLM at query time (gemini-3.5-flash-lite)\n")
    if acc:
        lines.append("| Metric | Value |")
        lines.append("|---|---|")
        for label, key, pct_mode in [
            ("Calls / valid JSON", "n_calls", False), ("Both regimes exact", "both_exact_rate", True),
            ("Both regimes + recommendation exact", "all_exact_rate", True),
            ("Both regimes exact (valid JSON only)", "both_exact_rate_valid_json_only", True),
            ("Recommendation exact", "recommendation_exact_rate", True),
            ("Old regime exact", "old_exact_rate", True), ("New regime exact", "new_exact_rate", True),
            ("Old MAE (₹)", "old_mae_rupees", False), ("New MAE (₹)", "new_mae_rupees", False),
            ("Latency mean / p50 / p95 (s)", "latency_s_mean", False),
            ("Prompt tokens mean", "prompt_tokens_mean", False), ("Completion tokens mean", "completion_tokens_mean", False),
            ("List cost / 1,000 requests ($)", "list_cost_per_1000_requests_usd", False),
            ("Citation coverage", "audit_citation_coverage_mean", True),
            ("Citation valid-clause rate", "audit_citation_valid_rate_mean", True),
            ("Key clause-family match rate", "audit_key_match_rate_mean", True),
            ("Full audit pass rate", "audit_full_pass_rate", True),
        ]:
            v = acc.get(key)
            if key == "latency_s_mean":
                lines.append(f"| {label} | {fmt(acc.get('latency_s_mean'))} / {fmt(acc.get('latency_s_p50'))} / {fmt(acc.get('latency_s_p95'))} |")
            elif key == "n_calls":
                lines.append(f"| {label} | {v} ({acc.get('n_valid_json')} valid, {acc.get('n_errors')} errors) |")
            else:
                lines.append(f"| {label} | {fmt(v, pct=pct_mode)} |")
        lines.append(f"\nAPI errors: {acc.get('n_errors')}/{acc.get('n_calls')} ({fmt(1 - (acc.get('n_valid_json') or 0) / max(1, acc.get('n_calls') or 1), pct=True)}); calls with retry: {acc.get('calls_with_retry')}; mean attempts (valid): {fmt(acc.get('mean_attempts'))}.")
    else:
        lines.append("pending\n")
    lines.append("\n## Determinism — LLM at query time (10 repeats per case)\n")
    if dt:
        lines.append(f"*Model for this phase:* `{dt.get('model')}` (accuracy phase used `{acc.get('model') if acc else 'n/a'}`). " + ("The primary model hit its free-tier daily quota during Stage 2 (500 requests/day), so the determinism phase used Gemini 3.1 Flash-Lite free tier; the model is recorded per artifact and this is disclosed as a limitation." if acc and dt.get('model') != acc.get('model') else "") + "\n")
        lines.append("| Metric | Value |")
        lines.append("|---|---|")
        lines.append(f"| Cases × repeats | {dt.get('n_cases')} × {dt.get('repeats_per_case')} = {dt.get('n_calls')} calls |")
        lines.append(f"| Cases with identical old-regime tax across 10 runs | {fmt(dt.get('share_cases_old_deterministic'), pct=True)} |")
        lines.append(f"| Cases with identical new-regime tax across 10 runs | {fmt(dt.get('share_cases_new_deterministic'), pct=True)} |")
        lines.append(f"| Cases with both totals identical | {fmt(dt.get('share_cases_both_totals_deterministic'), pct=True)} |")
        lines.append(f"| Cases with identical full JSON output | {fmt(dt.get('share_cases_full_output_identical'), pct=True)} |")
        lines.append(f"| Mean full-output modal share | {fmt(dt.get('mean_full_output_mode_share'), pct=True)} |")
    else:
        lines.append("pending\n")
    lines.append("\n## Plain-language parser + clarification (50 descriptions)\n")
    if par:
        lines.append("| Metric | Value |")
        lines.append("|---|---|")
        lines.append(f"| Valid responses | {par.get('n_valid_responses', par.get('n_cases'))}/{par.get('n_cases')} (API errors: {par.get('n_api_errors', 0)}) |")
        lines.append(f"| Status accuracy (overall / valid-only) | {fmt(par.get('status_accuracy'), pct=True)} / {fmt(par.get('status_accuracy_valid_only'), pct=True)} |")
        lines.append(f"| Per-status accuracy | " + "; ".join(f"{k}: {v['correct']}/{v['n']}" for k, v in par.get("per_status", {}).items()) + " |")
        lines.append(f"| Ready cases fully correct | {par.get('ready_fully_correct')}/{par.get('ready_cases')} ({fmt(par.get('ready_fully_correct_rate'), pct=True)}) |")
        lines.append(f"| Ready field accuracy | {fmt(par.get('ready_field_accuracy'), pct=True)} ({par.get('ready_field_hits')}/{par.get('ready_field_total')}) |")
        lines.append(f"| Cases with false assumptions | {par.get('false_assumption_cases')} |")
        lines.append(f"| Clarification topic recall | {fmt(par.get('clarification_topic_recall'), pct=True)} ({par.get('clarification_topic_hits')}/{par.get('clarification_topic_total')}) |")
        lines.append(f"| Cases where ≥1 expected clarification asked | {fmt(par.get('clarification_case_hit_rate'), pct=True)} |")
        lines.append(f"| Latency mean / p95 (s) | {fmt(par.get('latency_s_mean'))} / {fmt(par.get('latency_s_p95'))} |")
        lines.append(f"| Prompt / completion tokens mean | {fmt(par.get('prompt_tokens_mean'))} / {fmt(par.get('completion_tokens_mean'))} |")
        lines.append(f"| List cost / 1,000 queries ($) | {fmt(par.get('list_cost_per_1000_queries_usd'), digits=4)} |")
    else:
        lines.append("pending\n")
    md = "\n".join(lines) + "\n"
    (RES / "stage2_summary.md").write_text(md, encoding="utf-8")
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
