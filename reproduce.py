"""One-command reproduction for the Rules vs LLMs assignment.

Default (offline / deterministic):
  - runs the test suite (no network)
  - regenerates deterministic baseline measurements (hand-coded + LLM-compiled rules)
  - recomputes LLM measurement summaries from the saved raw prediction JSONL files
  - rebuilds the Stage 2 summary tables

With --live-llm:
  - additionally re-queries Gemini for query-time LLM accuracy, determinism repeats,
    and the 50-case parser evaluation (uses free-tier quota; slow).

Official-calculator cross-checks (project_a/tests/check_official_cases.py) are run
on demand because they open a visible browser window; the recorded evidence in
official_calculator_checks.csv is validated by the test suite.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def run(cmd: list[str], optional: bool = False) -> int:
    print(f"\n>>> {' '.join(cmd)}", flush=True)
    proc = subprocess.run(cmd, cwd=ROOT)
    if proc.returncode != 0 and not optional:
        raise SystemExit(proc.returncode)
    return proc.returncode


def reproduce_project_a(live_llm: bool, skip_tests: bool, concurrency: int) -> None:
    py = sys.executable
    if not skip_tests:
        run([py, "-m", "pytest", "project_a/tests", "-q"])
    # Deterministic baseline measurements (always live/local, fast).
    run([py, "project_a/scripts/benchmark_baseline.py"])
    if live_llm:
        run([py, "project_a/scripts/benchmark_query_time.py", "--phase", "accuracy", "--concurrency", str(concurrency)])
        run([py, "project_a/scripts/benchmark_query_time.py", "--phase", "determinism", "--concurrency", str(concurrency)])
        run([py, "project_a/scripts/evaluate_parser.py", "--concurrency", str(concurrency)])
    else:
        # Recompute summaries from raw predictions committed in project_a/results/.
        acc = ROOT / "project_a/results/query_time_baseline/accuracy_predictions.jsonl"
        det = ROOT / "project_a/results/query_time_baseline/determinism_predictions.jsonl"
        par = ROOT / "project_a/results/parser_baseline/parser_predictions.jsonl"
        if acc.exists():
            run([py, "project_a/scripts/benchmark_query_time.py", "--phase", "recompute-accuracy"], optional=True)
        if det.exists():
            run([py, "project_a/scripts/benchmark_query_time.py", "--phase", "recompute-determinism"], optional=True)
        if par.exists():
            run([py, "project_a/scripts/evaluate_parser.py", "--recompute"], optional=True)
    run([py, "project_a/scripts/summarize_stage2.py"])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", choices=["a", "b", "all"], default="all")
    parser.add_argument("--live-llm", action="store_true", help="Re-query Gemini live for LLM measurements (slow, free tier)")
    parser.add_argument("--skip-tests", action="store_true")
    parser.add_argument("--concurrency", type=int, default=3)
    args = parser.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    if args.project in ("a", "all"):
        reproduce_project_a(args.live_llm, args.skip_tests, args.concurrency)
    if args.project in ("b", "all"):
        project_b = ROOT / "project_b/reproduce_b.py"
        if project_b.exists():
            run([sys.executable, str(project_b)] + (["--live-llm"] if args.live_llm else []))
        else:
            print("\n[project_b] Not implemented yet (Stage 4-5). Skipping.", flush=True)
    print("\nReproduction complete.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
