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

SCHEMA_SPEC = r"""
Return ONE JSON object with EXACTLY this structure (all keys required):

{
  "version": "rules-v1",
  "financial_year": "FY2024-25",
  "assessment_year": "AY2025-26",
  "sources": ["<short source strings from the rule text>"],
  "standard_deduction": {"old": <int>, "new": <int>, "clause_id": "<clause ids>"},
  "old_slabs": {
    "below60": [{"up_to": <int or null>, "rate": "<decimal string>"}, ...],
    "senior60to79": [...],
    "super_senior80plus": [...]
  },
  "new_slabs": [{"up_to": <int or null>, "rate": "<decimal string>"}, ...],
  "slab_clause_ids": {"old": "<clause ids>", "new": "<clause ids>"},
  "new_regime_disallowances_clause_id": "<clause id>",
  "hra": {
    "clause_id": "<clause id>",
    "metro_percent": "<decimal string>",
    "non_metro_percent": "<decimal string>",
    "rent_base_percent": "<decimal string>"
  },
  "deductions": {
    "80c_cap": <int>, "80c_clause_id": "<clause id>",
    "80ccd_1b_cap": <int>, "80ccd_1b_clause_id": "<clause id>",
    "80d_self_family_cap": <int>,
    "80d_self_family_senior_cap": <int>,
    "80d_parents_cap": <int>,
    "80d_parents_senior_cap": <int>,
    "80d_preventive_cap": <int>,
    "80d_clause_id": "<clause id>",
    "home_loan_interest_cap": <int>,
    "home_loan_clause_id": "<clause id>"
  },
  "rebate": {
    "old": {"income_limit": <int>, "max_rebate": <int>, "marginal_relief": <true|false>, "clause_id": "<clause id>"},
    "new": {"income_limit": <int>, "max_rebate": <int>, "marginal_relief": <true|false>, "clause_id": "<clause id>"}
  },
  "surcharge": {
    "old": [{"above": <int>, "rate": "<decimal string>"}, ...],
    "new": [{"above": <int>, "rate": "<decimal string>"}, ...],
    "clause_id": "<clause id>",
    "marginal_relief_clause_id": "<clause id>"
  },
  "cess": {"rate": "<decimal string>", "clause_id": "<clause id>"},
  "rounding": {"mode": "half_up_rupee_per_line", "clause_id": "<clause id>"}
}

Rules for filling it:
- Read ONLY the RULE TEXT provided. Do not use outside memory.
- All monetary amounts are plain integers in rupees (no commas, no currency symbol).
- All percentages/rates are decimal strings: 5% -> "0.05", 50% -> "0.50", 4% -> "0.04".
- Slab arrays are ordered from lowest to highest income. `up_to` is the inclusive upper bound of the band; the last band has `up_to`: null.
- Surcharge `above` is the total-income threshold that must be EXCEEDED for that rate to apply (e.g., above 5000000 -> 10%).
- `marginal_relief` for a rebate is true only if the rule text gives marginal relief above the income limit.
- `clause_id` values must be taken from the [CLAUSE: ...] tags in the rule text (join multiple tags with ';' where several clauses apply to one field).
- `version` is "rules-v1" for FY2024-25.
- Output strict JSON only (no markdown, no explanation).
"""


def compile_rules(rule_text_path: Path, output_path: Path, meta_path: Path, model: str | None = None, temperature: float = 0.0) -> dict[str, Any]:
    rule_text = rule_text_path.read_text(encoding="utf-8")
    client = LLMClient(provider="gemini", model=model, temperature=temperature, max_output_tokens=4096)
    prompt = (
        "Compile the following official income-tax rule text into the JSON rule configuration.\n\n"
        "=== RULE TEXT START ===\n"
        f"{rule_text}\n"
        "=== RULE TEXT END ===\n\n"
        f"{SCHEMA_SPEC}"
    )
    resp = client.generate(prompt, json_mode=True)
    if not isinstance(resp.parsed, dict):
        raise RuntimeError("LLM did not return a JSON object")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(resp.parsed, indent=2), encoding="utf-8")
    meta = {
        "provider": resp.provider,
        "model": resp.model,
        "temperature": temperature,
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
    parser.add_argument("--model", default=None)
    parser.add_argument("--temperature", type=float, default=0.0)
    args = parser.parse_args(argv)
    compile_rules(args.rule_text, args.output, args.meta, model=args.model, temperature=args.temperature)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
