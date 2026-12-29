"""Pydantic structured-output schema for Project B LLM data-quality review."""

from __future__ import annotations

from pydantic import BaseModel, Field


class LLMAlert(BaseModel):
    row_id: int | None = Field(
        description="Row id from the provided rows for row-level problems; null for batch-level alerts."
    )
    column: str | None = Field(
        default=None, description="Affected column name if the problem is tied to one column; otherwise null."
    )
    confidence: float = Field(ge=0.0, le=1.0, description="Confidence from 0 to 1 that this alert is real.")
    reason: str = Field(description="Short specific reason naming the observed values or pattern.")
    evidence: str | None = Field(
        default=None, description="Optional short evidence (observed values, comparison to context)."
    )


class LLMReviewAnswer(BaseModel):
    """One review response for a single problem type on a single batch / review panel."""

    problem_detected: bool = Field(
        description="True if this problem type is present in the reviewed rows/batch, otherwise false."
    )
    alerts: list[LLMAlert] = Field(
        description="One alert per flagged row for row-level problems, or one batch alert for batch-level problems. Empty if nothing is wrong."
    )
    notes: str | None = Field(default=None, description="Optional short notes; otherwise null.")
