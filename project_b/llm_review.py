"""Project B LLM review detector (structured output, no training).

Builds a compact context for one problem type on one batch/row panel and asks the LLM for
LLMReviewAnswer alerts. No API call happens at import time or during prompt building.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd

from common.llm_client import LLMClient, LLMResponse
from common.prompts import load_prompt
from project_b.common import (
    CORE_COLUMNS,
    EMAIL_RE,
    ISO_DATE_RE,
    PHONE_RE,
    PROBLEM_TYPES,
    SLASH_DATE_RE,
    parse_date_series,
)
from project_b.detectors.base import Alert
from project_b.schemas.llm_review import LLMReviewAnswer

PROMPT_VERSION = "project_b_llm_review_v1_structured"
DEFAULT_PROVIDER = "openai"
DEFAULT_MODEL = "gpt-4o-mini"
MAX_OUTPUT_TOKENS = 1600

# Problem-specific row fields shown to the LLM (row-level problems only).
ROW_FIELDS: dict[str, list[str]] = {
    "lat_lon_swapped": ["latitude", "longitude"],
    "closed_before_created": ["created_date", "closed_date"],
    "zip_borough_mismatch": ["incident_zip", "borough"],
    "complaint_descriptor_mismatch": ["complaint_type", "descriptor"],
    "resolution_status_contradiction": ["status", "resolution_description"],
    "pii_in_free_text": ["descriptor", "resolution_description"],
    "exact_duplicates": [
        "created_date", "complaint_type", "descriptor", "incident_zip", "borough",
        "status", "resolution_description", "latitude", "longitude",
    ],
    "near_duplicates": [
        "created_date", "complaint_type", "descriptor", "incident_zip", "borough",
        "resolution_description",
    ],
}

TRUNCATE_FIELDS = {
    "resolution_description": 220,
    "descriptor": 100,
    "descriptor_2": 60,
    "created_date": 32,
    "closed_date": 32,
    "unique_key": 32,
}


@dataclass
class ReviewPrompt:
    problem_type: str
    system: str
    user: str
    row_ids: list[int]
    prompt_chars: int
    estimated_prompt_tokens: int


@dataclass
class LLMReviewResult:
    problem_type: str
    alerts: list[Alert] = field(default_factory=list)
    response: LLMResponse | None = None
    parsed: dict[str, Any] | None = None
    error: str | None = None
    row_ids: list[int] = field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    latency_s: float = 0.0
    model: str = ""
    provider: str = ""
    schema_enforced: bool = False
    schema_name: str | None = None
    attempts: int = 0
    invalid_row_ids: list[int] = field(default_factory=list)
    raw_text: str = ""


def _clean_value(col: str, value: Any) -> Any:
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if isinstance(value, float) and math.isnan(value):
            return None
        return value
    s = str(value)
    limit = TRUNCATE_FIELDS.get(col)
    if limit and len(s) > limit:
        s = s[:limit] + "…"
    return s


def _row_dict(df: pd.DataFrame, row_id: int, fields: list[str]) -> dict[str, Any]:
    out: dict[str, Any] = {"row_id": int(row_id)}
    for col in fields:
        if col in df.columns:
            out[col] = _clean_value(col, df.at[row_id, col])
    return out


def _batch_context(problem: str, df: pd.DataFrame, reference: dict[str, Any]) -> dict[str, Any]:
    ctx: dict[str, Any] = {"batch_rows": int(len(df))}
    if problem == "renamed_or_dropped_column":
        expected = list(reference.get("columns") or CORE_COLUMNS)
        actual = list(df.columns)
        extra = [c for c in actual if c not in expected]
        missing = [c for c in expected if c not in actual]
        samples = {c: [str(v)[:60] for v in df[c].dropna().head(3).tolist()] for c in extra[:6]}
        ctx.update({"expected_columns": expected, "actual_columns": actual, "missing_columns": missing, "extra_columns": extra, "extra_column_samples": samples})
    elif problem == "column_type_change":
        info = {}
        for c in ("latitude", "longitude"):
            if c in df.columns:
                vals = [None if pd.isna(v) else str(v)[:30] for v in df[c].head(4).tolist()]
                info[c] = {"dtype": str(df[c].dtype), "sample_values": vals}
        ctx.update({"expected_types": {"latitude": "numeric float", "longitude": "numeric float"}, "actual_columns": info})
    elif problem == "date_format_switch":
        n = len(df)
        if n:
            idxs = sorted({int(round(i * (n - 1) / 29)) for i in range(30)})
            samples = [{"row_id": int(i), "created_date": _clean_value("created_date", df.at[i, "created_date"])} for i in idxs]
        else:
            samples = []
        ctx.update({"sampled_created_dates_in_row_order": samples})
    elif problem == "null_spike_agency":
        cols = ["closed_date", "incident_zip", "descriptor", "resolution_description", "latitude", "longitude"]
        cols = [c for c in cols if c in df.columns]
        base_agency = reference.get("agency_null_rates", {})
        base_global = reference.get("global_null_rates", {})
        agencies = df["agency"].astype("string").fillna("(missing)")
        counts = agencies.value_counts().head(15)
        summary = []
        for agency, n in counts.items():
            sub = df.loc[agencies == agency]
            n_int = int(n)
            null_rates = {c: round(float(sub[c].astype("string").fillna("").str.strip().eq("").mean()), 4) for c in cols}
            null_counts = {c: int(sub[c].astype("string").fillna("").str.strip().eq("").sum()) for c in cols}
            base_rates = {c: round(float((base_agency.get(str(agency)) or {}).get(c, base_global.get(c, 0.0))), 4) for c in cols}
            summary.append({"agency": str(agency), "rows": n_int, "null_counts": null_counts, "null_rates": null_rates, "baseline_null_rates": base_rates})
        ctx.update({"columns": cols, "global_baseline_null_rates": {c: round(float(base_global.get(c, 0.0)), 4) for c in cols}, "agency_summary": summary})
    return ctx


def build_review_prompt(
    problem_type: str,
    df: pd.DataFrame,
    row_ids: list[int],
    reference: dict[str, Any],
    review_scope: str = "batch review",
) -> ReviewPrompt:
    if problem_type not in PROBLEM_TYPES:
        raise ValueError(f"unknown problem_type: {problem_type}")
    guidance = load_prompt(f"project_b/prompts/guidance/{problem_type}.md")
    system = load_prompt("project_b/prompts/llm_review_system.md")
    ctx = _batch_context(problem_type, df, reference)
    fields = ROW_FIELDS.get(problem_type)
    if fields is None:
        rows_text = "(none - batch-level review)"
    else:
        rows = [_row_dict(df, int(i), fields) for i in row_ids if 0 <= int(i) < len(df)]
        rows_text = "\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in rows) if rows else "(none)"
    user = load_prompt(
        "project_b/prompts/llm_review_user.md",
        PROBLEM_TYPE=problem_type,
        GUIDANCE=guidance.strip(),
        REVIEW_SCOPE=review_scope,
        BATCH_CONTEXT=json.dumps(ctx, ensure_ascii=False, separators=(",", ":")),
        ROWS_JSONL=rows_text,
    )
    prompt_chars = len(system) + len(user)
    est_tokens = int(math.ceil(prompt_chars / 4.0))
    return ReviewPrompt(problem_type=problem_type, system=system, user=user, row_ids=sorted(int(i) for i in row_ids), prompt_chars=prompt_chars, estimated_prompt_tokens=est_tokens)


def _alerts_from_answer(problem_type: str, parsed: dict[str, Any], allowed_row_ids: set[int]) -> tuple[list[Alert], list[int]]:
    answer = LLMReviewAnswer.model_validate(parsed)
    is_batch = problem_type not in ROW_FIELDS
    alerts: list[Alert] = []
    invalid: list[int] = []
    default_cols = ROW_FIELDS.get(problem_type, [])
    for item in answer.alerts:
        cols = [item.column] if item.column else ([default_cols[0]] if default_cols else [])
        if is_batch:
            alerts.append(
                Alert(
                    problem_type=problem_type,
                    detector="llm",
                    level="batch",
                    row_ids=[],
                    columns=cols,
                    confidence=float(item.confidence),
                    reason=item.reason,
                    evidence={"llm_evidence": item.evidence, "llm_confidence": float(item.confidence)},
                )
            )
        else:
            if item.row_id is None or int(item.row_id) not in allowed_row_ids:
                if item.row_id is not None:
                    invalid.append(int(item.row_id))
                continue
            alerts.append(
                Alert(
                    problem_type=problem_type,
                    detector="llm",
                    level="row",
                    row_ids=[int(item.row_id)],
                    columns=cols,
                    confidence=float(item.confidence),
                    reason=item.reason,
                    evidence={"llm_evidence": item.evidence, "llm_confidence": float(item.confidence)},
                )
            )
    if is_batch and answer.problem_detected and not alerts:
        alerts.append(
            Alert(
                problem_type=problem_type,
                detector="llm",
                level="batch",
                row_ids=[],
                columns=[],
                confidence=0.7,
                reason=(answer.notes or "LLM reported the problem present in the batch."),
                evidence={"llm_evidence": answer.notes, "llm_confidence": 0.7},
            )
        )
    # deduplicate row-level row ids, keeping highest confidence
    if not is_batch:
        best: dict[int, Alert] = {}
        for a in alerts:
            rid = a.row_ids[0]
            if rid not in best or a.confidence > best[rid].confidence:
                best[rid] = a
        alerts = [best[k] for k in sorted(best)]
    return alerts, invalid


def run_review_prompt(problem_type: str, prompt: ReviewPrompt, client: Any) -> LLMReviewResult:
    """Execute one already-built review prompt through a client (real or mock)."""
    result = LLMReviewResult(problem_type=problem_type, row_ids=prompt.row_ids)
    try:
        resp: LLMResponse = client.generate(
            prompt.user,
            system=prompt.system,
            json_mode=True,
            response_schema=LLMReviewAnswer,
        )
    except Exception as exc:  # noqa: BLE001
        result.error = f"{type(exc).__name__}: {exc}"
        return result
    result.response = resp
    result.prompt_tokens = int(resp.prompt_tokens or 0)
    result.completion_tokens = int(resp.completion_tokens or 0)
    result.total_tokens = int(resp.total_tokens or 0)
    result.latency_s = float(resp.latency_s or 0.0)
    result.model = resp.model
    result.provider = resp.provider
    result.schema_enforced = bool(resp.schema_enforced)
    result.schema_name = resp.schema_name
    result.attempts = int(resp.attempts or 0)
    result.raw_text = resp.text or ""
    if not isinstance(resp.parsed, dict):
        result.error = "LLM did not return a JSON object"
        return result
    try:
        result.parsed = LLMReviewAnswer.model_validate(resp.parsed).model_dump()
        alerts, invalid = _alerts_from_answer(problem_type, result.parsed, set(prompt.row_ids))
        result.alerts = alerts
        result.invalid_row_ids = invalid
    except Exception as exc:  # noqa: BLE001
        result.error = f"answer validation failed: {type(exc).__name__}: {exc}"
    return result


def alerts_from_parsed(problem_type: str, parsed: dict[str, Any], allowed_row_ids: set[int]) -> tuple[list[Alert], list[int]]:
    """Public wrapper to turn a validated LLMReviewAnswer dict into Alert objects."""
    return _alerts_from_answer(problem_type, parsed, allowed_row_ids)


class LLMReviewDetector:
    """Structured-output LLM review detector for Project B.

    Pass a mock/client object in tests to avoid any real API initialization/call.
    """

    def __init__(
        self,
        client: Any | None = None,
        provider: str = DEFAULT_PROVIDER,
        model: str | None = None,
        max_output_tokens: int = MAX_OUTPUT_TOKENS,
        max_attempts: int = 4,
    ):
        self.client = client
        self.provider = provider
        self.model = model or DEFAULT_MODEL
        self.max_output_tokens = max_output_tokens
        self.max_attempts = max_attempts

    def _get_client(self) -> Any:
        if self.client is not None:
            return self.client
        self.client = LLMClient(
            provider=self.provider,
            model=self.model,
            temperature=0.0,
            max_output_tokens=self.max_output_tokens,
            max_attempts=self.max_attempts,
        )
        return self.client

    def review(
        self,
        problem_type: str,
        df: pd.DataFrame,
        row_ids: list[int],
        reference: dict[str, Any],
        review_scope: str = "batch review",
    ) -> LLMReviewResult:
        prompt = build_review_prompt(problem_type, df, row_ids, reference, review_scope=review_scope)
        return run_review_prompt(problem_type, prompt, self._get_client())
