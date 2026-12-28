"""Benchmark Implementation B (LLM at query time) on baseline FY 2024-25 cases.

Phases:
  accuracy    - 1 call per test case (226 cases)
  determinism - 10 repeats on a pre-registered stratified subset of 30 cases
  all         - both

Writes raw predictions (JSONL) and summary metrics (JSON) for RESULTS_A.md.
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from common.llm_client import LLMClient, LLMError  # noqa: E402
from common.pricing import MODEL_PRICING, estimate_cost_usd  # noqa: E402
from project_a.llm_query_time.engine import PROMPT_VERSION, QueryTimeLLMEngine, RULE_TEXT_PATH  # noqa: E402

HERE = Path(__file__).resolve().parent
RESULTS_DIR = ROOT / "project_a/results/structured_gpt4o_mini/fy2024_25"

CORE_LINES = [
    "hra_exemption", "standard_deduction", "home_loan_interest_deduction", "chapter_via_total",
    "total_income", "income_tax_before_rebate", "rebate_87a", "income_tax_after_rebate",
    "surcharge", "cess", "total_tax_liability",
]

CITATION_KEYWORDS = {
    "hra_exemption": ["10(13A)", "2A", "115BAC(2)"],
    "standard_deduction": ["16(ia)"],
    "home_loan_interest_deduction": ["24(b)", "115BAC(2)"],
    "chapter_via_total": ["80C", "80CCD", "80D", "115BAC(2)"],
    "total_income": ["115BAC", "s37", "80C", "80CCD", "80D", "16(ia)", "24(b)", "87A", "FirstSchedule"],
    "income_tax_before_rebate": ["115BAC", "s37", "FirstSchedule"],
    "rebate_87a": ["87A"],
    "income_tax_after_rebate": ["87A"],
    "surcharge": ["Surcharge", "s115BAC", "115BAC"],
    "cess": ["s2(11)", "cess"],
    "total_tax_liability": ["87A", "Surcharge", "s2(11)", "display-rounding"],
}

# Pre-registered stratified subset for 10x determinism repeats. Nine named cases exist in the
# deduplicated baseline suite (90 LLM calls); kept small because Gemini free-tier daily quota is
# 500 requests/model/day and latency/retry rates make 30x10 impractical within the 2-day window.
DETERMINISM_SUBSET = [
    "compare_00",
    "rebate_new_FY2024-25_710000",
    "rebate_old_FY2024-25_below60_500000",
    "hra_00_rent_term_binds",
    "ded_80d_parents_senior_50001",
    "surcharge_new_FY2024-25_5000000_+1",
    "official_anchor_new_FY2024-25_1234567",
    "old_slab_FY2024-25_senior60to79_500000_+0",
    "new_slab_FY2024-25_1500000_+1",
    "ded_80c_FY2024-25_150000",
]
DETERMINISM_SUBSET_FY25 = [
    "rebate_new_FY2025-26_1201000",
    "rebate_new_FY2025-26_1250000",
    "rebate_new_FY2025-26_1300000",
    "new_slab_FY2025-26_1200000_+0",
    "new_slab_FY2025-26_1600000_+0",
    "surcharge_new_FY2025-26_5000000_+1",
    "surcharge_old_FY2025-26_5000000_+1",
    "official_anchor_old_FY2025-26_1500000",
    "hra_fy25_00",
    "ded_80c_FY2025-26_150000",
]


def determinism_subset(financial_year: str) -> list[str]:
    return DETERMINISM_SUBSET_FY25 if financial_year == "FY2025-26" else DETERMINISM_SUBSET


def load_cases(financial_year: str = "FY2024-25") -> list[dict[str, Any]]:
    data = json.loads((ROOT / "project_a/tests/test_cases.json").read_text(encoding="utf-8"))
    return [c for c in data["cases"] if c["input"]["financial_year"] == financial_year]


def allowed_clause_ids() -> set[str]:
    import re

    text = RULE_TEXT_PATH.read_text(encoding="utf-8")
    ids: set[str] = set()
    for m in re.finditer(r"\[CLAUSE:\s*([^\]]+)\]", text):
        for part in re.split(r"[;|]", m.group(1)):
            ids.add(part.strip())
    return ids


def call_one(case: dict[str, Any], model: str | None, phase: str, repeat: int | None = None, provider: str = "gemini") -> dict[str, Any]:
    client = LLMClient(provider=provider, model=model, temperature=0.0, max_output_tokens=2048, max_attempts=6)
    engine = QueryTimeLLMEngine(client=client)
    t0 = time.perf_counter()
    record: dict[str, Any] = {
        "case_id": case["id"],
        "phase": phase,
        "repeat": repeat,
        "provider": provider,
        "model": engine.model,
        "started_at": time.time(),
    }
    try:
        resp = engine.calculate_raw(case["input"])
        record.update(
            {
                "ok": isinstance(resp.parsed, dict),
                "provider": resp.provider,
                "model": resp.model,
                "schema_enforced": resp.schema_enforced,
                "schema_name": resp.schema_name,
                "latency_s": resp.latency_s,
                "wall_s": round(time.perf_counter() - t0, 4),
                "prompt_tokens": resp.prompt_tokens,
                "completion_tokens": resp.completion_tokens,
                "total_tokens": resp.total_tokens,
                "attempts": resp.attempts,
                "finish_reason": resp.finish_reason,
                "raw_text": resp.text,
                "prediction": resp.parsed if isinstance(resp.parsed, dict) else None,
                "error": None if isinstance(resp.parsed, dict) else "non-object or invalid JSON",
            }
        )
    except Exception as exc:
        record.update(
            {
                "ok": False,
                "provider": provider,
                "model": model or "unknown",
                "schema_enforced": False,
                "schema_name": None,
                "latency_s": None,
                "wall_s": round(time.perf_counter() - t0, 4),
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "total_tokens": 0,
                "attempts": None,
                "finish_reason": None,
                "raw_text": None,
                "prediction": None,
                "error": f"{type(exc).__name__}: {exc}",
            }
        )
    return record


def score_prediction(case: dict[str, Any], pred: dict[str, Any] | None, allowed_ids: set[str]) -> dict[str, Any]:
    exp = case["expected"]
    out: dict[str, Any] = {"case_id": case["id"], "expected_old": exp["old"]["total_tax_liability"], "expected_new": exp["new"]["total_tax_liability"], "expected_recommended": exp["recommended_regime"]}
    if not isinstance(pred, dict):
        out.update({"valid": False, "old_exact": False, "new_exact": False, "both_exact": False, "recommendation_exact": False, "audit_complete": False})
        return out
    try:
        old = pred.get("old") or {}
        new = pred.get("new") or {}
        got_old = int(old.get("total_tax_liability"))
        got_new = int(new.get("total_tax_liability"))
        got_rec = pred.get("recommended_regime")
    except Exception:
        out.update({"valid": False, "old_exact": False, "new_exact": False, "both_exact": False, "recommendation_exact": False, "audit_complete": False})
        return out
    old_exact = got_old == exp["old"]["total_tax_liability"]
    new_exact = got_new == exp["new"]["total_tax_liability"]
    rec_exact = got_rec == exp["recommended_regime"]
    # auditability
    total_lines = 0
    cited = 0
    valid_cited = 0
    key_ok = 0
    key_total = 0
    for regime_name, reg in (("old", old), ("new", new)):
        cits = reg.get("citations") if isinstance(reg, dict) else None
        if not isinstance(cits, dict):
            cits = {}
        for line in CORE_LINES:
            total_lines += 1
            citation = str(cits.get(line, "") or "").strip()
            if citation:
                cited += 1
                parts = [p.strip() for p in citation.replace("|", ";").split(";") if p.strip()]
                if any(p in allowed_ids for p in parts):
                    valid_cited += 1
                if any(k.lower() in citation.lower() for k in CITATION_KEYWORDS[line]):
                    key_ok += 1
            if line in CITATION_KEYWORDS:
                key_total += 1
    out.update(
        {
            "valid": True,
            "got_old": got_old,
            "got_new": got_new,
            "got_recommended": got_rec,
            "old_abs_error": abs(got_old - exp["old"]["total_tax_liability"]),
            "new_abs_error": abs(got_new - exp["new"]["total_tax_liability"]),
            "old_exact": old_exact,
            "new_exact": new_exact,
            "both_exact": old_exact and new_exact,
            "recommendation_exact": rec_exact,
            "all_exact": old_exact and new_exact and rec_exact,
            "citation_coverage": cited / total_lines if total_lines else 0.0,
            "citation_valid_rate": valid_cited / total_lines if total_lines else 0.0,
            "citation_key_match_rate": key_ok / key_total if key_total else 0.0,
            "audit_complete": (cited == total_lines and valid_cited == total_lines and key_ok == key_total),
        }
    )
    return out


def summarize(records: list[dict[str, Any]], cases_by_id: dict[str, dict[str, Any]], phase: str) -> dict[str, Any]:
    allowed_ids = allowed_clause_ids()
    scored = [score_prediction(cases_by_id[r["case_id"]], r.get("prediction"), allowed_ids) for r in records]
    valid_records = [r for r in records if r.get("ok")]
    n = len(records)
    pricing = MODEL_PRICING.get(records[0]["model"] if records else "", {})
    total_prompt = sum(r.get("prompt_tokens", 0) or 0 for r in records)
    total_completion = sum(r.get("completion_tokens", 0) or 0 for r in records)
    total_cost = sum(estimate_cost_usd(r.get("model", ""), r.get("prompt_tokens", 0) or 0, r.get("completion_tokens", 0) or 0) for r in records)
    latencies = sorted(r["latency_s"] for r in records if r.get("latency_s") is not None)

    def pct(values: list[float]) -> float | None:
        if not values:
            return None
        s = sorted(values)
        idx = min(len(s) - 1, max(0, math.ceil(0.95 * len(s)) - 1))
        return s[idx]

    valid_scored = [s for s, r in zip(scored, records) if r.get("ok")]
    summary: dict[str, Any] = {
        "phase": phase,
        "model": next((r.get("model") for r in records if r.get("model")), None),
        "provider": next((r.get("provider") for r in records if r.get("provider")), None),
        "prompt_version": PROMPT_VERSION,
        "schema_enforced_calls": sum(1 for r in valid_records if r.get("schema_enforced")),
        "schema_name": next((r.get("schema_name") for r in valid_records if r.get("schema_name")), None),
        "n_calls": n,
        "n_valid_json": len(valid_records),
        "n_errors": n - len(valid_records),
        "both_exact_rate_valid_json_only": statistics.mean([1.0 if s["both_exact"] else 0.0 for s in valid_scored]) if valid_scored else None,
        "all_exact_rate_valid_json_only": statistics.mean([1.0 if s.get("all_exact") else 0.0 for s in valid_scored]) if valid_scored else None,
        "mean_attempts": statistics.mean([r["attempts"] for r in valid_records]) if valid_records else None,
        "calls_with_retry": sum(1 for r in valid_records if (r.get("attempts") or 1) > 1),
        "api_error_rate": (n - len(valid_records)) / n if n else None,
        "old_exact_rate": statistics.mean([1.0 if s["old_exact"] else 0.0 for s in scored]) if scored else None,
        "new_exact_rate": statistics.mean([1.0 if s["new_exact"] else 0.0 for s in scored]) if scored else None,
        "both_exact_rate": statistics.mean([1.0 if s["both_exact"] else 0.0 for s in scored]) if scored else None,
        "recommendation_exact_rate": statistics.mean([1.0 if s["recommendation_exact"] else 0.0 for s in scored]) if scored else None,
        "all_exact_rate": statistics.mean([1.0 if s.get("all_exact") else 0.0 for s in scored]) if scored else None,
        "old_mae_rupees": statistics.mean([s["old_abs_error"] for s in scored if "old_abs_error" in s]) if any("old_abs_error" in s for s in scored) else None,
        "new_mae_rupees": statistics.mean([s["new_abs_error"] for s in scored if "new_abs_error" in s]) if any("new_abs_error" in s for s in scored) else None,
        "latency_s_mean": statistics.mean(latencies) if latencies else None,
        "latency_s_p50": statistics.median(latencies) if latencies else None,
        "latency_s_p95": pct(latencies),
        "prompt_tokens_mean": total_prompt / n if n else 0,
        "completion_tokens_mean": total_completion / n if n else 0,
        "list_cost_total_usd": total_cost,
        "list_cost_per_1000_requests_usd": (total_cost / n * 1000.0) if n else 0.0,
        "actual_free_tier_cost_usd": 0.0,
        "pricing": pricing,
        "audit_citation_coverage_mean": statistics.mean([s.get("citation_coverage", 0.0) for s in scored]) if scored else None,
        "audit_citation_valid_rate_mean": statistics.mean([s.get("citation_valid_rate", 0.0) for s in scored]) if scored else None,
        "audit_key_match_rate_mean": statistics.mean([s.get("citation_key_match_rate", 0.0) for s in scored]) if scored else None,
        "audit_full_pass_rate": statistics.mean([1.0 if s.get("audit_complete") else 0.0 for s in scored]) if scored else None,
        "scored": scored,
    }
    return summary


def run_phase_accuracy(cases: list[dict[str, Any]], outdir: Path, model: str | None, concurrency: int, limit: int | None = None, fresh: bool = False, provider: str = "gemini") -> list[dict[str, Any]]:
    selected = cases[:limit] if limit else cases
    jsonl_path = outdir / "accuracy_predictions.jsonl"
    jsonl_path.parent.mkdir(parents=True, exist_ok=True)
    records_by_id: dict[str, dict[str, Any]] = {}
    if jsonl_path.exists() and not fresh:
        for line in jsonl_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except Exception:
                continue
            if rec.get("ok"):
                records_by_id[rec["case_id"]] = rec
    to_run = [c for c in selected if c["id"] not in records_by_id]
    print(f"[accuracy] resuming: {len(records_by_id)} ok already saved, {len(to_run)} to run", flush=True)
    lock = threading.Lock()
    completed = 0
    t0 = time.perf_counter()
    failed_recent: dict[str, dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=concurrency) as ex:
        futures = {ex.submit(call_one, c, model, "accuracy", None, provider): c for c in to_run}
        with jsonl_path.open("a" if not fresh else "w", encoding="utf-8") as fh:
            for fut in as_completed(futures):
                rec = fut.result()
                with lock:
                    completed += 1
                    if rec.get("ok"):
                        records_by_id[rec["case_id"]] = rec
                        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    else:
                        failed_recent[rec["case_id"]] = rec
                        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    fh.flush()
                    if completed % 5 == 0 or completed == len(to_run):
                        print(f"[accuracy] {len(records_by_id)}/{len(selected)} ok (run {completed}/{len(to_run)}) elapsed={time.perf_counter()-t0:.0f}s last={rec['case_id']} ok={rec['ok']} attempts={rec.get('attempts')}", flush=True)
    # Include failed attempts for selected cases that never succeeded
    records = []
    for c in selected:
        if c["id"] in records_by_id:
            records.append(records_by_id[c["id"]])
        elif c["id"] in failed_recent:
            records.append(failed_recent[c["id"]])
    cases_by_id = {c["id"]: c for c in selected}
    summary = summarize(records, cases_by_id, "accuracy")
    (outdir / "accuracy_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(
        f"[accuracy] done n={summary['n_calls']} valid={summary['n_valid_json']} both_exact={summary['both_exact_rate']} "
        f"rec={summary['recommendation_exact_rate']} cost/1k=${summary['list_cost_per_1000_requests_usd']:.4f} "
        f"p50={summary['latency_s_p50']} p95={summary['latency_s_p95']}",
        flush=True,
    )
    return records


def run_phase_determinism(cases: list[dict[str, Any]], outdir: Path, model: str | None, concurrency: int, repeats: int = 10, limit: int | None = None, fresh: bool = False, provider: str = "gemini") -> list[dict[str, Any]]:
    cases_by_id = {c["id"]: c for c in cases}
    fy = cases[0]["input"]["financial_year"] if cases else "FY2024-25"
    subset_ids = [cid for cid in determinism_subset(fy) if cid in cases_by_id]
    if limit:
        subset_ids = subset_ids[:limit]
    if len(subset_ids) < 5:
        # Fall back to first 10 cases if named IDs are missing after dedup; keep deterministic order.
        subset_ids = [c["id"] for c in cases[:10]]
    jsonl_path = outdir / "determinism_predictions.jsonl"
    jsonl_path.parent.mkdir(parents=True, exist_ok=True)
    existing: dict[tuple[str, int], dict[str, Any]] = {}
    if jsonl_path.exists() and not fresh:
        for line in jsonl_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except Exception:
                continue
            key = (rec["case_id"], int(rec.get("repeat") if rec.get("repeat") is not None else -1))
            if rec.get("ok"):
                existing[key] = rec
    tasks = [(cases_by_id[cid], rep) for cid in subset_ids for rep in range(repeats) if (cid, rep) not in existing]
    print(f"[determinism] resuming: {len(existing)} ok already saved, {len(tasks)} of {len(subset_ids)*repeats} to run", flush=True)
    records: list[dict[str, Any]] = list(existing.values())
    failed: dict[tuple[str, int], dict[str, Any]] = {}
    completed = 0
    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=concurrency) as ex:
        futures = [ex.submit(call_one, case, model, "determinism", rep, provider) for case, rep in tasks]
        with jsonl_path.open("a" if (jsonl_path.exists() and not fresh) else "w", encoding="utf-8") as fh:
            for fut in as_completed(futures):
                rec = fut.result()
                completed += 1
                key = (rec["case_id"], int(rec.get("repeat") if rec.get("repeat") is not None else -1))
                if rec.get("ok"):
                    existing[key] = rec
                    records.append(rec)
                else:
                    failed[key] = rec
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
                fh.flush()
                if completed % 10 == 0 or completed == len(tasks):
                    print(f"[determinism] {completed}/{len(tasks)} run, {len(existing)}/{len(subset_ids)*repeats} ok elapsed={time.perf_counter()-t0:.0f}s", flush=True)
    for key, rec in failed.items():
        if key not in existing:
            records.append(rec)
    summary = summarize_determinism(records, subset_ids, cases_by_id, repeats, model)
    (outdir / "determinism_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(
        f"[determinism] cases={summary['n_cases']} calls={summary['n_calls']} "
        f"old_det={summary['share_cases_old_deterministic']:.2f} new_det={summary['share_cases_new_deterministic']:.2f} "
        f"full_identical={summary['share_cases_full_output_identical']:.2f}",
        flush=True,
    )
    return records


def summarize_determinism(records: list[dict[str, Any]], subset_ids: list[str], cases_by_id: dict[str, dict[str, Any]], repeats: int, model: str | None) -> dict[str, Any]:
    from collections import Counter

    def mode_share(vals):
        vals = [v for v in vals if v is not None]
        if not vals:
            return 0.0, 0
        c = Counter(vals)
        return c.most_common(1)[0][1] / len(vals), len(c)

    per_case: dict[str, dict[str, Any]] = {}
    for cid in subset_ids:
        recs = [r for r in records if r["case_id"] == cid]
        case = cases_by_id[cid]
        olds, news, recs_rec, fulls = [], [], [], []
        for r in recs:
            p = r.get("prediction") or {}
            try:
                olds.append(int((p.get("old") or {}).get("total_tax_liability")))
                news.append(int((p.get("new") or {}).get("total_tax_liability")))
                recs_rec.append(p.get("recommended_regime"))
                fulls.append(json.dumps(p, sort_keys=True))
            except Exception:
                olds.append(None); news.append(None); recs_rec.append(None); fulls.append(None)
        old_share, old_distinct = mode_share(olds)
        new_share, new_distinct = mode_share(news)
        rec_share, rec_distinct = mode_share(recs_rec)
        full_share, full_distinct = mode_share(fulls)
        per_case[cid] = {
            "repeats": len(recs),
            "valid": sum(1 for r in recs if r.get("ok")),
            "old_values": olds, "new_values": news, "recommended_values": recs_rec,
            "old_mode_share": old_share, "new_mode_share": new_share, "rec_mode_share": rec_share,
            "full_output_mode_share": full_share,
            "old_distinct": old_distinct, "new_distinct": new_distinct, "rec_distinct": rec_distinct,
            "full_distinct": full_distinct,
            "expected_old": case["expected"]["old"]["total_tax_liability"],
            "expected_new": case["expected"]["new"]["total_tax_liability"],
        }
    return {
        "phase": "determinism",
        "repeats_per_case": repeats,
        "n_cases": len(subset_ids),
        "n_calls": len(records),
        "n_valid_calls": sum(v["valid"] for v in per_case.values()),
        "n_error_calls": sum(v["repeats"] - v["valid"] for v in per_case.values()),
        "valid_call_rate": (sum(v["valid"] for v in per_case.values()) / len(records)) if records else 0.0,
        "model": next((r.get("model") for r in records if r.get("model")), None) or model,
        "mean_old_mode_share": statistics.mean([v["old_mode_share"] for v in per_case.values()]),
        "mean_new_mode_share": statistics.mean([v["new_mode_share"] for v in per_case.values()]),
        "mean_full_output_mode_share": statistics.mean([v["full_output_mode_share"] for v in per_case.values()]),
        "share_cases_old_deterministic": statistics.mean([1.0 if v["old_distinct"] == 1 else 0.0 for v in per_case.values()]),
        "share_cases_new_deterministic": statistics.mean([1.0 if v["new_distinct"] == 1 else 0.0 for v in per_case.values()]),
        "share_cases_both_totals_deterministic": statistics.mean([1.0 if (v["old_distinct"] == 1 and v["new_distinct"] == 1) else 0.0 for v in per_case.values()]),
        "share_cases_full_output_identical": statistics.mean([1.0 if v["full_distinct"] == 1 else 0.0 for v in per_case.values()]),
        "mean_valid_repeats": statistics.mean([v["valid"] for v in per_case.values()]),
        "per_case": per_case,
    }


def recompute(outdir: Path, phase: str, financial_year: str = "FY2024-25") -> None:
    cases_by_id = {c["id"]: c for c in load_cases(financial_year)}
    path = outdir / ("accuracy_predictions.jsonl" if phase == "accuracy" else "determinism_predictions.jsonl")
    records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if phase == "accuracy":
        # Deduplicate retries/resumes: keep one record per case (prefer a successful response, latest one).
        best: dict[str, dict[str, Any]] = {}
        for r in records:
            cid = r["case_id"]
            if cid not in best:
                best[cid] = r
            elif r.get("ok") and not best[cid].get("ok"):
                best[cid] = r
            elif bool(r.get("ok")) == bool(best[cid].get("ok")) and (r.get("started_at", 0) >= best[cid].get("started_at", 0)):
                best[cid] = r
        ordered = [best[c["id"]] for c in load_cases(financial_year) if c["id"] in best]
        (outdir / "accuracy_predictions.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in ordered) + "\n", encoding="utf-8")
        summary = summarize(ordered, cases_by_id, "accuracy")
        (outdir / "accuracy_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
        print(json.dumps({k: v for k, v in summary.items() if k != "scored"}, indent=2, ensure_ascii=False))
    else:
        # Deduplicate retries/resumes by (case_id, repeat), prefer successful and latest record.
        best_det: dict[tuple[str, int], dict[str, Any]] = {}
        for r in records:
            key = (r["case_id"], int(r.get("repeat") if r.get("repeat") is not None else -1))
            if key not in best_det:
                best_det[key] = r
            elif r.get("ok") and not best_det[key].get("ok"):
                best_det[key] = r
            elif bool(r.get("ok")) == bool(best_det[key].get("ok")) and (r.get("started_at", 0) >= best_det[key].get("started_at", 0)):
                best_det[key] = r
        subset_ids = [cid for cid in determinism_subset(financial_year) if cid in cases_by_id]
        if len(subset_ids) < 5:
            subset_ids = [c["id"] for c in load_cases(financial_year)[:10]]
        repeats = max((k[1] for k in best_det), default=-1) + 1
        ordered = [best_det[k] for k in sorted(best_det)]
        (outdir / "determinism_predictions.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in ordered) + "\n", encoding="utf-8")
        summary = summarize_determinism(ordered, subset_ids, cases_by_id, repeats, None)
        (outdir / "determinism_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
        print(json.dumps({k: v for k, v in summary.items() if k != "per_case"}, indent=2, ensure_ascii=False))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", choices=["accuracy", "determinism", "all", "recompute-accuracy", "recompute-determinism"], default="all")
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--model", default=None)
    parser.add_argument("--provider", choices=["gemini", "openai"], default="gemini")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--repeats", type=int, default=10)
    parser.add_argument("--outdir", type=Path, default=RESULTS_DIR)
    parser.add_argument("--financial-year", choices=["FY2024-25", "FY2025-26"], default="FY2024-25")
    parser.add_argument("--fresh", action="store_true", help="Ignore existing predictions and start over")
    args = parser.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    cases = load_cases(args.financial_year)
    args.outdir.mkdir(parents=True, exist_ok=True)
    if args.phase == "recompute-accuracy":
        recompute(args.outdir, "accuracy", args.financial_year)
        return 0
    if args.phase == "recompute-determinism":
        recompute(args.outdir, "determinism", args.financial_year)
        return 0
    if args.phase in ("accuracy", "all"):
        run_phase_accuracy(cases, args.outdir, args.model, args.concurrency, limit=args.limit, fresh=args.fresh, provider=args.provider)
    if args.phase in ("determinism", "all"):
        run_phase_determinism(cases, args.outdir, args.model, args.concurrency, repeats=args.repeats, limit=args.limit, fresh=args.fresh, provider=args.provider)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
