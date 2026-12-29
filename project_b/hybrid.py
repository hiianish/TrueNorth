"""Hybrid pipeline helpers: candidate routing, LLM audit sampling, dedupe, severity and per-batch report.

The hybrid policy is:
- rules + statistics run on every batch;
- row-level: LLM reviews rows on which rule and statistical detectors disagree plus a deterministic
  random audit sample of un-flagged rows (0.4% default), to catch what both missed;
- batch-level: LLM reviews the batch only when the rule and statistical batch verdicts disagree.

All functions here are pure/deterministic and make no API calls.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from project_b.common import BATCH_LEVEL_PROBLEMS, PROBLEM_TYPES
from project_b.detectors.base import Alert


def _rng(seed: str) -> np.random.Generator:
    h = hashlib.blake2b(seed.encode("utf-8"), digest_size=8).digest()
    return np.random.default_rng(int.from_bytes(h, "big"))


@dataclass
class HybridPlan:
    problem_type: str
    level: str
    rule_detected: bool
    statistical_detected: bool
    rule_row_ids: list[int] = field(default_factory=list)
    statistical_row_ids: list[int] = field(default_factory=list)
    ambiguous_row_ids: list[int] = field(default_factory=list)
    audit_row_ids: list[int] = field(default_factory=list)
    llm_row_ids: list[int] = field(default_factory=list)
    llm_required: bool = False
    rationale: str = ""


def audit_rows(n_rows: int, n_audit: int, seed: str, exclude: set[int]) -> list[int]:
    """Deterministically sample n_audit rows not in exclude."""
    pool = [i for i in range(n_rows) if i not in exclude]
    if not pool or n_audit <= 0:
        return []
    rng = _rng(seed)
    k = min(n_audit, len(pool))
    chosen = rng.choice(len(pool), size=k, replace=False)
    return sorted(int(pool[int(i)]) for i in chosen)


def alert_row_ids(alerts: list[Alert]) -> set[int]:
    out: set[int] = set()
    for a in alerts:
        out.update(int(r) for r in a.row_ids)
    return out


def plan_hybrid(
    problem_type: str,
    df: pd.DataFrame,
    rule_alerts: list[Alert],
    stat_alerts: list[Alert],
    seed: str,
    audit_n: int = 20,
) -> HybridPlan:
    if problem_type not in PROBLEM_TYPES:
        raise ValueError(problem_type)
    if problem_type in BATCH_LEVEL_PROBLEMS:
        r = bool(rule_alerts)
        s = bool(stat_alerts)
        return HybridPlan(
            problem_type=problem_type,
            level="batch",
            rule_detected=r,
            statistical_detected=s,
            llm_required=(r != s),
            rationale=("batch verdicts agree; no LLM call" if r == s else "rule and statistical batch verdicts disagree; LLM reviews the batch summary"),
        )
    rset = alert_row_ids(rule_alerts)
    sset = alert_row_ids(stat_alerts)
    ambiguous = sorted(rset ^ sset)
    audit = audit_rows(len(df), audit_n, f"{seed}:audit", rset | sset)
    candidates = sorted(set(ambiguous) | set(audit))
    return HybridPlan(
        problem_type=problem_type,
        level="row",
        rule_detected=bool(rset),
        statistical_detected=bool(sset),
        rule_row_ids=sorted(rset),
        statistical_row_ids=sorted(sset),
        ambiguous_row_ids=ambiguous,
        audit_row_ids=audit,
        llm_row_ids=candidates,
        llm_required=bool(candidates),
        rationale="LLM reviews rule/stat disagreement rows plus a deterministic random audit sample",
    )


def severity_for(alert: Alert) -> str:
    high_risk = {
        "renamed_or_dropped_column", "column_type_change", "date_format_switch", "lat_lon_swapped",
        "closed_before_created", "zip_borough_mismatch", "complaint_descriptor_mismatch",
        "resolution_status_contradiction", "pii_in_free_text",
    }
    if alert.confidence >= 0.9:
        return "high"
    if alert.confidence >= 0.65:
        return "medium" if alert.problem_type not in high_risk else "high"
    return "low"


def merge_hybrid_alerts(
    problem_type: str,
    rule_alerts: list[Alert],
    stat_alerts: list[Alert],
    llm_alerts: list[Alert],
) -> list[Alert]:
    """Deduplicate alerts across layers, keep highest confidence, add layer + severity evidence."""
    tagged: list[tuple[str, Alert]] = []
    for layer, alerts in (("rule", rule_alerts), ("statistical", stat_alerts), ("llm", llm_alerts)):
        for a in alerts:
            tagged.append((layer, a))
    if not tagged:
        return []
    out: list[Alert] = []
    if problem_type in BATCH_LEVEL_PROBLEMS:
        by_col: dict[str, list[tuple[str, Alert]]] = {}
        for layer, a in tagged:
            key = ",".join(a.columns) if a.columns else ""
            by_col.setdefault(key, []).append((layer, a))
        for key, items in by_col.items():
            top_layer, top = max(items, key=lambda x: x[1].confidence)
            cols = sorted({c for _, a in items for c in a.columns})
            layers = sorted({layer for layer, _ in items})
            ev = dict(top.evidence or {})
            ev.update({"layers": layers, "component_reasons": {layer: a.reason for layer, a in items}, "severity": severity_for(top)})
            out.append(
                Alert(
                    problem_type=problem_type,
                    detector="hybrid",
                    level="batch",
                    row_ids=[],
                    columns=cols,
                    confidence=float(top.confidence),
                    reason=top.reason,
                    evidence=ev,
                )
            )
        return out
    by_row: dict[int, list[tuple[str, Alert]]] = {}
    for layer, a in tagged:
        for rid in a.row_ids:
            by_row.setdefault(int(rid), []).append((layer, a))
    for rid in sorted(by_row):
        items = by_row[rid]
        top_layer, top = max(items, key=lambda x: x[1].confidence)
        cols = sorted({c for _, a in items for c in a.columns})
        layers = sorted({layer for layer, _ in items})
        ev = dict(top.evidence or {})
        ev.update({"layers": layers, "component_reasons": {layer: a.reason for layer, a in items}, "severity": severity_for(top)})
        out.append(
            Alert(
                problem_type=problem_type,
                detector="hybrid",
                level="row",
                row_ids=[rid],
                columns=cols,
                confidence=float(top.confidence),
                reason=top.reason,
                evidence=ev,
            )
        )
    return out


def batch_report(problem_type: str, alerts: list[Alert]) -> dict[str, Any]:
    """Per-batch report summary: counts by severity/column and a deduplicated alert list."""
    by_severity: dict[str, int] = {"high": 0, "medium": 0, "low": 0}
    columns: dict[str, int] = {}
    for a in alerts:
        sev = str((a.evidence or {}).get("severity") or severity_for(a))
        by_severity[sev] = by_severity.get(sev, 0) + 1
        for c in a.columns:
            columns[c] = columns.get(c, 0) + 1
    return {
        "problem_type": problem_type,
        "n_alerts": len(alerts),
        "by_severity": by_severity,
        "by_column": columns,
        "alerts": [a.to_dict() for a in alerts],
    }
