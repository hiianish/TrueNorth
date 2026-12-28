"""Non-API tests for the query-time benchmark scoring/audit logic."""

from __future__ import annotations

import json
from pathlib import Path

from project_a.scripts.benchmark_query_time import (
    CORE_LINES,
    allowed_clause_ids,
    load_cases,
    score_prediction,
)


def _perfect_prediction(case: dict) -> dict:
    exp = case["expected"]
    cits = {
        "hra_exemption": "ITA:s10(13A);Rule:2A",
        "standard_deduction": "ITA:s16(ia);FA2024:s10",
        "home_loan_interest_deduction": "ITA:s24(b)",
        "chapter_via_total": "ITA:s80C;ITA:s80CCD(1B);ITA:s80D",
        "total_income": "ITA:s115BAC(1A)",
        "income_tax_before_rebate": "FA2024:FirstSchedule-PartI-ParaA",
        "rebate_87a": "ITA:s87A",
        "income_tax_after_rebate": "ITA:s87A",
        "surcharge": "FA2024:PartI-ParaA-Surcharge",
        "cess": "FA2024:s2(11)",
        "total_tax_liability": "ITA:s87A;FA2024:PartI-ParaA-Surcharge;FA2024:s2(11)",
    }
    def reg(name):
        return {**exp[name], "citations": cits}
    return {
        "old": reg("old"),
        "new": reg("new"),
        "recommended_regime": exp["recommended_regime"],
        "savings": exp["savings"],
        "reasons": ["test"],
    }


def test_score_perfect_prediction() -> None:
    cases = load_cases()
    allowed = allowed_clause_ids()
    for case in cases[:15]:
        score = score_prediction(case, _perfect_prediction(case), allowed)
        assert score["valid"] and score["both_exact"] and score["recommendation_exact"]
        assert score["citation_coverage"] == 1.0
        assert score["citation_key_match_rate"] == 1.0
        assert score["audit_complete"] is True


def test_score_wrong_and_missing_prediction() -> None:
    cases = load_cases()
    allowed = allowed_clause_ids()
    case = cases[0]
    exp = case["expected"]
    bad = {
        "old": {"total_tax_liability": exp["old"]["total_tax_liability"] + 1},
        "new": {"total_tax_liability": exp["new"]["total_tax_liability"]},
        "recommended_regime": exp["recommended_regime"],
    }
    score = score_prediction(case, bad, allowed)
    assert score["valid"] and not score["both_exact"] and not score["audit_complete"]
    none_score = score_prediction(case, None, allowed)
    assert none_score["valid"] is False and none_score["both_exact"] is False
