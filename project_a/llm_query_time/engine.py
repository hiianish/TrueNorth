"""Query-time LLM income-tax implementation.

For EVERY request the model receives the relevant official rule text (FY 2024-25
baseline) and the structured input, and must compute both regimes itself with no
tools or code execution. Used to measure accuracy, determinism, latency, cost and
traceability versus the deterministic engines.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from common.llm_client import LLMClient, LLMResponse

ROOT = Path(__file__).resolve().parents[2]
RULE_TEXT_PATH = ROOT / "project_a/rules/fy2024_25/rule_text.md"

PROMPT_VERSION = "query_time_v1"

SYSTEM_INSTRUCTION = """You are a precise Indian income-tax calculator for resident salaried individuals.
Read the official rule text provided in the user message and apply it EXACTLY to the input JSON.
Do not use any outside knowledge, tools, or code. Compute both the old regime and the new regime.
Follow every threshold, cap, marginal-relief and rounding instruction in the rule text.
Show your arithmetic only through the required JSON fields; do not add prose outside JSON."""

OUTPUT_SPEC = """Return ONE JSON object with EXACTLY this structure:
{
  "old": {
    "hra_exemption": <int>, "standard_deduction": <int>, "home_loan_interest_deduction": <int>,
    "chapter_via_total": <int>, "total_income": <int>,
    "income_tax_before_rebate": <int>, "rebate_87a": <int>, "income_tax_after_rebate": <int>,
    "surcharge": <int>, "cess": <int>, "total_tax_liability": <int>,
    "citations": {
      "hra_exemption": "<clause id from [CLAUSE: ...] tags>",
      "standard_deduction": "<clause id>",
      "home_loan_interest_deduction": "<clause id>",
      "chapter_via_total": "<clause id>",
      "total_income": "<clause id>",
      "income_tax_before_rebate": "<clause id>",
      "rebate_87a": "<clause id>",
      "income_tax_after_rebate": "<clause id>",
      "surcharge": "<clause id>",
      "cess": "<clause id>",
      "total_tax_liability": "<clause id>"
    }
  },
  "new": { same keys as old },
  "recommended_regime": "old" or "new",
  "savings": <int, absolute difference in total tax liability>,
  "reasons": ["short explanation of why the recommended regime is cheaper"]
}

Rules for the output:
- Every monetary value is an integer number of rupees after the line-level rounding described in the rule text.
- Use 0 for any exemption/deduction not available in that regime or not claimed.
- citations must be clause IDs exactly as they appear inside [CLAUSE: ...] tags in the rule text (join multiple with ';').
- recommended_regime: lower total_tax_liability; on an exact tie choose "new".
"""


def build_prompt(inp: dict[str, Any], rule_text: str | None = None) -> str:
    if rule_text is None:
        rule_text = RULE_TEXT_PATH.read_text(encoding="utf-8")
    return (
        "=== OFFICIAL RULE TEXT (FY 2024-25 / AY 2025-26) ===\n"
        f"{rule_text}\n"
        "=== END RULE TEXT ===\n\n"
        "=== INPUT (structured, annual amounts in whole rupees) ===\n"
        f"{json.dumps(inp, indent=2)}\n"
        "=== END INPUT ===\n\n"
        f"{OUTPUT_SPEC}"
    )


class QueryTimeLLMEngine:
    engine_name = "llm_query_time"
    prompt_version = PROMPT_VERSION

    def __init__(self, client: LLMClient | None = None, model: str | None = None, min_interval_s: float = 0.0):
        self.client = client or LLMClient(provider="gemini", model=model, temperature=0.0, max_output_tokens=2048, min_interval_s=min_interval_s)
        self.model = self.client.model

    def calculate_raw(self, inp: dict[str, Any], rule_text: str | None = None) -> LLMResponse:
        prompt = build_prompt(inp, rule_text=rule_text)
        return self.client.generate(prompt, system=SYSTEM_INSTRUCTION, json_mode=True)

    def calculate(self, inp: dict[str, Any], rule_text: str | None = None) -> dict[str, Any]:
        resp = self.calculate_raw(inp, rule_text=rule_text)
        if not isinstance(resp.parsed, dict):
            raise ValueError(f"Query-time LLM returned non-object JSON: {resp.text[:200]}")
        return resp.parsed
