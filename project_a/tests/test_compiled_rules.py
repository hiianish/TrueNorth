"""Tests for Implementation C (LLM-compiled rules, deterministic runtime)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from project_a.compiled import compile_rules_with_llm as compile_module
from project_a.engine.compiled_runtime import COMPILED_RULES_DIR, CompiledRulesEngine
from project_a.engine.hand_coded import HandCodedEngine
from project_a.engine.schema import TaxInput
from project_a.tests.oracle import EXPECTED_FIELDS

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
CASES = json.loads((HERE / "test_cases.json").read_text(encoding="utf-8"))["cases"]
COMPILED = CompiledRulesEngine()
HAND = HandCodedEngine()


def test_compiled_config_exists_and_is_reviewed_copy() -> None:
    raw = ROOT / "project_a/compiled/fy2024_25_llm_written_rules_RAW.json"
    reviewed = COMPILED_RULES_DIR / "fy2024_25_llm_written_rules_REVIEWED.json"
    assert raw.exists() and reviewed.exists()
    assert (ROOT / "project_a/compiled/fy2024_25_hand_review_of_llm_written_rules.md").exists()
    raw_json = json.loads(raw.read_text(encoding="utf-8"))
    rev_json = json.loads(reviewed.read_text(encoding="utf-8"))
    # Key semantic fields equal after review normalization (padding of "0.00" is numeric equivalence).
    assert float(raw_json["standard_deduction"]["new"]) == rev_json["standard_deduction"]["new"] == 75000
    assert [float(x["rate"]) for x in raw_json["new_slabs"]] == [float(x["rate"]) for x in rev_json["new_slabs"]]
    assert raw_json["rebate"]["new"]["income_limit"] == rev_json["rebate"]["new"]["income_limit"] == 700000


def test_compiled_matches_hand_coded_numerically_for_all_config_values() -> None:
    comp = COMPILED._configs["FY2024-25"]
    hand = HAND._configs["FY2024-25"]

    def numeric_equal(a, b, path=""):
        if isinstance(a, bool) or isinstance(b, bool):
            assert a == b, path
        elif isinstance(a, (int, float)) or isinstance(b, (int, float)):
            assert float(a) == float(b), f"{path}: {a} != {b}"
        elif isinstance(a, dict) and isinstance(b, dict):
            # sources differ in form (documentation only)
            keys = set(a) & set(b)
            for k in keys:
                if k in ("sources", "clause_id", "clause_ids", "marginal_relief_clause_id", "new_regime_disallowances_clause_id", "rounding"):
                    continue
                numeric_equal(a[k], b[k], f"{path}/{k}")
        elif isinstance(a, list) and isinstance(b, list):
            assert len(a) == len(b), path
            for i, (x, y) in enumerate(zip(a, b)):
                numeric_equal(x, y, f"{path}[{i}]")

    numeric_equal(comp, hand)
    # Rebate / surcharge rules
    for regime in ("old", "new"):
        for key in ("income_limit", "max_rebate", "marginal_relief"):
            assert comp["rebate"][regime][key] == hand["rebate"][regime][key]
        assert len(comp["surcharge"][regime]) == len(hand["surcharge"][regime])
        for cb, hb in zip(comp["surcharge"][regime], hand["surcharge"][regime]):
            assert cb["above"] == hb["above"] and float(cb["rate"]) == float(hb["rate"])


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_compiled_engine_matches_expected(case: dict) -> None:
    result = COMPILED.calculate(case["input"])
    expected = case["expected"]
    assert result.engine == "llm_compiled_rules"
    assert result.recommended_regime == expected["recommended_regime"]
    assert result.savings == expected["savings"]
    for field in EXPECTED_FIELDS:
        assert getattr(result.old_regime, field) == expected["old"][field], f"old.{field} {case['id']}"
        assert getattr(result.new_regime, field) == expected["new"][field], f"new.{field} {case['id']}"


def test_compiled_runtime_is_offline_no_llm_import_at_call() -> None:
    # The runtime module must not call the LLM client: monkeypatch LLMClient.generate to explode.
    import common.llm_client as llm_client

    original = llm_client.LLMClient.generate

    def boom(*args, **kwargs):  # pragma: no cover
        raise AssertionError("LLM must not be called at compiled-rule runtime")

    llm_client.LLMClient.generate = boom
    try:
        r = COMPILED.calculate({"financial_year": "FY2024-25", "gross_salary": 1_500_000})
        assert r.new_regime.total_tax_liability == 0 or r.new_regime.total_tax_liability > 0
    finally:
        llm_client.LLMClient.generate = original


def test_compile_prompt_uses_rule_text_only_and_records_cost() -> None:
    meta = json.loads((ROOT / "project_a/compiled/fy2024_25_llm_compile_call_metadata.json").read_text(encoding="utf-8"))
    assert meta["model"]
    assert meta["provider"] == "gemini"
    assert meta["prompt_tokens"] > 500 and meta["completion_tokens"] > 200
    assert meta["latency_s"] > 0
    assert meta["raw_text"]
    # The compile prompt asks only for the documented schema fields.
    assert "new_slabs" in compile_module.SCHEMA_SPEC and "surcharge" in compile_module.SCHEMA_SPEC
    assert "Do not use outside memory" in compile_module.SCHEMA_SPEC
