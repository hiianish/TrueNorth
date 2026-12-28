"""Evaluate the plain-language parser + clarification engine on the 50 descriptions."""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from common.llm_client import LLMClient  # noqa: E402
from common.pricing import MODEL_PRICING, estimate_cost_usd  # noqa: E402
from project_a.parser.extractor import DEFAULTS, PlainLanguageParser, PROMPT_VERSION  # noqa: E402

OUTDIR = ROOT / "project_a/results/structured_gpt4o_mini/parser"


def call_parser(case: dict[str, Any], model: str | None, provider: str = "gemini") -> dict[str, Any]:
    client = LLMClient(provider=provider, model=model, temperature=0.0, max_output_tokens=2048, max_attempts=6)
    parser = PlainLanguageParser(client=client)
    t0 = time.perf_counter()
    result, resp, error = parser.parse_raw(case["text"])
    return {
        "id": case["id"],
        "style": case["style"],
        "text": case["text"],
        "expected_status": case["expected_status"],
        "expected_fields": case["expected_fields"],
        "expected_clarifications": case["expected_clarifications"],
        "result": result.to_dict(),
        "error": error,
        "wall_s": round(time.perf_counter() - t0, 4),
        "provider": parser.provider,
        "model": parser.model,
        "schema_enforced": bool(resp.schema_enforced) if resp is not None else False,
        "schema_name": resp.schema_name if resp is not None else None,
    }


def expected_structured(expected_fields: dict[str, Any], age_category: str | None = None) -> dict[str, Any]:
    out = dict(DEFAULTS)
    out["age_category"] = age_category
    out["gross_salary"] = 0
    out.update(expected_fields)
    return out


