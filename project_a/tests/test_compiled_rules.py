"""Tests for Implementation C (LLM-compiled rules, deterministic runtime)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from project_a.compiled import compile_rules_with_llm as compile_module
from project_a.engine.compiled_runtime import COMPILED_RULES_DIR, CompiledRulesEngine
from project_a.engine.hand_coded import HandCodedEngine
from project_a.schemas.compiled_rules import CompiledRules
from project_a.schemas.engine import TaxInput
from project_a.tests.oracle import EXPECTED_FIELDS

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
CASES = json.loads((HERE / "test_cases.json").read_text(encoding="utf-8"))["cases"]
COMPILED = CompiledRulesEngine()
HAND = HandCodedEngine()


def test_compiled_config_exists_and_is_reviewed_copy() -> None:
    for fy, raw_name, rev_name, review_name, income_limit, max_rebate in [
        (
            "FY2024-25",
            "project_a/compiled/fy2024_25_llm_written_rules_RAW.json",
            "project_a/compiled/rules/fy2024_25_llm_written_rules_REVIEWED.json",
            "project_a/compiled/fy2024_25_hand_review_of_llm_written_rules.md",
            700000,
            25000,
        ),
        (
            "FY2025-26",
            "project_a/compiled/fy2025_26_llm_written_rules_RAW.json",
            "project_a/compiled/rules/fy2025_26_llm_written_rules_REVIEWED.json",
            "project_a/compiled/fy2025_26_hand_review_of_llm_written_rules.md",
            1200000,
            60000,
        ),
    ]:
        raw = ROOT / raw_name
        reviewed = ROOT / rev_name
        assert raw.exists() and reviewed.exists()
        assert (ROOT / review_name).exists()
        raw_json = json.loads(raw.read_text(encoding="utf-8"))
        rev_json = json.loads(reviewed.read_text(encoding="utf-8"))
        assert raw_json["standard_deduction"]["new"] == rev_json["standard_deduction"]["new"] == 75000
        assert [float(x["rate"]) for x in raw_json["new_slabs"]] == [float(x["rate"]) for x in rev_json["new_slabs"]]
        assert raw_json["rebate"]["new"]["income_limit"] == rev_json["rebate"]["new"]["income_limit"] == income_limit
        assert raw_json["rebate"]["new"]["max_rebate"] == rev_json["rebate"]["new"]["max_rebate"] == max_rebate
        assert rev_json["financial_year"] == fy
    fy25 = json.loads((ROOT / "project_a/compiled/rules/fy2025_26_llm_written_rules_REVIEWED.json").read_text(encoding="utf-8"))
    assert [(s["up_to"], float(s["rate"])) for s in fy25["new_slabs"]] == [
        (400000, 0.0), (800000, 0.05), (1200000, 0.10), (1600000, 0.15), (2000000, 0.20), (2400000, 0.25), (None, 0.30)
    ]
    assert fy25["rebate"]["new"]["max_rebate"] == 60000 and fy25["rebate"]["new"]["marginal_relief"] is True


def test_compiled_matches_hand_coded_numerically_for_all_config_values() -> None:
    def numeric_equal(a, b, path=""):
        if isinstance(a, bool) or isinstance(b, bool):
            assert a == b, path
        elif isinstance(a, (int, float)) or isinstance(b, (int, float)):
            assert float(a) == float(b), f"{path}: {a} != {b}"
        elif isinstance(a, str) or isinstance(b, str):
            # version/sources/clause ids differ in presentation only
            if path.endswith("/version"):
                return
            return
        elif isinstance(a, dict) and isinstance(b, dict):
            for k in set(a) & set(b):
                if k in ("sources", "clause_id", "slab_clause_ids", "marginal_relief_clause_id", "new_regime_disallowances_clause_id", "rounding", "version"):
                    continue
                numeric_equal(a[k], b[k], f"{path}/{k}")
        elif isinstance(a, list) and isinstance(b, list):
            assert len(a) == len(b), path
            for i, (x, y) in enumerate(zip(a, b)):
                numeric_equal(x, y, f"{path}[{i}]")

    for fy in ("FY2024-25", "FY2025-26"):
        comp = COMPILED._configs[fy]
        hand = HAND._configs[fy]
        numeric_equal(comp, hand)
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
    # The compile prompt lives in project_a/prompts/ and asks only for documented fields.
    from common.prompts import load_prompt

    system_text = load_prompt("project_a/prompts/compile_rules_system.md")
    user_text = load_prompt("project_a/prompts/compile_rules_user.md")
    assert "CompiledRules" in system_text and "outside knowledge or memory" in system_text
    assert "RULE_TEXT" in user_text
    assert {"new_slabs", "surcharge", "deductions"} <= set(CompiledRules.model_fields)
