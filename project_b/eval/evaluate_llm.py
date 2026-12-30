"""Project B LLM review + hybrid pipeline evaluation.

Default (no --live): deterministic dry-run only — builds all review prompts and writes
project_b/results/llm_budget.json with estimated calls/tokens. NO API calls are made.

--live: executes missing LLM review calls (structured outputs, cached to
project_b/results/llm_review_predictions.jsonl), then writes comparison_metrics.json/.md
and hybrid_sample_alerts.json. Refuses to start if the conservative token estimate exceeds
--max-tokens (default 2,250,000, leaving margin under the 2.5M daily free allowance).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common.llm_client import LLMClient  # noqa: E402
from common.pricing import estimate_cost_usd  # noqa: E402
from project_b.common import BATCH_LEVEL_PROBLEMS, PROBLEM_TYPES, RESULTS_DIR, parse_date_series  # noqa: E402
from project_b.detectors.base import Alert, clarity_score  # noqa: E402
from project_b.detectors.rules import RuleDetectorSuite  # noqa: E402
from project_b.detectors.statistical import StatisticalDetectorSuite  # noqa: E402
from project_b.hybrid import HybridPlan, alert_row_ids, batch_report, merge_hybrid_alerts, plan_hybrid  # noqa: E402
from project_b.injector.injector import inject_batch, make_base_batches  # noqa: E402
from project_b.injector.reference import build_clean_samples, build_reference  # noqa: E402
from project_b.llm_review import (  # noqa: E402
    DEFAULT_MODEL,
    DEFAULT_PROVIDER,
    MAX_OUTPUT_TOKENS,
    PROMPT_VERSION,
    ReviewPrompt,
    alerts_from_parsed,
    build_review_prompt,
    run_review_prompt,
)

N_BATCHES = 10
BATCH_SIZE = 5000
INJECT_RATE = 0.01
AUDIT_N = 20
CLEAN_PANEL = 50
CACHE_PATH = RESULTS_DIR / "llm_review_predictions.jsonl"
BUDGET_PATH = RESULTS_DIR / "llm_budget.json"
METRICS_PATH = RESULTS_DIR / "comparison_metrics.json"
METRICS_MD = RESULTS_DIR / "comparison_metrics.md"
HYBRID_SAMPLES_PATH = RESULTS_DIR / "hybrid_sample_alerts.json"
DAILY_FREE_TOKEN_CAP = 2_500_000
DEFAULT_MAX_ESTIMATE_TOKENS = 2_250_000
PROMPT_SAFETY_FACTOR = 1.15
ESTIMATED_OUTPUT_TOKENS = 300


@dataclass
class RequestSpec:
    key: str
    scope: str  # llm_only | hybrid
    problem_type: str
    batch_kind: str  # injected | control
    batch_idx: int
    row_ids: list[int]
    review_scope: str
    prompt: ReviewPrompt
    estimated_tokens: int = 0


@dataclass
class EvalPlan:
    reference: dict[str, Any]
    clean_summary: dict[str, Any]
    specs: dict[str, RequestSpec] = field(default_factory=dict)
    gts: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    batch_sizes: dict[str, dict[str, list[int]]] = field(default_factory=dict)
    rule_alerts: dict[tuple[str, str, int], list[Alert]] = field(default_factory=dict)
    stat_alerts: dict[tuple[str, str, int], list[Alert]] = field(default_factory=dict)
    hybrid_plans: dict[tuple[str, str, int], HybridPlan] = field(default_factory=dict)
    llm_panels: dict[tuple[str, str, int], dict[str, Any]] = field(default_factory=dict)


def _rng(seed: str) -> np.random.Generator:
    h = hashlib.blake2b(seed.encode("utf-8"), digest_size=8).digest()
    return np.random.default_rng(int.from_bytes(h, "big"))


def _spec_estimate(prompt: ReviewPrompt) -> int:
    return int(math.ceil(prompt.estimated_prompt_tokens * PROMPT_SAFETY_FACTOR)) + ESTIMATED_OUTPUT_TOKENS


def _choose_clean_panel(
    n_rows: int,
    positives: set[int],
    source_rows: list[int],
    seed: str,
    n: int = CLEAN_PANEL,
) -> list[int]:
    """Choose clean panel rows for LLM-only review (includes duplicate source rows when present)."""
    nonpos = [i for i in range(n_rows) if i not in positives]
    nonpos_set = set(nonpos)
    chosen: set[int] = set()
    for s in source_rows:
        si = int(s)
        if si in nonpos_set and si not in positives:
            chosen.add(si)
            if len(chosen) >= n:
                break
    if len(chosen) < n:
        pool = [i for i in nonpos if i not in chosen]
        if pool:
            rng = _rng(seed)
            k = min(n - len(chosen), len(pool))
            idx = rng.choice(len(pool), size=k, replace=False)
            chosen.update(int(pool[int(i)]) for i in idx)
    return sorted(chosen)


def build_eval_plan(
    n_batches: int = N_BATCHES,
    batch_size: int = BATCH_SIZE,
    rate: float = INJECT_RATE,
    audit_n: int = AUDIT_N,
    clean_panel: int = CLEAN_PANEL,
    eval_sample_n: int = 240_000,
    train_sample_n: int = 80_000,
    verbose: bool = True,
) -> EvalPlan:
    ref = build_reference(force=False, verbose=verbose)
    eval_clean, train_clean, clean_summary = build_clean_samples(ref, eval_n=eval_sample_n, train_n=train_sample_n, verbose=verbose)
    base_batches = make_base_batches(eval_clean, n_batches=n_batches, batch_size=batch_size, seed="eval_v1")
    rules = RuleDetectorSuite(ref)
    stats = StatisticalDetectorSuite(ref, train_clean)
    stats._ensure_near_model()
    stats._ensure_pii_model()
    stats._ensure_contradiction_model()
    plan = EvalPlan(reference=ref, clean_summary=clean_summary)

    for pi, problem in enumerate(PROBLEM_TYPES, start=1):
        if verbose:
            print(f"[plan {pi}/12] {problem} ...", flush=True)
        plan.gts[problem] = []
        plan.batch_sizes[problem] = {"injected": [], "control": []}
        for kind in ("injected", "control"):
            for b in range(n_batches):
                base = base_batches[b]
                if kind == "injected":
                    df, gt = inject_batch(base, problem, ref, seed=f"eval_v1:{problem}:{b}", rate=rate)
                    plan.gts[problem].append(gt)
                else:
                    df, gt = base, None
                plan.batch_sizes[problem][kind].append(int(len(df)))
                r_alerts = rules.detect(problem, df)
                s_alerts = stats.detect(problem, df)
                plan.rule_alerts[(problem, kind, b)] = r_alerts
                plan.stat_alerts[(problem, kind, b)] = s_alerts
                hplan = plan_hybrid(problem, df, r_alerts, s_alerts, seed=f"hybrid_v1:{problem}:{kind}:{b}", audit_n=audit_n)
                plan.hybrid_plans[(problem, kind, b)] = hplan

                # ---- LLM-only evaluation request --------------------------------
                if problem in BATCH_LEVEL_PROBLEMS:
                    panel = {"row_ids": [], "positive_ids": [], "clean_ids": []}
                    scope = "batch-level review of one batch summary; row_id must be null in alerts."
                    llm_prompt = build_review_prompt(problem, df, [], ref, review_scope=scope)
                else:
                    pos = set(int(x) for x in (gt.get("row_ids") if gt else []) or [])
                    source_rows = (gt.get("details") or {}).get("source_rows") if gt else None
                    clean_ids = _choose_clean_panel(
                        len(df), pos, [int(x) for x in (source_rows or [])] if problem in ("exact_duplicates", "near_duplicates") else [],
                        seed=f"llm_only:{problem}:{kind}:{b}", n=clean_panel,
                    )
                    row_ids = sorted(pos | set(clean_ids))
                    panel = {"row_ids": row_ids, "positive_ids": sorted(pos), "clean_ids": clean_ids}
                    scope = (
                        f"row-level review of {len(row_ids)} rows from one 5,000-row batch "
                        f"({len(pos)} injected rows and {len(clean_ids)} clean control rows are mixed; labels are not shown). "
                        "Only flag row_id values listed in <rows>."
                    )
                    llm_prompt = build_review_prompt(problem, df, row_ids, ref, review_scope=scope)
                plan.llm_panels[(problem, kind, b)] = panel
                key = f"llm_only|{problem}|{kind}|{b}"
                plan.specs[key] = RequestSpec(
                    key=key, scope="llm_only", problem_type=problem, batch_kind=kind, batch_idx=b,
                    row_ids=list(panel["row_ids"]), review_scope=scope, prompt=llm_prompt,
                    estimated_tokens=_spec_estimate(llm_prompt),
                )

                # ---- Hybrid LLM request (only when the hybrid policy calls it) ---
                if hplan.llm_required:
                    if problem in BATCH_LEVEL_PROBLEMS:
                        hscope = "hybrid batch review: rule and statistical batch verdicts disagree; inspect the batch summary."
                        hprompt = build_review_prompt(problem, df, [], ref, review_scope=hscope)
                    else:
                        hscope = (
                            "hybrid candidate review: these rows are rule/statistical disagreement rows plus a random audit sample; "
                            "flag only row_id values listed in <rows> that show this problem."
                        )
                        hprompt = build_review_prompt(problem, df, hplan.llm_row_ids, ref, review_scope=hscope)
                    hkey = f"hybrid|{problem}|{kind}|{b}"
                    plan.specs[hkey] = RequestSpec(
                        key=hkey, scope="hybrid", problem_type=problem, batch_kind=kind, batch_idx=b,
                        row_ids=list(hplan.llm_row_ids), review_scope=hscope, prompt=hprompt,
                        estimated_tokens=_spec_estimate(hprompt),
                    )
    return plan


def budget_summary(plan: EvalPlan, max_estimate_tokens: int) -> dict[str, Any]:
    by_scope: dict[str, dict[str, Any]] = {}
    for spec in plan.specs.values():
        s = by_scope.setdefault(spec.scope, {"calls": 0, "estimated_tokens": 0, "row_level_calls": 0, "batch_level_calls": 0, "rows_sent": 0})
        s["calls"] += 1
        s["estimated_tokens"] += spec.estimated_tokens
        s["rows_sent"] += len(spec.row_ids)
        if spec.problem_type in BATCH_LEVEL_PROBLEMS:
            s["batch_level_calls"] += 1
        else:
            s["row_level_calls"] += 1
    by_problem: dict[str, dict[str, Any]] = {}
    for spec in plan.specs.values():
        p = by_problem.setdefault(spec.problem_type, {"calls": 0, "estimated_tokens": 0, "rows_sent": 0})
        p["calls"] += 1
        p["estimated_tokens"] += spec.estimated_tokens
        p["rows_sent"] += len(spec.row_ids)
    total_calls = sum(s["calls"] for s in by_scope.values())
    total_est = sum(s["estimated_tokens"] for s in by_scope.values())
    return {
        "prompt_version": PROMPT_VERSION,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "model": DEFAULT_MODEL,
        "provider": DEFAULT_PROVIDER,
        "prompt_safety_factor": PROMPT_SAFETY_FACTOR,
        "estimated_output_tokens_per_call": ESTIMATED_OUTPUT_TOKENS,
        "n_calls_planned": total_calls,
        "estimated_total_tokens": total_est,
        "daily_free_token_cap": DAILY_FREE_TOKEN_CAP,
        "max_estimate_tokens": max_estimate_tokens,
        "within_budget_margin": total_est <= max_estimate_tokens,
        "by_scope": by_scope,
        "by_problem": by_problem,
        "note": "Dry-run estimate uses chars/4 * 1.15 for prompt tokens + 300 output tokens per call; no API calls made.",
    }


def _load_cache(path: Path) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    if not path.exists():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
        except Exception:
            continue
        if rec.get("key"):
            out[str(rec["key"])] = rec
    return out


def _write_cache(path: Path, records: dict[str, dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for key in sorted(records):
            fh.write(json.dumps(records[key], ensure_ascii=False) + "\n")


def run_live(
    plan: EvalPlan,
    budget: dict[str, Any],
    provider: str,
    model: str,
    concurrency: int,
    fresh: bool,
    max_estimate_tokens: int,
    force: bool,
) -> dict[str, dict[str, Any]]:
    if budget["estimated_total_tokens"] > max_estimate_tokens and not force:
        raise SystemExit(
            f"Refusing live run: estimated {budget['estimated_total_tokens']:,} tokens exceeds --max-tokens {max_estimate_tokens:,}. "
            "Lower panel/audit sizes or pass --force."
        )
    cache = {} if fresh else _load_cache(CACHE_PATH)
    if fresh and CACHE_PATH.exists():
        CACHE_PATH.unlink()
    missing = [spec for key, spec in sorted(plan.specs.items()) if key not in cache]
    print(f"[llm] planned={len(plan.specs)} cached={len(plan.specs)-len(missing)} to_run={len(missing)} estimated_tokens={budget['estimated_total_tokens']:,}", flush=True)
    if not missing:
        return cache

    lock = threading.Lock()
    tls = threading.local()

    def _client() -> LLMClient:
        c = getattr(tls, "client", None)
        if c is None:
            c = LLMClient(provider=provider, model=model, temperature=0.0, max_output_tokens=MAX_OUTPUT_TOKENS, max_attempts=4)
            tls.client = c
        return c

    def work(spec: RequestSpec) -> dict[str, Any]:
        t0 = time.perf_counter()
        res = run_review_prompt(spec.problem_type, spec.prompt, _client())
        rec: dict[str, Any] = {
            "key": spec.key,
            "scope": spec.scope,
            "problem_type": spec.problem_type,
            "batch_kind": spec.batch_kind,
            "batch_idx": spec.batch_idx,
            "row_ids": spec.row_ids,
            "provider": res.provider or provider,
            "model": res.model or model,
            "prompt_version": PROMPT_VERSION,
            "prompt_estimated_tokens": spec.prompt.estimated_prompt_tokens,
            "prompt_tokens": res.prompt_tokens,
            "completion_tokens": res.completion_tokens,
            "total_tokens": res.total_tokens,
            "latency_s": res.latency_s,
            "wall_s": round(time.perf_counter() - t0, 4),
            "attempts": res.attempts,
            "schema_enforced": res.schema_enforced,
            "schema_name": res.schema_name,
            "error": res.error,
            "raw_text": res.raw_text,
            "parsed": res.parsed,
            "invalid_row_ids": res.invalid_row_ids,
            "prompt_chars": spec.prompt.prompt_chars,
        }
        with lock:
            cache[spec.key] = rec
            # append incrementally for crash safety
            CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
            with CACHE_PATH.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return rec

    done = 0
    t_start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=concurrency) as ex:
        futs = {ex.submit(work, spec): spec for spec in missing}
        for fut in as_completed(futs):
            spec = futs[fut]
            rec = fut.result()
            done += 1
            if done % 10 == 0 or done == len(missing):
                print(
                    f"[llm] {done}/{len(missing)} key={spec.key} tokens={rec.get('total_tokens')} "
                    f"error={rec.get('error')} elapsed={time.perf_counter()-t_start:.0f}s",
                    flush=True,
                )
    _write_cache(CACHE_PATH, cache)
    return cache


def _alert_dicts(alerts: list[Alert]) -> list[dict[str, Any]]:
    return [a.to_dict() for a in alerts]


def _llm_alerts_from_record(problem: str, spec: RequestSpec, rec: dict[str, Any] | None) -> list[Alert]:
    if not rec or rec.get("error") or not isinstance(rec.get("parsed"), dict):
        return []
    try:
        alerts, _ = alerts_from_parsed(problem, rec["parsed"], set(int(x) for x in (spec.row_ids or [])))
        return alerts
    except Exception:
        return []


def _full_row_batch_metrics(
    problem: str,
    alerts_lookup: Any,
    plan: EvalPlan,
) -> dict[str, Any]:
    """Full-corpus detection/FAR for row-level problems using alerts per (kind, b)."""
    tp = fp = positives = clean = 0
    for b in range(N_BATCHES):
        gt = plan.gts[problem][b]
        pos = set(int(x) for x in gt.get("row_ids") or [])
        flagged = alert_row_ids(alerts_lookup("injected", b))
        positives += len(pos)
        tp += len(flagged & pos)
        clean_rows = set(range(plan.batch_sizes[problem]["injected"][b])) - pos
        clean += len(clean_rows)
        fp += len(flagged & clean_rows)
    for b in range(N_BATCHES):
        flagged = alert_row_ids(alerts_lookup("control", b))
        n = plan.batch_sizes[problem]["control"][b]
        clean += n
        fp += len(flagged)
    return {
        "level": "row",
        "detection_rate": tp / positives if positives else 0.0,
        "false_alarm_rate": fp / clean if clean else 0.0,
        "tp": tp,
        "positives": positives,
        "fp": fp,
        "clean_evaluated": clean,
    }


def _full_batch_metrics(problem: str, alerts_lookup: Any, plan: EvalPlan) -> dict[str, Any]:
    detected = sum(1 for b in range(N_BATCHES) if alerts_lookup("injected", b))
    flagged_clean = sum(1 for b in range(N_BATCHES) if alerts_lookup("control", b))
    return {
        "level": "batch",
        "detection_rate": detected / N_BATCHES,
        "false_alarm_rate": flagged_clean / N_BATCHES,
        "tp": detected,
        "positives": N_BATCHES,
        "fp": flagged_clean,
        "clean_evaluated": N_BATCHES,
    }


def _full_metrics(problem: str, alerts_lookup: Any, plan: EvalPlan) -> dict[str, Any]:
    if problem in BATCH_LEVEL_PROBLEMS:
        return _full_batch_metrics(problem, alerts_lookup, plan)
    return _full_row_batch_metrics(problem, alerts_lookup, plan)


def _call_stats(specs: list[RequestSpec], cache: dict[str, dict[str, Any]], model: str) -> dict[str, Any]:
    recs = [cache.get(s.key) for s in specs]
    present = [r for r in recs if r is not None]
    calls = len(present)
    errors = sum(1 for r in present if r.get("error"))
    pt = sum(int(r.get("prompt_tokens") or 0) for r in present)
    ct = sum(int(r.get("completion_tokens") or 0) for r in present)
    tt = sum(int(r.get("total_tokens") or 0) for r in present) or (pt + ct)
    latency_sum = sum(float(r.get("latency_s") or 0.0) for r in present)
    latencies = [float(r.get("latency_s") or 0.0) for r in present if r.get("latency_s") is not None]
    cost = 0.0
    for r in present:
        m = str(r.get("model") or model)
        if r.get("error"):
            continue
        cost += estimate_cost_usd(m, int(r.get("prompt_tokens") or 0), int(r.get("completion_tokens") or 0))
    return {
        "calls_planned": len(specs),
        "calls": calls,
        "errors": errors,
        "completed_calls": calls - errors,
        "prompt_tokens": pt,
        "completion_tokens": ct,
        "total_tokens": tt,
        "latency_s_sum": round(latency_sum, 3),
        "latency_s_mean": (latency_sum / len(latencies)) if latencies else None,
        "list_cost_usd": round(cost, 6),
        "rows_sent_to_llm": sum(len(s.row_ids) for s in specs),
    }


def _clarity_mean(alerts: list[Alert]) -> float:
    if not alerts:
        return 0.0
    return float(np.mean([clarity_score(a) for a in alerts]))


def compute_metrics(plan: EvalPlan, cache: dict[str, dict[str, Any]], provider: str, model: str, max_estimate_tokens: int) -> dict[str, Any]:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    gts = plan.gts
    metrics: dict[str, Any] = {}
    hybrid_samples: dict[str, Any] = {}
    overall_acc: dict[str, dict[str, float]] = {
        fam: {"row_tp": 0, "row_fp": 0, "row_pos": 0, "row_clean": 0, "batch_det": 0, "batch_pos": 0, "batch_fp": 0, "batch_clean": 0}
        for fam in ("rule", "statistical", "llm_only", "rules_plus_stats", "hybrid")
    }
    for pi, problem in enumerate(PROBLEM_TYPES, start=1):
        print(f"[metrics {pi}/12] {problem} ...", flush=True)
        is_batch = problem in BATCH_LEVEL_PROBLEMS
        rule_lookup = lambda kind, b, p=problem: plan.rule_alerts[(p, kind, b)]
        stat_lookup = lambda kind, b, p=problem: plan.stat_alerts[(p, kind, b)]
        union_lookup = lambda kind, b, p=problem: merge_hybrid_alerts(p, plan.rule_alerts[(p, kind, b)], plan.stat_alerts[(p, kind, b)], [])
        # LLM-only specs for this problem
        llm_only_specs = [s for s in plan.specs.values() if s.problem_type == problem and s.scope == "llm_only"]
        llm_only_by_key = {s.key: s for s in llm_only_specs}
        llm_cache_key = lambda kind, b, p=problem: f"llm_only|{p}|{kind}|{b}"

        def llm_only_alerts(kind: str, b: int, p: str = problem) -> list[Alert]:
            key = llm_cache_key(kind, b, p)
            spec = llm_only_by_key.get(key)
            return _llm_alerts_from_record(p, spec, cache.get(key)) if spec else []

        # --- LLM-only panel metrics ---
        if is_batch:
            det = sum(1 for b in range(N_BATCHES) if llm_only_alerts("injected", b))
            far = sum(1 for b in range(N_BATCHES) if llm_only_alerts("control", b))
            llm_scope_metrics = {
                "level": "batch",
                "detection_rate": det / N_BATCHES,
                "false_alarm_rate": far / N_BATCHES,
                "tp": det, "positives": N_BATCHES, "fp": far, "clean_evaluated": N_BATCHES,
                "scope_note": "batch-level LLM review of every injected and clean control batch summary",
            }
            llm_panel_alerts = [a for b in range(N_BATCHES) for a in llm_only_alerts("injected", b) + llm_only_alerts("control", b)]
            llm_rows_reviewed = sum(plan.batch_sizes[problem][k][b] for k in ("injected", "control") for b in range(N_BATCHES))
        else:
            tp = fp = pos_n = clean_n = 0
            llm_panel_alerts: list[Alert] = []
            for kind in ("injected", "control"):
                for b in range(N_BATCHES):
                    panel = plan.llm_panels[(problem, kind, b)]
                    alerts = llm_only_alerts(kind, b)
                    llm_panel_alerts.extend(alerts)
                    flagged = alert_row_ids(alerts)
                    positives = set(int(x) for x in panel["positive_ids"])
                    clean_ids = set(int(x) for x in panel["clean_ids"])
                    pos_n += len(positives)
                    clean_n += len(clean_ids)
                    tp += len(flagged & positives)
                    fp += len(flagged & clean_ids)
            llm_scope_metrics = {
                "level": "row",
                "detection_rate": tp / pos_n if pos_n else 0.0,
                "false_alarm_rate": fp / clean_n if clean_n else 0.0,
                "tp": tp, "positives": pos_n, "fp": fp, "clean_evaluated": clean_n,
                "scope_note": "row-level LLM review on stratified panels: every injected row in each of 10 batches + 50 deterministic clean rows per batch/control (actual reviewed rows reported)",
            }
            llm_rows_reviewed = sum(len(plan.llm_panels[(problem, k, b)]["row_ids"]) for k in ("injected", "control") for b in range(N_BATCHES))
        llm_stats = _call_stats(llm_only_specs, cache, model)
        rows_in_batches = sum(plan.batch_sizes[problem][k][b] for k in ("injected", "control") for b in range(N_BATCHES))
        llm_scope_metrics.update(
            {
                "explanation_clarity_mean": _clarity_mean(llm_panel_alerts),
                "rows_in_processed_batches": rows_in_batches,
                "rows_reviewed": llm_rows_reviewed,
                "llm_calls": llm_stats["calls"],
                "llm_errors": llm_stats["errors"],
                "prompt_tokens": llm_stats["prompt_tokens"],
                "completion_tokens": llm_stats["completion_tokens"],
                "total_tokens": llm_stats["total_tokens"],
                "api_cost_usd_list": llm_stats["list_cost_usd"],
                "api_cost_per_million_processed_batch_rows_usd": (llm_stats["list_cost_usd"] * 1_000_000.0 / rows_in_batches) if rows_in_batches else 0.0,
                "api_cost_per_million_reviewed_rows_usd": (llm_stats["list_cost_usd"] * 1_000_000.0 / llm_rows_reviewed) if llm_rows_reviewed else None,
                "latency_s_mean": llm_stats["latency_s_mean"],
            }
        )

        # --- Hybrid metrics: rules + statistics full corpus + LLM only where hybrid policy calls it ---
        hybrid_specs = [s for s in plan.specs.values() if s.problem_type == problem and s.scope == "hybrid"]
        hybrid_spec_by_key = {s.key: s for s in hybrid_specs}
        hybrid_llm_alerts_by_batch: dict[tuple[str, int], list[Alert]] = {}
        for kind in ("injected", "control"):
            for b in range(N_BATCHES):
                key = f"hybrid|{problem}|{kind}|{b}"
                spec = hybrid_spec_by_key.get(key)
                hybrid_llm_alerts_by_batch[(kind, b)] = _llm_alerts_from_record(problem, spec, cache.get(key)) if spec else []

        def hybrid_alerts_for(kind: str, b: int) -> list[Alert]:
            return merge_hybrid_alerts(
                problem,
                plan.rule_alerts[(problem, kind, b)],
                plan.stat_alerts[(problem, kind, b)],
                hybrid_llm_alerts_by_batch[(kind, b)],
            )

        hybrid_metrics = _full_metrics(problem, hybrid_alerts_for, plan)
        hybrid_metrics["level"] = "batch" if is_batch else "row"
        all_hybrid_alerts: list[Alert] = []
        hybrid_reports = []
        for kind in ("injected", "control"):
            for b in range(N_BATCHES):
                alerts = hybrid_alerts_for(kind, b)
                all_hybrid_alerts.extend(alerts)
                if b == 0 and kind == "injected":
                    hp = plan.hybrid_plans[(problem, kind, b)]
                    rep = batch_report(problem, alerts)
                    rep["alerts"] = rep["alerts"][:5]  # keep the sample artifact small
                    rep["alerts_truncated_to"] = 5
                    hybrid_reports.append(
                        {
                            "batch_kind": kind, "batch_idx": b,
                            "plan": {
                                "llm_required": hp.llm_required, "rule_detected": hp.rule_detected,
                                "statistical_detected": hp.statistical_detected,
                                "ambiguous_row_ids": hp.ambiguous_row_ids, "audit_row_ids": hp.audit_row_ids,
                                "llm_row_ids": hp.llm_row_ids, "rationale": hp.rationale,
                            },
                            "ground_truth": {k: v for k, v in plan.gts[problem][b].items() if k in ("problem_type", "level", "n_injected", "row_ids")},
                            "report": rep,
                        }
                    )
        hybrid_stats = _call_stats(hybrid_specs, cache, model)
        hybrid_metrics.update(
            {
                "explanation_clarity_mean": _clarity_mean(all_hybrid_alerts),
                "rows_in_processed_batches": rows_in_batches,
                "llm_calls_planned": len(hybrid_specs),
                "llm_calls": hybrid_stats["calls"],
                "llm_errors": hybrid_stats["errors"],
                "prompt_tokens": hybrid_stats["prompt_tokens"],
                "completion_tokens": hybrid_stats["completion_tokens"],
                "total_tokens": hybrid_stats["total_tokens"],
                "api_cost_usd_list": hybrid_stats["list_cost_usd"],
                "api_cost_per_million_processed_batch_rows_usd": (hybrid_stats["list_cost_usd"] * 1_000_000.0 / rows_in_batches) if rows_in_batches else 0.0,
                "rows_sent_to_llm": hybrid_stats["rows_sent_to_llm"],
                "latency_s_mean": hybrid_stats["latency_s_mean"],
            }
        )
        hybrid_samples[problem] = {
            "hybrid_report_example": hybrid_reports,
            "llm_only_scope": llm_scope_metrics["scope_note"],
        }

        # --- Rule / statistical / rules+stats baseline metrics ---
        rule_metrics = _full_metrics(problem, rule_lookup, plan)
        stat_metrics = _full_metrics(problem, stat_lookup, plan)
        union_metrics = _full_metrics(problem, union_lookup, plan)
        for fam_name, m in (("rule", rule_metrics), ("statistical", stat_metrics), ("llm_only", llm_scope_metrics), ("rules_plus_stats", union_metrics), ("hybrid", hybrid_metrics)):
            acc = overall_acc[fam_name]
            if is_batch:
                acc["batch_det"] += m.get("tp", 0)
                acc["batch_pos"] += m.get("positives", 0)
                acc["batch_fp"] += m.get("fp", 0)
                acc["batch_clean"] += m.get("clean_evaluated", 0)
            else:
                acc["row_tp"] += m.get("tp", 0)
                acc["row_fp"] += m.get("fp", 0)
                acc["row_pos"] += m.get("positives", 0)
                acc["row_clean"] += m.get("clean_evaluated", 0)
        metrics[problem] = {
            "level": "batch" if is_batch else "row",
            "rule": rule_metrics,
            "statistical": stat_metrics,
            "llm_only": llm_scope_metrics,
            "rules_plus_stats": union_metrics,
            "hybrid": hybrid_metrics,
        }

    overall: dict[str, Any] = {}
    for fam, a in overall_acc.items():
        precision = a["row_tp"] / (a["row_tp"] + a["row_fp"]) if (a["row_tp"] + a["row_fp"]) else 0.0
        recall = a["row_tp"] / a["row_pos"] if a["row_pos"] else 0.0
        overall[fam] = {
            "row_level_precision": precision,
            "row_level_recall": recall,
            "row_level_far": a["row_fp"] / a["row_clean"] if a["row_clean"] else 0.0,
            "row_level_tp": int(a["row_tp"]),
            "row_level_fp": int(a["row_fp"]),
            "row_level_positives": int(a["row_pos"]),
            "row_level_clean": int(a["row_clean"]),
            "batch_level_detection_rate": a["batch_det"] / a["batch_pos"] if a["batch_pos"] else 0.0,
            "batch_level_far": a["batch_fp"] / a["batch_clean"] if a["batch_clean"] else 0.0,
        }
    budget = budget_summary(plan, max_estimate_tokens)
    # cache token totals for both scopes
    all_llm_only = [s for s in plan.specs.values() if s.scope == "llm_only"]
    all_hybrid = [s for s in plan.specs.values() if s.scope == "hybrid"]
    out = {
        "module": "Project B - NYC 311 LLM review + hybrid pipeline",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "provider": provider,
        "model": model,
        "prompt_version": PROMPT_VERSION,
        "dataset": {
            "n_batches": N_BATCHES,
            "batch_size": BATCH_SIZE,
            "inject_rate": INJECT_RATE,
            "audit_rows_per_batch": AUDIT_N,
            "llm_only_clean_panel_rows": CLEAN_PANEL,
            "clean_eval_pool_size": plan.clean_summary.get("eval_clean_rows"),
            "clean_train_sample_size": plan.clean_summary.get("train_clean_rows"),
            "split_rule": plan.clean_summary.get("split_rule"),
        },
        "metrics": metrics,
        "overall": overall,
        "budget": budget,
        "llm_usage_total": {
            "llm_only": _call_stats(all_llm_only, cache, model),
            "hybrid": _call_stats(all_hybrid, cache, model),
        },
    }
    METRICS_PATH.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    HYBRID_SAMPLES_PATH.write_text(json.dumps(hybrid_samples, indent=2, ensure_ascii=False), encoding="utf-8")
    METRICS_MD.write_text(render_markdown(out), encoding="utf-8")
    return out


def render_markdown(out: dict[str, Any]) -> str:
    d = out["dataset"]
    lines = [
        "# Project B — LLM review vs rule/statistical/hybrid",
        "",
        f"- Generated: {out['generated_at_utc']}",
        f"- Provider / model: `{out['provider']}` / `{out['model']}` (prompt `{out['prompt_version']}`), structured output enforced.",
        f"- Evaluation: {d['n_batches']} injected batches × {d['batch_size']:,} rows per problem at {d['inject_rate']:.1%} row rate + {d['n_batches']} clean controls.",
        f"- Dataset splits: clean eval pool {d['clean_eval_pool_size']:,} rows (held-out hash split); clean train sample {d['clean_train_sample_size']:,} rows.",
        "",
        "## Detection / false-alarm comparison",
        "",
        "| Problem | Level | Rule det / FAR | Stat det / FAR | LLM-only det / FAR (scope) | Rules+stats det / FAR | Hybrid det / FAR | Hybrid LLM calls | Hybrid tokens | Hybrid cost/1M batch rows |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    def pct(x: Any) -> str:
        return f"{float(x)*100:.1f}%" if x is not None else "n/a"
    for p in PROBLEM_TYPES:
        m = out["metrics"][p]
        r, s, l, u, h = m["rule"], m["statistical"], m["llm_only"], m["rules_plus_stats"], m["hybrid"]
        scope_tag = "batch" if m["level"] == "batch" else "panel"
        lines.append(
            f"| {p.replace('_', ' ')} | {m['level']} | {pct(r['detection_rate'])} / {pct(r['false_alarm_rate'])} | "
            f"{pct(s['detection_rate'])} / {pct(s['false_alarm_rate'])} | "
            f"{pct(l['detection_rate'])} / {pct(l['false_alarm_rate'])} ({scope_tag}) | "
            f"{pct(u['detection_rate'])} / {pct(u['false_alarm_rate'])} | "
            f"{pct(h['detection_rate'])} / {pct(h['false_alarm_rate'])} | "
            f"{h.get('llm_calls', 0)} | {h.get('total_tokens', 0):,} | ${h.get('api_cost_per_million_processed_batch_rows_usd', 0.0):.4f} |"
        )
    lines += [
        "",
        "## LLM token usage",
        "",
        "| Scope | Calls planned | Calls done | Errors | Prompt tokens | Completion tokens | Total tokens | List cost (USD) | Rows sent to LLM |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for scope in ("llm_only", "hybrid"):
        u = out["llm_usage_total"][scope]
        lines.append(
            f"| {scope} | {u['calls_planned']} | {u['calls']} | {u['errors']} | {u['prompt_tokens']:,} | {u['completion_tokens']:,} | {u['total_tokens']:,} | ${u['list_cost_usd']:.4f} | {u['rows_sent_to_llm']:,} |"
        )
    lines += [
        "",
        "## Overall micro-averaged summary",
        "",
        "| Family | Row-level precision | Row-level recall | Row-level FAR | Batch-level detection | Batch-level FAR |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for fam in ("rule", "statistical", "llm_only", "rules_plus_stats", "hybrid"):
        o = out["overall"][fam]
        lines.append(
            f"| {fam.replace('_', ' ')} | {pct(o['row_level_precision'])} | {pct(o['row_level_recall'])} | {pct(o['row_level_far'])} | {pct(o['batch_level_detection_rate'])} | {pct(o['batch_level_far'])} |"
        )
    lines += [
        "",
        "## Notes",
        "",
        "- LLM-only is evaluated on stratified panels for row-level problems (all injected rows in each batch + deterministic clean control rows) and on every batch summary for batch-level problems; sample sizes are reported in `comparison_metrics.json` (no extrapolation hidden).",
        "- Hybrid: rules + statistics run on every batch; row-level LLM reviews only rule/statistical disagreement rows plus a deterministic random audit sample (20 rows/batch); batch-level LLM is called only when rule and statistical batch verdicts disagree.",
        "- Rule/statistical/rules+stats/hybrid metrics are on the full 10 injected + 10 clean control batches per problem.",
        "- Cost is list-price at the pricing table in `common/pricing.py`; actual free-token eligibility depends on the OpenAI shared-traffic program.",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--live", action="store_true", help="make API calls for missing LLM review requests")
    p.add_argument("--recompute", action="store_true", help="recompute metrics from saved predictions without API calls")
    p.add_argument("--estimate-only", action="store_true", help="write token budget estimate only (default if no flag)")
    p.add_argument("--fresh", action="store_true", help="ignore cached predictions (with --live)")
    p.add_argument("--provider", default=DEFAULT_PROVIDER)
    p.add_argument("--model", default=DEFAULT_MODEL)
    p.add_argument("--concurrency", type=int, default=4)
    p.add_argument("--max-tokens", type=int, default=DEFAULT_MAX_ESTIMATE_TOKENS)
    p.add_argument("--force", action="store_true", help="allow live run even if estimate exceeds --max-tokens")
    p.add_argument("--audit-n", type=int, default=AUDIT_N)
    p.add_argument("--clean-panel", type=int, default=CLEAN_PANEL)
    p.add_argument("--eval-sample", type=int, default=240_000)
    p.add_argument("--train-sample", type=int, default=80_000)
    args = p.parse_args(argv)

    if args.live and args.recompute:
        p.error("--live and --recompute are mutually exclusive")
    plan = build_eval_plan(
        audit_n=args.audit_n,
        clean_panel=args.clean_panel,
        eval_sample_n=args.eval_sample,
        train_sample_n=args.train_sample,
        verbose=True,
    )
    budget = budget_summary(plan, args.max_tokens)
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    BUDGET_PATH.write_text(json.dumps(budget, indent=2, ensure_ascii=False), encoding="utf-8")
    print(
        f"[budget] calls={budget['n_calls_planned']} estimated_tokens={budget['estimated_total_tokens']:,} "
        f"max={args.max_tokens:,} within={budget['within_budget_margin']}",
        flush=True,
    )
    print(json.dumps({k: budget[k] for k in ("by_scope",)}, indent=2), flush=True)

    mode = "live" if args.live else ("recompute" if args.recompute else "estimate")
    if args.estimate_only or mode == "estimate":
        return 0
    if mode == "live":
        cache = run_live(plan, budget, args.provider, args.model, args.concurrency, args.fresh, args.max_tokens, args.force)
    else:
        cache = _load_cache(CACHE_PATH)
        missing = [k for k in plan.specs if k not in cache]
        if missing:
            print(f"[recompute] cache is missing {len(missing)} of {len(plan.specs)} calls; run --live first.", flush=True)
            return 1
    out = compute_metrics(plan, cache, args.provider, args.model, args.max_tokens)
    print(f"wrote {METRICS_PATH}, {METRICS_MD}, {HYBRID_SAMPLES_PATH}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
