"""One-command reproduction for the Project B NYC 311 data-quality module.

Downloads the 2023 NYC 311 data if the Parquet cache is missing, profiles the raw data,
builds reference maps / clean samples, runs the rule + statistical/ML detector evaluation,
and runs the Project B tests.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PARQUET = ROOT / "project_b/data/cache/nyc311_2023.parquet"


def run(cmd: list[str], optional: bool = False) -> int:
    print(f"\n>>> {' '.join(cmd)}", flush=True)
    proc = subprocess.run(cmd, cwd=ROOT)
    if proc.returncode != 0 and not optional:
        raise SystemExit(proc.returncode)
    return proc.returncode


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skip-download", action="store_true")
    parser.add_argument("--skip-tests", action="store_true")
    parser.add_argument("--skip-profile", action="store_true")
    parser.add_argument("--skip-eval", action="store_true")
    parser.add_argument("--live-llm", action="store_true", help="run the Project B LLM review detectors live (uses API credit/free daily tokens)")
    parser.add_argument("--skip-llm", action="store_true", help="skip the LLM review/hybrid step")
    parser.add_argument("--llm-concurrency", type=int, default=4)
    parser.add_argument("--eval-sample", type=int, default=240_000)
    parser.add_argument("--train-sample", type=int, default=80_000)
    args = parser.parse_args(argv)
    py = sys.executable

    if not PARQUET.exists() and not args.skip_download:
        run([py, "project_b/data/download_nyc311.py", "--workers", "4"])
    if not args.skip_tests:
        # Run fast unit tests first; they use synthetic fixtures and need no network.
        pass
    if not args.skip_profile:
        run([py, "project_b/profiling/profile_raw.py"])
    run([py, "project_b/injector/reference.py"])
    if not args.skip_eval:
        run(
            [
                py,
                "project_b/eval/evaluate.py",
                "--eval-sample",
                str(args.eval_sample),
                "--train-sample",
                str(args.train_sample),
            ]
        )
    if not args.skip_llm:
        cache = ROOT / "project_b/results/llm_review_predictions.jsonl"
        if args.live_llm:
            run(
                [
                    py,
                    "project_b/eval/evaluate_llm.py",
                    "--live",
                    "--concurrency",
                    str(args.llm_concurrency),
                    "--eval-sample",
                    str(args.eval_sample),
                    "--train-sample",
                    str(args.train_sample),
                ]
            )
        elif cache.exists():
            run(
                [
                    py,
                    "project_b/eval/evaluate_llm.py",
                    "--recompute",
                    "--eval-sample",
                    str(args.eval_sample),
                    "--train-sample",
                    str(args.train_sample),
                ]
            )
        else:
            run(
                [
                    py,
                    "project_b/eval/evaluate_llm.py",
                    "--estimate-only",
                    "--eval-sample",
                    str(args.eval_sample),
                    "--train-sample",
                    str(args.train_sample),
                ]
            )
    if not args.skip_tests:
        run([py, "-m", "pytest", "project_b/tests", "-q"])
    print("\nProject B reproduction complete.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
