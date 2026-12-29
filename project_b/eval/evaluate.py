"""Evaluate rule and statistical/ML detectors on the Project B NYC 311 evaluation corpus."""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from project_b.common import (  # noqa: E402
    BATCH_LEVEL_PROBLEMS,
    PROBLEM_TYPES,
    RESULTS_DIR,
    table_source,
)
from project_b.detectors.base import Alert, clarity_score  # noqa: E402
from project_b.detectors.rules import RuleDetectorSuite  # noqa: E402
from project_b.detectors.statistical import StatisticalDetectorSuite  # noqa: E402
from project_b.injector.injector import inject_batch, make_base_batches  # noqa: E402
from project_b.injector.reference import build_clean_samples, build_reference  # noqa: E402

N_BATCHES = 10
BATCH_SIZE = 5000
INJECT_RATE = 0.01
CLOUD_USD_PER_VCPU_HOUR = 0.04


def _alerts_for(alerts: list[Alert], batch_start: int = 0) -> set[int]:
    out: set[int] = set()
    for a in alerts:
        for r in a.row_ids:
            out.add(int(r))
    return out


def _measure_family(
    suite: Any,
    problem: str,
    injected: list[tuple[pd.DataFrame, dict[str, Any]]],
    controls: list[pd.DataFrame],
) -> dict[str, Any]:
    level = "batch" if problem in BATCH_LEVEL_PROBLEMS else "row"
    total_rows = 0
    total_time = 0.0
    latencies = []
    all_alerts: list[Alert] = []
    tp = fp = positives = clean_rows = 0
    detected_batches = 0
    clean_flagged_batches = 0
    fp_clean_batches = 0
    per_batch = []

    for df_b, gt in injected:
        t0 = time.perf_counter()
        alerts = suite.detect(problem, df_b)
        elapsed = time.perf_counter() - t0
        total_rows += len(df_b)
        total_time += elapsed
        latencies.append(elapsed)
        all_alerts.extend(alerts)
        pos = set(int(x) for x in gt.get("row_ids") or [])
        clean_in_batch = set(range(len(df_b))) - pos
        if level == "batch":
            positives += 1
            if alerts:
                detected_batches += 1
                tp += 1
            per_batch.append({"batch": len(per_batch), "detected": bool(alerts), "n_alerts": len(alerts)})
        else:
            positives += len(pos)
            if pos:
                clean_rows += len(clean_in_batch)
            rows_flagged = _alerts_for(alerts)
            tp += len(pos & rows_flagged)
            fp += len(rows_flagged & clean_in_batch)
            per_batch.append({"batch": len(per_batch), "positives": len(pos), "tp": len(pos & rows_flagged), "n_alerts": len(alerts)})

    for df_c in controls:
        t0 = time.perf_counter()
        alerts = suite.detect(problem, df_c)
        elapsed = time.perf_counter() - t0
        total_rows += len(df_c)
        total_time += elapsed
        latencies.append(elapsed)
        all_alerts.extend(alerts)
        if level == "batch":
            clean_rows += 1
            if alerts:
                clean_flagged_batches += 1
                fp_clean_batches += 1
        else:
            clean_rows += len(df_c)
            rows_flagged = _alerts_for(alerts)
            fp += len(rows_flagged)

    if level == "batch":
        detection_rate = detected_batches / positives if positives else 0.0
        false_alarm_rate = clean_flagged_batches / clean_rows if clean_rows else 0.0
    else:
        detection_rate = tp / positives if positives else 0.0
        false_alarm_rate = fp / clean_rows if clean_rows else 0.0

    throughput = total_rows / total_time if total_time > 0 else 0.0
    sec_per_million = 1_000_000.0 / throughput if throughput > 0 else None
    compute_cost_per_million = (sec_per_million / 3600.0 * CLOUD_USD_PER_VCPU_HOUR) if sec_per_million is not None else None
    clarity = float(np.mean([clarity_score(a) for a in all_alerts])) if all_alerts else 0.0
    return {
        "level": level,
        "detection_rate": detection_rate,
        "false_alarm_rate": false_alarm_rate,
        "tp": tp,
        "positives": positives,
        "fp": fp,
        "clean_evaluated": clean_rows,
        "throughput_rows_per_sec": throughput,
        "latency_ms_per_batch_mean": float(np.mean(latencies) * 1000.0) if latencies else 0.0,
        "latency_ms_per_batch_p95": float(np.percentile(latencies, 95) * 1000.0) if latencies else 0.0,
        "api_cost_per_million_rows_usd": 0.0,
        "compute_cost_per_million_rows_usd_assumption": compute_cost_per_million,
        "explanation_clarity_mean": clarity,
        "n_alerts_total": len(all_alerts),
        "rows_processed": total_rows,
        "seconds_total": total_time,
        "per_batch": per_batch,
    }


