"""Shared alert model + explanation-clarity rubric for Project B detectors."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class Alert:
    problem_type: str
    detector: str  # "rule" | "statistical" | "llm" | "hybrid"
    level: str  # "row" | "batch"
    row_ids: list[int] = field(default_factory=list)
    columns: list[str] = field(default_factory=list)
    confidence: float = 1.0
    reason: str = ""
    evidence: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def clarity_score(alert: Alert) -> int:
    """Rubric 0-3: 3 = row/column + field + specific reason + expected value; 2 = precise location + reason; 1 = batch/vague; 0 = unexplained."""
    has_location = bool(alert.row_ids) or bool(alert.columns)
    has_field = bool(alert.columns)
    has_reason = bool(alert.reason and len(alert.reason.strip()) >= 8)
    ev = alert.evidence or {}
    keys = {str(k).lower() for k in ev}
    has_expected = any(
        k in keys
        for k in ("expected", "expected_type", "expected_bounds", "expected_borough", "expected_value", "baseline", "threshold", "expected_status_phrases", "allowed_columns")
    )
    if alert.level == "row" and alert.row_ids and has_field and has_reason and has_expected:
        return 3
    if has_location and has_reason:
        return 2
    if has_reason:
        return 1
    return 0


def alert_dicts(alerts: list[Alert]) -> list[dict[str, Any]]:
    return [a.to_dict() for a in alerts]
