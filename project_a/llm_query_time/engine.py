"""Query-time LLM income-tax implementation.

For EVERY request the model receives the relevant official rule text for the input's
financial year and the structured input, and must compute both regimes itself with no
tools or code execution. Output is enforced by the QueryTimeAnswer Pydantic schema at
the provider level plus client-side Pydantic validation.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from common.llm_client import LLMClient, LLMResponse
from common.prompts import load_prompt
from project_a.schemas.query_time import QueryTimeAnswer

ROOT = Path(__file__).resolve().parents[2]
RULE_TEXT_PATH = ROOT / "project_a/rules/fy2024_25/rule_text.md"
RULE_TEXT_PATHS = {
    "FY2024-25": RULE_TEXT_PATH,
    "FY2025-26": ROOT / "project_a/rules/fy2025_26/rule_text.md",
}
ASSESSMENT_YEAR_LABELS = {
    "FY2024-25": "AY 2025-26",
    "FY2025-26": "AY 2026-27",
}

PROMPT_VERSION = "query_time_v4_structured"
SYSTEM_INSTRUCTION = load_prompt("project_a/prompts/query_time_system.md")


def rule_text_for(financial_year: str) -> str:
    path = RULE_TEXT_PATHS.get(financial_year)
    if path is None:
        raise ValueError(f"Unsupported financial_year for query-time LLM: {financial_year}")
    return path.read_text(encoding="utf-8")


def build_prompt(inp: dict[str, Any], rule_text: str | None = None) -> str:
    fy = inp.get("financial_year", "FY2024-25")
    if rule_text is None:
        rule_text = rule_text_for(fy)
    ay = ASSESSMENT_YEAR_LABELS.get(fy, fy)
    # Prompt template lives in project_a/prompts/query_time_user.md.
    return load_prompt(
        "project_a/prompts/query_time_user.md",
        FINANCIAL_YEAR=fy,
        ASSESSMENT_YEAR=ay,
        RULE_TEXT=rule_text,
        INPUT_JSON=json.dumps(inp, indent=2),
    )


class QueryTimeLLMEngine:
    engine_name = "llm_query_time"
    prompt_version = PROMPT_VERSION

    def __init__(
        self,
        client: LLMClient | None = None,
        model: str | None = None,
        provider: str = "gemini",
        min_interval_s: float = 0.0,
    ):
        self.client = client or LLMClient(
            provider=provider, model=model, temperature=0.0, max_output_tokens=2048, min_interval_s=min_interval_s
        )
        self.model = self.client.model
        self.provider = self.client.provider

    def calculate_raw(self, inp: dict[str, Any], rule_text: str | None = None) -> LLMResponse:
        prompt = build_prompt(inp, rule_text=rule_text)
        # Provider-enforced structured output (strict JSON schema derived from QueryTimeAnswer).
        return self.client.generate(
            prompt, system=SYSTEM_INSTRUCTION, json_mode=True, response_schema=QueryTimeAnswer
        )

    def calculate(self, inp: dict[str, Any], rule_text: str | None = None) -> dict[str, Any]:
        resp = self.calculate_raw(inp, rule_text=rule_text)
        if not isinstance(resp.parsed, dict):
            raise ValueError(f"Query-time LLM returned non-object JSON: {resp.text[:200]}")
        return QueryTimeAnswer.model_validate(resp.parsed).model_dump()
