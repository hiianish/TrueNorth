"""One-command reproduction for the Rules vs LLMs assignment.

Default (offline / deterministic):
  - runs the full test suite (no network)
  - regenerates deterministic measurements (hand-coded + LLM-compiled rules, 414 cases)
  - recomputes all LLM summaries from saved raw prediction JSONL files (no API calls)
  - rebuilds the Stage 2 and Stage 3 summary tables/artifacts

With --live-llm:
  - additionally re-queries OpenAI gpt-4o-mini (structured outputs) for the Stage 3
    baseline + FY 2025-26 accuracy, determinism and parser runs (costs a small amount of API credit)

Official-calculator cross-checks open a visible Chromium window and are run on demand:
  python project_a/tests/check_official_cases.py
  python project_a/tests/check_official_cases_fy2025_26.py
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

    # Deterministic Stage 3 measurements (hand-coded + LLM-compiled, 414 cases).
    run([py, "project_a/scripts/benchmark_stage3_deterministic.py"])
    if live_llm:
        # Live structured-output LLM runs (OpenAI gpt-4o-mini fallback; paid).
        for fy, dirname in [("FY2024-25", "fy2024_25"), ("FY2025-26", "fy2025_26")]:
            outdir = f"project_a/results/structured_gpt4o_mini/{dirname}"
            run([py, "project_a/scripts/benchmark_query_time.py", "--phase", "accuracy", "--financial-year", fy,
                 "--provider", "openai", "--model", "gpt-4o-mini", "--concurrency", str(concurrency),
                 "--fresh", "--outdir", outdir])
            run([py, "project_a/scripts/benchmark_query_time.py", "--phase", "determinism", "--financial-year", fy,
                 "--provider", "openai", "--model", "gpt-4o-mini", "--concurrency", str(concurrency),
                 "--fresh", "--outdir", outdir])
        run([py, "project_a/scripts/evaluate_parser.py", "--provider", "openai", "--model", "gpt-4o-mini",
             "--concurrency", str(concurrency), "--fresh", "--outdir", "project_a/results/structured_gpt4o_mini/parser"])
        run([py, "project_a/scripts/stage3_query_time_canary.py"])
        run([py, "project_a/compiled/compile_rules_with_llm.py", "--provider", "openai", "--model", "gpt-4o-mini",
             "--rule-text", "project_a/rules/fy2025_26/rule_text.md",
             "--output", "project_a/compiled/fy2025_26_llm_written_rules_RAW.json",
             "--meta", "project_a/compiled/fy2025_26_llm_compile_call_metadata.json"])
    else:
        # Recompute summaries from saved raw predictions (no API calls).
        for fy, dirname in [("FY2024-25", "fy2024_25"), ("FY2025-26", "fy2025_26")]:
            outdir = f"project_a/results/structured_gpt4o_mini/{dirname}"
            run([py, "project_a/scripts/benchmark_query_time.py", "--phase", "recompute-accuracy",
                 "--financial-year", fy, "--outdir", outdir], optional=True)
            run([py, "project_a/scripts/benchmark_query_time.py", "--phase", "recompute-determinism",
                 "--financial-year", fy, "--outdir", outdir], optional=True)
        run([py, "project_a/scripts/evaluate_parser.py", "--recompute",
             "--outdir", "project_a/results/structured_gpt4o_mini/parser"], optional=True)
        # Stage 2 prompt-only summaries (historical reference).
        run([py, "project_a/scripts/benchmark_query_time.py", "--phase", "recompute-accuracy"], optional=True)
        run([py, "project_a/scripts/benchmark_query_time.py", "--phase", "recompute-determinism"], optional=True)
        run([py, "project_a/scripts/evaluate_parser.py", "--recompute"], optional=True)
    run([py, "project_a/scripts/summarize_stage2.py"], optional=True)
    run([py, "project_a/scripts/summarize_stage3.py"])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", choices=["a", "b", "all"], default="all")
    parser.add_argument("--live-llm", action="store_true", help="Re-query the LLM live for LLM measurements")
    parser.add_argument("--skip-tests", action="store_true")
    parser.add_argument("--concurrency", type=int, default=4)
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
            print("\n[project_b] Not implemented yet (Stages 4–5). Skipping.", flush=True)
    print("\nReproduction complete.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