def run_eval(
    n_batches: int = N_BATCHES,
    batch_size: int = BATCH_SIZE,
    rate: float = INJECT_RATE,
    eval_sample_n: int = 240_000,
    train_sample_n: int = 80_000,
) -> dict[str, Any]:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    ref = build_reference(force=False)
    eval_clean, train_clean, clean_summary = build_clean_samples(
        ref, eval_n=eval_sample_n, train_n=train_sample_n, verbose=True
    )
    base_batches = make_base_batches(eval_clean, n_batches=n_batches, batch_size=batch_size, seed="eval_v1")
    rule_suite = RuleDetectorSuite(ref)
    stats_suite = StatisticalDetectorSuite(ref, train_clean)
    # Fit all lazy models before timing.
    stats_suite._ensure_near_model()
    stats_suite._ensure_pii_model()
    stats_suite._ensure_contradiction_model()
    controls = base_batches
    metrics: dict[str, Any] = {}
    samples: dict[str, Any] = {}
    for pi, problem in enumerate(PROBLEM_TYPES, start=1):
        print(f"[eval {pi}/12] {problem} ...", flush=True)
        injected = []
        for b_idx, base in enumerate(base_batches):
            seed = f"eval_v1:{problem}:{b_idx}"
            corrupted, gt = inject_batch(base, problem, ref, seed=seed, rate=rate)
            # keep only slices needed for faster evaluation? keep full batch for throughput honesty.
            injected.append((corrupted, gt))
        metrics[problem] = {
            "rule": _measure_family(rule_suite, problem, injected, controls),
            "statistical": _measure_family(stats_suite, problem, injected, controls),
        }
        # collect a few sample alerts on first injected batch
        sample_alerts = {}
        for fam, suite in (("rule", rule_suite), ("statistical", stats_suite)):
            al = suite.detect(problem, injected[0][0])[:3]
            sample_alerts[fam] = [a.to_dict() for a in al]
        samples[problem] = {
            "ground_truth": {k: v for k, v in injected[0][1].items() if k in ("problem_type", "level", "rate", "n_injected", "details")},
            "rule_alerts": sample_alerts["rule"],
            "statistical_alerts": sample_alerts["statistical"],
        }
        for fam in ("rule", "statistical"):
            m = metrics[problem][fam]
            print(
                f"  {fam:11s} det={m['detection_rate']:.3f} far={m['false_alarm_rate']:.4f} "
                f"clarity={m['explanation_clarity_mean']:.2f} thr={m['throughput_rows_per_sec']:.0f} rows/s",
                flush=True,
            )
    out = {
        "module": "Project B - NYC 311 data-quality checks",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "dataset": {
            "source": table_source(),
            "n_batches": n_batches,
            "batch_size": batch_size,
            "inject_rate": rate,
            "clean_eval_pool_size": int(len(eval_clean)),
            "clean_train_sample_size": int(len(train_clean)),
            "clean_pool_summary": clean_summary,
            "cloud_vcpu_usd_per_hour_assumption": CLOUD_USD_PER_VCPU_HOUR,
            "note": "Evaluation batches sampled from the held-out 30% hash split; reference maps/models use only the 70% train split.",
        },
        "metrics": metrics,
    }
    (RESULTS_DIR / "detector_metrics.json").write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    (RESULTS_DIR / "sample_alerts.json").write_text(json.dumps(samples, indent=2, ensure_ascii=False), encoding="utf-8")
    (RESULTS_DIR / "detector_metrics.md").write_text(render_markdown(out), encoding="utf-8")
    return out


def render_markdown(out: dict[str, Any]) -> str:
    d = out["dataset"]
    lines = [
        "# Project B — rules vs statistical/ML detectors",
        "",
        f"- Generated: {out['generated_at_utc']}",
        f"- Dataset source: `{d['source']}`",
        f"- Evaluation: **{d['n_batches']} injected batches × {d['batch_size']:,} rows** per problem type, primary injection rate **{d['inject_rate']:.1%}** for row-level problems; **{d['n_batches']} clean control batches**.",
        f"- Clean eval pool: {d['clean_eval_pool_size']:,} rows (held-out hash split); clean train sample: {d['clean_train_sample_size']:,} rows.",
        "- Costs: API cost is $0 for both families; compute cost is estimated at $0.04/vCPU-hour from measured laptop throughput.",
        "",
        "| Problem | Level | Rule detect | Rule FAR | Rule clarity | Rule thr (rows/s) | Rule cost/1M | Stat detect | Stat FAR | Stat clarity | Stat thr (rows/s) | Stat cost/1M |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for p in PROBLEM_TYPES:
        m = out["metrics"][p]
        r, s = m["rule"], m["statistical"]
        def pct(x: float) -> str:
            return f"{x*100:.1f}%"
        def far_pct(x: float) -> str:
            return f"{x*100:.2f}%"
        def cost(x: Any) -> str:
            return "n/a" if x is None else f"${x:.4f}"
        lines.append(
            f"| {p.replace('_', ' ')} | {r['level']} | {pct(r['detection_rate'])} | {far_pct(r['false_alarm_rate'])} | {r['explanation_clarity_mean']:.2f} | "
            f"{r['throughput_rows_per_sec']:,.0f} | {cost(r['compute_cost_per_million_rows_usd_assumption'])} | "
            f"{pct(s['detection_rate'])} | {far_pct(s['false_alarm_rate'])} | {s['explanation_clarity_mean']:.2f} | "
            f"{s['throughput_rows_per_sec']:,.0f} | {cost(s['compute_cost_per_million_rows_usd_assumption'])} |"
        )
    lines += [
        "",
        "## Notes",
        "",
        "- Row-level metrics: detection = injected rows flagged / injected rows; FAR = clean rows flagged / clean rows (clean rows include non-injected rows inside injected batches plus all clean control batch rows).",
        "- Batch-level metrics (renamed/dropped column, column type change, date-format switch, null spike): detection = injected batches flagged / injected batches; FAR = clean control batches flagged / clean control batches.",
        "- Explanation clarity rubric (0–3): 3 = row/column + field + specific reason + expected value; 2 = precise location + reason; 1 = vague; 0 = unexplained. Values are averages over emitted alerts.",
        "- Statistical/ML models are trained only on the train split; the evaluator never fits on held-out evaluation batches.",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--eval-sample", type=int, default=240_000)
    p.add_argument("--train-sample", type=int, default=80_000)
    args = p.parse_args(argv)
    run_eval(eval_sample_n=args.eval_sample, train_sample_n=args.train_sample)
    print("wrote detector_metrics.json / .md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