def evaluate(records: list[dict[str, Any]]) -> dict[str, Any]:
    status_hits = 0
    valid_records = [r for r in records if r.get("error") is None]
    valid_status_hits = 0
    per_status: dict[str, dict[str, int]] = {}
    ready_cases = 0
    ready_exact = 0
    field_total = 0
    field_hits = 0
    false_assumptions = 0
    topic_total = 0
    topic_hits = 0
    topic_cases = 0
    topic_case_hits = 0
    details: list[dict[str, Any]] = []

    for rec in records:
        cid = rec["id"]
        exp_status = rec["expected_status"]
        exp_fields = rec["expected_fields"]
        exp_clars = rec["expected_clarifications"]
        res = rec["result"]
        got_status = res["status"]
        per_status.setdefault(exp_status, {"n": 0, "correct": 0})
        per_status[exp_status]["n"] += 1
        ok_status = got_status == exp_status
        if ok_status:
            status_hits += 1
            per_status[exp_status]["correct"] += 1
            if rec.get("error") is None:
                valid_status_hits += 1
        detail: dict[str, Any] = {
            "id": cid, "expected_status": exp_status, "got_status": got_status, "status_ok": ok_status,
            "expected_fields": exp_fields, "got_fields": res.get("structured_input") or res.get("extracted_fields"),
            "expected_clarifications": exp_clars, "got_clarifications": [c.get("field") for c in res.get("clarifications", [])],
            "message": res.get("message"),
        }
        if exp_status == "ready":
            ready_cases += 1
            if got_status == "ready" and res.get("structured_input"):
                got = res["structured_input"]
                exp_vec = expected_structured(exp_fields)
                mismatches = {}
                # compare all structured fields (defaults + expected)
                for k, v in exp_vec.items():
                    if got.get(k) != v:
                        mismatches[k] = {"expected": v, "got": got.get(k)}
                        field_total += 1
                    else:
                        field_total += 1
                        field_hits += 1
                detail["field_mismatches"] = mismatches
                if not mismatches:
                    ready_exact += 1
                # false assumptions: unexpected non-default/non-matching fields
                if mismatches:
                    false_assumptions += 1
                    detail["false_assumption"] = True
            else:
                field_total += len(expected_structured(exp_fields))
                false_assumptions += 1
                detail["field_mismatches"] = {"_status": {"expected": "ready", "got": got_status}}
        elif exp_status in ("needs_clarification", "contradictory"):
            if exp_clars:
                topic_cases += 1
                got_fields = {c.get("field") for c in res.get("clarifications", [])}
                # Accept parent topic fields too (e.g., gross_salary clarification for salary period/CTC/in-hand).
                hits = [f for f in exp_clars if f in got_fields]
                topic_total += len(exp_clars)
                topic_hits += len(hits)
                if hits:
                    topic_case_hits += 1
                detail["clarification_hits"] = hits
        details.append(detail)

    valid_meta = [r["result"]["meta"] for r in records if r["result"].get("meta") and r["result"]["meta"].get("latency_s") is not None]
    lats = sorted(m["latency_s"] for m in valid_meta)
    model = records[0]["model"] if records else None
    total_cost = sum(
        estimate_cost_usd(m.get("model", model or ""), m.get("prompt_tokens", 0), m.get("completion_tokens", 0)) for m in valid_meta
    )
    p95_idx = min(len(lats) - 1, max(0, int(0.95 * len(lats)) - 1)) if lats else None
    summary = {
        "n_cases": len(records),
        "n_valid_responses": len(valid_records),
        "n_api_errors": len(records) - len(valid_records),
        "api_error_rate": (len(records) - len(valid_records)) / len(records) if records else 0.0,
        "provider": next((r.get("provider") for r in records if r.get("provider")), None),
        "model": model,
        "prompt_version": PROMPT_VERSION,
        "schema_enforced_calls": sum(1 for r in records if r.get("schema_enforced")),
        "schema_name": next((r.get("schema_name") for r in records if r.get("schema_name")), None),
        "status_accuracy": status_hits / len(records) if records else 0.0,
        "status_accuracy_valid_only": valid_status_hits / len(valid_records) if valid_records else 0.0,
        "per_status": {k: {"n": v["n"], "correct": v["correct"], "accuracy": v["correct"] / v["n"]} for k, v in per_status.items()},
        "ready_cases": ready_cases,
        "ready_fully_correct": ready_exact,
        "ready_fully_correct_rate": ready_exact / ready_cases if ready_cases else 0.0,
        "ready_field_accuracy": field_hits / field_total if field_total else 0.0,
        "ready_field_total": field_total,
        "ready_field_hits": field_hits,
        "false_assumption_cases": false_assumptions,
        "clarification_topic_recall": topic_hits / topic_total if topic_total else None,
        "clarification_case_hit_rate": topic_case_hits / topic_cases if topic_cases else None,
        "clarification_topic_total": topic_total,
        "clarification_topic_hits": topic_hits,
        "latency_s_mean": statistics.mean(lats) if lats else None,
        "latency_s_p50": statistics.median(lats) if lats else None,
        "latency_s_p95": lats[p95_idx] if p95_idx is not None else None,
        "prompt_tokens_mean": statistics.mean([m.get("prompt_tokens", 0) for m in valid_meta]) if valid_meta else None,
        "completion_tokens_mean": statistics.mean([m.get("completion_tokens", 0) for m in valid_meta]) if valid_meta else None,
        "list_cost_total_usd": total_cost,
        "list_cost_per_1000_queries_usd": (total_cost / len(valid_meta) * 1000.0) if valid_meta else None,
        "actual_free_tier_cost_usd": 0.0,
        "pricing": MODEL_PRICING.get(model or "", {}),
        "details": details,
    }
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--concurrency", type=int, default=2)
    parser.add_argument("--model", default=None)
    parser.add_argument("--provider", choices=["gemini", "openai"], default="gemini")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--outdir", type=Path, default=OUTDIR)
    parser.add_argument("--recompute", action="store_true", help="Recompute summary from saved parser_predictions.jsonl")
    parser.add_argument("--fresh", action="store_true", help="Ignore existing parser predictions and start over")
    args = parser.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    if args.recompute:
        from project_a.parser.extractor import validate_extraction

        records = [json.loads(line) for line in (args.outdir / "parser_predictions.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
        # Deterministic replay: re-apply the (rule-based) validation/clarification layer to the saved
        # raw LLM extraction. No LLM call is made here.
        for rec in records:
            raw = (rec.get("result") or {}).get("raw_extraction")
            if isinstance(raw, dict) and rec.get("error") is None:
                revalidated = validate_extraction(raw, text=rec.get("text", ""))
                meta = (rec.get("result") or {}).get("meta", {})
                new_result = revalidated.to_dict()
                new_result["meta"] = meta
                rec["result"] = new_result
        summary = evaluate(records)
        (args.outdir / "parser_predictions.jsonl").write_text(
            "\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n", encoding="utf-8"
        )
        (args.outdir / "parser_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
        print(json.dumps({k: v for k, v in summary.items() if k != "details"}, indent=2, ensure_ascii=False))
        return 0
    data = json.loads((ROOT / "project_a/tests/plain_language_cases.json").read_text(encoding="utf-8"))
    cases = data["cases"][: args.limit] if args.limit else data["cases"]
    args.outdir.mkdir(parents=True, exist_ok=True)
    jsonl_path = args.outdir / "parser_predictions.jsonl"
    existing: dict[str, dict[str, Any]] = {}
    if jsonl_path.exists() and not args.fresh:
        for line in jsonl_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except Exception:
                continue
            if rec.get("error") is None:
                existing[rec["id"]] = rec
    to_run = [c for c in cases if c["id"] not in existing]
    print(f"[parser] resuming: {len(existing)} ok already saved, {len(to_run)} to run", flush=True)
    lock = threading.Lock()
    t0 = time.perf_counter()
    failed: dict[str, dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=args.concurrency) as ex:
        futures = {ex.submit(call_parser, c, args.model, args.provider): c for c in to_run}
        with jsonl_path.open("a" if (jsonl_path.exists() and not args.fresh) else "w", encoding="utf-8") as fh:
            done = 0
            for fut in as_completed(futures):
                rec = fut.result()
                with lock:
                    done += 1
                    if rec.get("error") is None:
                        existing[rec["id"]] = rec
                    else:
                        failed[rec["id"]] = rec
                    fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    fh.flush()
                    if done % 5 == 0 or done == len(to_run):
                        print(f"[parser] {len(existing)}/{len(cases)} ok (run {done}/{len(to_run)}) elapsed={time.perf_counter()-t0:.0f}s last={rec['id']} status={rec['result']['status']} expected={rec['expected_status']}", flush=True)
    records = []
    for c in cases:
        if c["id"] in existing:
            records.append(existing[c["id"]])
        elif c["id"] in failed:
            records.append(failed[c["id"]])
    # Preserve original case order for deterministic artifacts
    order = {c["id"]: i for i, c in enumerate(cases)}
    records.sort(key=lambda r: order[r["id"]])
    (args.outdir / "parser_predictions.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n", encoding="utf-8")
    summary = evaluate(records)
    (args.outdir / "parser_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "details"}, indent=2, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
