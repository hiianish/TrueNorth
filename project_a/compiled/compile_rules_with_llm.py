"""LLM-compiled rules (Implementation C): compile official rule text into executable JSON.

The LLM reads ONLY the rule text and a target schema description, and returns a JSON
rule configuration. We review the output against the official text, record the review,
and the deterministic interpreter runs the reviewed JSON with no LLM at runtime.

Usage:
    python project_a/compiled/compile_rules_with_llm.py \
        --rule-text project_a/rules/fy2024_25/rule_text.md \
        --output project_a/compiled/fy2024_25_llm_written_rules_RAW.json \
        --meta project_a/compiled/fy2024_25_llm_compile_call_metadata.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from common.llm_client import LLMClient  # noqa: E402
from common.prompts import load_prompt  # noqa: E402
from project_a.schemas.compiled_rules import CompiledRules  # noqa: E402

PROMPT_VERSION = "compile_v2_structured"


def compile_rules(
    rule_text_path: Path,
    output_path: Path,
    meta_path: Path,
    model: str | None = None,
    provider: str = "gemini",
    temperature: float = 0.0,
) -> dict[str, Any]:
    rule_text = rule_text_path.read_text(encoding="utf-8")
    client = LLMClient(provider=provider, model=model, temperature=temperature, max_output_tokens=4096)
    # Prompt templates live in project_a/prompts/compile_rules_system.md + compile_rules_user.md.
    system = load_prompt("project_a/prompts/compile_rules_system.md")
    prompt = load_prompt("project_a/prompts/compile_rules_user.md", RULE_TEXT=rule_text)
    # Provider-enforced structured output using the CompiledRules Pydantic schema, then Pydantic validation.
    resp = client.generate(prompt, system=system, json_mode=True, response_schema=CompiledRules)
    if not isinstance(resp.parsed, dict):
        raise RuntimeError("LLM did not return a valid structured rule object")
    # Normalize clause-id separators; schema guarantees structure, review still checks values.
    def _normalize(value: Any) -> Any:
        if isinstance(value, str):
            return value.replace(" | ", ";")
        if isinstance(value, list):
            return [_normalize(v) for v in value]
        if isinstance(value, dict):
            return {k: _normalize(v) for k, v in value.items()}
        return value

    parsed = _normalize(resp.parsed)
    CompiledRules.model_validate(parsed)  # final Pydantic validation before saving
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(parsed, indent=2), encoding="utf-8")
    meta = {
        "provider": resp.provider,
        "model": resp.model,
        "prompt_version": PROMPT_VERSION,
        "temperature": temperature,
        "schema_enforced": resp.schema_enforced,
        "schema_name": resp.schema_name,
        "prompt_tokens": resp.prompt_tokens,
        "completion_tokens": resp.completion_tokens,
        "total_tokens": resp.total_tokens,
        "latency_s": resp.latency_s,
        "attempts": resp.attempts,
        "finish_reason": resp.finish_reason,
        "rule_text_path": str(rule_text_path),
        "output_path": str(output_path),
        "raw_text": resp.text,
        "raw_usage": resp.raw_usage,
    }
    meta_path.parent.mkdir(parents=True, exist_ok=True)
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(
        f"Compiled rules: model={resp.model} tokens={resp.prompt_tokens}+{resp.completion_tokens} "
        f"latency={resp.latency_s:.2f}s attempts={resp.attempts} -> {output_path}"
    )
    return meta


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rule-text", type=Path, default=ROOT / "project_a/rules/fy2024_25/rule_text.md")
    parser.add_argument("--output", type=Path, default=ROOT / "project_a/compiled/fy2024_25_llm_written_rules_RAW.json")
    parser.add_argument("--meta", type=Path, default=ROOT / "project_a/compiled/fy2024_25_llm_compile_call_metadata.json")
    parser.add_argument("--provider", choices=["gemini", "openai"], default="gemini")
    parser.add_argument("--model", default=None)
    parser.add_argument("--temperature", type=float, default=0.0)
    args = parser.parse_args(argv)
    compile_rules(args.rule_text, args.output, args.meta, model=args.model, provider=args.provider, temperature=args.temperature)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
