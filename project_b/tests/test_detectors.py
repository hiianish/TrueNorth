"""Fast tests that rule and statistical detectors catch synthetic injections."""

from __future__ import annotations

import pandas as pd

from project_b.common import BATCH_LEVEL_PROBLEMS, PROBLEM_TYPES
from project_b.detectors.rules import RuleDetectorSuite
from project_b.detectors.statistical import StatisticalDetectorSuite
from project_b.injector.injector import inject_batch
from project_b.tests.helpers import make_synthetic


def _base() -> tuple[pd.DataFrame, dict]:
    df, ref = make_synthetic(480)
    df["latitude"] = pd.to_numeric(df["latitude"])
    df["longitude"] = pd.to_numeric(df["longitude"])
    return df, ref


def test_rule_detectors_flag_injected_batches_and_ignore_clean_batch() -> None:
    df, ref = _base()
    rules = RuleDetectorSuite(ref)
    for problem in PROBLEM_TYPES:
        clean_alerts = rules.detect(problem, df)
        assert clean_alerts == [], f"{problem}: rule alerts on clean synthetic batch: {[a.reason for a in clean_alerts]}"
        injected, gt = inject_batch(df, problem, ref, seed="rule-test", rate=0.1)
        alerts = rules.detect(problem, injected)
        assert alerts, f"{problem}: rule detector missed injected batch"
        if problem not in BATCH_LEVEL_PROBLEMS:
            flagged = {r for a in alerts for r in a.row_ids}
            positives = set(gt["row_ids"])
            assert positives & flagged, f"{problem}: rule alerts {flagged} missed positives {positives}"


def test_statistical_detectors_flag_injected_batches_and_ignore_clean_batch() -> None:
    df, ref = _base()
    stats = StatisticalDetectorSuite(ref, df)
    stats._ensure_near_model()
    stats._ensure_pii_model()
    stats._ensure_contradiction_model()
    for problem in PROBLEM_TYPES:
        clean_alerts = stats.detect(problem, df)
        assert clean_alerts == [], f"{problem}: statistical alerts on clean synthetic batch: {[a.reason for a in clean_alerts]}"
        injected, gt = inject_batch(df, problem, ref, seed="stat-test", rate=0.1)
        alerts = stats.detect(problem, injected)
        assert alerts, f"{problem}: statistical detector missed injected batch"
        if problem not in BATCH_LEVEL_PROBLEMS:
            flagged = {r for a in alerts for r in a.row_ids}
            positives = set(gt["row_ids"])
            hit_rate = len(positives & flagged) / max(1, len(positives))
            assert hit_rate >= 0.5, f"{problem}: statistical detector hit rate {hit_rate:.2f}"
