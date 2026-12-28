"""Hybrid plain-language parser: LLM extracts language -> deterministic validation/clarification.

The LLM only extracts facts and flags ambiguity/contradiction/out-of-scope from free text.
A deterministic rule layer decides whether the case is ready, which required values are
missing, whether HRA/80D details are sufficient, applies zero defaults for unclaimed
deductions, and validates with the same TaxInput schema used by the calculators.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from common.llm_client import LLMClient, LLMResponse
from project_a.engine.schema import TaxInput

PROMPT_VERSION = "parser_v1"

NUMERIC_FIELDS = [
    "gross_salary", "basic_salary", "dearness_allowance", "hra_received", "rent_paid",
    "deduction_80c", "deduction_80ccd_1b", "deduction_80d_self_family",
    "deduction_80d_self_family_preventive", "deduction_80d_parents",
    "deduction_80d_parents_preventive", "home_loan_interest_self_occupied",
]
BOOL_FIELDS = ["metro_city", "self_family_senior", "parents_senior"]
ALL_FIELDS = NUMERIC_FIELDS + BOOL_FIELDS + ["age_category"]

DEFAULTS: dict[str, Any] = {f: 0 for f in NUMERIC_FIELDS}
DEFAULTS.update({"metro_city": False, "self_family_senior": False, "parents_senior": False})

FIELD_LABELS: dict[str, str] = {
    "gross_salary": "annual gross salary",
    "age_category": "age category",
    "basic_salary": "annual basic salary",
    "dearness_allowance": "annual dearness allowance (DA)",
    "hra_received": "annual HRA received",
    "rent_paid": "annual rent paid",
    "metro_city": "city (metro or non-metro)",
    "deduction_80c": "80C investments",
    "deduction_80ccd_1b": "NPS (80CCD(1B)) contribution",
    "deduction_80d_self_family": "80D medical insurance/expenditure for self/family",
    "deduction_80d_self_family_preventive": "80D preventive check-up for self/family",
    "self_family_senior": "senior-citizen status of self/spouse",
    "deduction_80d_parents": "80D medical insurance/expenditure for parents",
    "deduction_80d_parents_preventive": "80D preventive check-up for parents",
    "parents_senior": "senior-citizen status of parents",
    "home_loan_interest_self_occupied": "annual home-loan interest on self-occupied house",
}

SYSTEM_PROMPT = """You extract structured tax facts from plain-language descriptions of Indian salaried individuals.
Read the text carefully (including Hinglish and informal Indian number words) and return ONLY JSON.
Never guess a value that is not stated; mark it null and/or report ambiguity or contradiction."""

OUTPUT_SPEC = r"""Return JSON with exactly this structure:
{
  "is_salaried_salary_only": true/false,
  "out_of_scope_reason": null or "short reason",
  "extracted": {
    "gross_salary": null or int,
    "age_category": null or "below60" | "senior60to79" | "super_senior80plus",
    "basic_salary": null or int,
    "dearness_allowance": null or int,
    "hra_received": null or int,
    "rent_paid": null or int,
    "metro_city": null or true | false,
    "deduction_80c": null or int,
    "deduction_80ccd_1b": null or int,
    "deduction_80d_self_family": null or int,
    "deduction_80d_self_family_preventive": null or int,
    "self_family_senior": null or true | false,
    "deduction_80d_parents": null or int,
    "deduction_80d_parents_preventive": null or int,
    "parents_senior": null or true | false,
    "home_loan_interest_self_occupied": null or int
  },
  "contradictions": [{"fields": ["..."], "reason": "..."}],
  "ambiguities": [{"field": "...", "reason": "..."}],
  "notes": "optional short notes"
}

Extraction rules:
- All monetary values are ANNUAL amounts in whole rupees. Convert monthly amounts by multiplying by 12 when clearly monthly.
- "LPA", "lakh", "lac", "hazar", "crore", "k" shorthand: 1 lakh = 100000, 1 crore = 10000000, 1k = 1000.
- age_category: below 60 -> "below60"; 60 to 79 -> "senior60to79"; 80 or more -> "super_senior80plus". If age is not stated, leave null. If age is near a boundary (e.g., "around 60", "about 80") or two ages conflict, report it in ambiguities/contradictions and leave age_category null.
- gross_salary is annual gross taxable salary (not CTC, not in-hand/take-home). If only CTC or take-home/in-hand is given, leave gross_salary null and add an ambiguity for "gross_salary". If a salary figure has no period (monthly vs annual unclear), leave gross_salary null and add an ambiguity for "gross_salary". If both monthly and annual figures are given and conflict, add a contradiction for "gross_salary".
- basic_salary, dearness_allowance, hra_received, rent_paid are annual values; leave null if not stated. If text says the person does not know a value, add an ambiguity for that field.
- metro_city: true only for Delhi, Mumbai, Kolkata or Chennai; false when another city is named (Pune, Bengaluru, Hyderabad, etc. are NON-metro for this purpose); null if no city is stated. Add an ambiguity for "metro_city" only if HRA exemption calculation needs it (HRA and rent are known positive) and city is not stated.
- deduction_80c: sum of amounts stated for PPF, ELSS, LIC premium, tuition fees, home-loan principal, etc. Use the amount claimed (do not cap it; the calculator applies caps). Leave null if none mentioned.
- deduction_80ccd_1b: self NPS contribution. deduction_80d_self_family: health insurance/medical expenditure for self/spouse/children; deduction_80d_parents: for parents. Put preventive health check-up amounts in the separate *_preventive fields. Use raw claimed amounts (calculator caps them).
- self_family_senior: true if the user or their spouse is stated to be 60 or older; false if stated younger/not senior; otherwise null. parents_senior: true if any parent is stated to be 60 or older; false if stated not senior; otherwise null. If a parent premium above 25000 is claimed but their senior status is unknown, add an ambiguity for "parents_senior"; same for self_family_senior if self/spouse premium above 25000 and status unknown.
- home_loan_interest_self_occupied: annual interest on a self-occupied house loan. If the amount is approximate ("around", "about", "roughly"), add an ambiguity for this field. If the loan is for a rented/let-out property or the text mentions rental income from a house property, treat it as out of scope.
- Out of scope (set is_salaried_salary_only=false and give out_of_scope_reason): freelancing/consulting/business/professional income; capital gains (shares, mutual funds, property sale); rental income from a house/shop; any income other than salary. A gift from a relative is NOT taxable salary income: ignore it.
- Contradictions: two different values for the same field; stated age inconsistent with "senior citizen" or with age numbers; basic+DA+HRA greater than gross; HRA exemption claimed when HRA received is zero/none; monthly salary x12 inconsistent with annual salary. Report in contradictions and do not pick a value silently.
- Do NOT fill defaults; leave unmentioned fields null (the deterministic layer applies zero defaults for unclaimed deductions).
"""


@dataclass
class ParseResult:
    status: str  # ready | needs_clarification | contradictory | out_of_scope
    structured_input: dict[str, Any] | None
    extracted_fields: dict[str, Any]
    clarifications: list[dict[str, str]] = field(default_factory=list)
    message: str = ""
    raw_extraction: dict[str, Any] | None = None
    meta: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "structured_input": self.structured_input,
            "extracted_fields": self.extracted_fields,
            "clarifications": self.clarifications,
            "message": self.message,
            "raw_extraction": self.raw_extraction,
            "meta": self.meta,
        }


_PERIOD_RE = re.compile(
    r"\b(month|monthly|per\s+month|annual|annually|year|yearly|per\s+year|p\.?a\.?|lpa|lakh|lac|crore|ctc|take[-\s]?home|in[-\s]?hand|package)\b",
    re.I,
)
_BARE_SALARY_RE = re.compile(
    r"\b(?:salary|earn|earning|income|package|ctc)\b[^.;\n]{0,25}?(\d[\d,]{3,})",
    re.I,
)


def _bare_small_salary_is_ambiguous(text: str) -> bool:
    """Deterministic guard: a small salary-like figure with no period is likely monthly-vs-annual ambiguous."""
    if not text:
        return False
    for m in _BARE_SALARY_RE.finditer(text):
        digits = m.group(1).replace(",", "")
        if not digits.isdigit():
            continue
        amount = int(digits)
        ctx = text[max(0, m.start() - 25): m.end() + 35]
        if 10_000 <= amount < 100_000 and not _PERIOD_RE.search(ctx):
            return True
    return False


def _mk_clarification(field_name: str, question: str | None = None) -> dict[str, str]:
    return {
        "field": field_name,
        "question": question or f"Could you please confirm your {FIELD_LABELS.get(field_name, field_name)}?",
    }


def validate_extraction(extraction: dict[str, Any], text: str = "") -> ParseResult:
    """Deterministic post-processing of the LLM extraction into a ParseResult."""
    extracted_raw = extraction.get("extracted") or {}
    if not isinstance(extracted_raw, dict):
        extracted_raw = {}
    # Keep only known fields with non-null values.
    extracted: dict[str, Any] = {}
    for k in ALL_FIELDS:
        v = extracted_raw.get(k)
        if v is not None:
            extracted[k] = v

    # Out-of-scope first
    if extraction.get("is_salaried_salary_only") is False:
        reason = extraction.get("out_of_scope_reason") or "This is outside salary-only scope."
        return ParseResult(
            status="out_of_scope",
            structured_input=None,
            extracted_fields=extracted,
            clarifications=[],
            message=f"Out of scope: {reason}",
            raw_extraction=extraction,
        )

    contradictions = list(extraction.get("contradictions") or [])
    ambiguities = list(extraction.get("ambiguities") or [])

    # Deterministic guard: a bare small salary amount with no period is ambiguous (do not guess monthly vs annual).
    if _bare_small_salary_is_ambiguous(text) and not any(
        isinstance(a, dict) and a.get("field") == "gross_salary" for a in ambiguities
    ):
        ambiguities.append({"field": "gross_salary", "reason": "Salary figure has no clear monthly/annual period."})

    # Normalize + deterministic checks
    for f in NUMERIC_FIELDS:
        if f in extracted:
            v = extracted[f]
            if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0:
                ambiguities.append({"field": f, "reason": f"Extracted value for {f} is not a valid non-negative amount."})
                extracted.pop(f)
            else:
                extracted[f] = int(round(v))
    if "age_category" in extracted and extracted["age_category"] not in ("below60", "senior60to79", "super_senior80plus"):
        ambiguities.append({"field": "age_category", "reason": "Age category is not one of below60 / senior60to79 / super_senior80plus."})
        extracted.pop("age_category")

    # Deterministic contradiction: basic + DA + HRA > gross salary
    if all(k in extracted for k in ("basic_salary", "hra_received", "gross_salary")):
        comps = extracted.get("basic_salary", 0) + extracted.get("dearness_allowance", 0) + extracted.get("hra_received", 0)
        if comps > extracted["gross_salary"]:
            contradictions.append({"fields": ["gross_salary", "basic_salary", "hra_received"], "reason": "basic salary + DA + HRA exceeds the stated gross salary."})

    # Deduplicate ambiguity/contradiction fields
    amb_by_field: dict[str, str] = {}
    for a in ambiguities:
        if isinstance(a, dict) and a.get("field"):
            field_name = str(a["field"])
            # Deterministic override: city is irrelevant if no HRA is received or no rent is paid.
            if field_name == "metro_city" and (
                extracted.get("hra_received") == 0 or extracted.get("rent_paid") == 0
            ):
                continue
            amb_by_field.setdefault(field_name, str(a.get("reason") or ""))
    contra_by_field: dict[str, str] = {}
    for c in contradictions:
        if isinstance(c, dict):
            reason = str(c.get("reason") or "Conflicting information in the description.")
            fields = c.get("fields") or []
            if not fields:
                contra_by_field.setdefault("details", reason)
            for f in fields:
                contra_by_field.setdefault(str(f), reason)

    clarifications: list[dict[str, str]] = []
    seen_clar: set[str] = set()

    def add_clar(field_name: str, question: str | None = None) -> None:
        if field_name not in seen_clar:
            seen_clar.add(field_name)
            clarifications.append(_mk_clarification(field_name, question))

    # Contradictions always win over ready
    if contra_by_field:
        for f in contra_by_field:
            if f != "details":
                add_clar(f)
        msg = "I found conflicting information: " + "; ".join(dict.fromkeys(contra_by_field.values()))
        return ParseResult(
            status="contradictory",
            structured_input=None,
            extracted_fields=extracted,
            clarifications=clarifications,
            message=msg,
            raw_extraction=extraction,
        )

    # Ambiguities -> clarifying question
    for f, reason in amb_by_field.items():
        if f in ("gross_salary", "age_category") or f in ALL_FIELDS:
            add_clar(f, f"Could you clarify your {FIELD_LABELS.get(f, f)}? ({reason})" if reason else None)
        else:
            add_clar(f)

    # Required fields
    if "gross_salary" not in extracted and "gross_salary" not in seen_clar:
        add_clar("gross_salary", "What is your annual gross salary (before tax and deductions)?")
    if "age_category" not in extracted and "age_category" not in seen_clar:
        add_clar("age_category", "What is your age (below 60, 60–79, or 80+)?")
    # Salary components consistency
    if "basic_salary" in extracted and "gross_salary" in extracted and extracted["basic_salary"] > extracted["gross_salary"] and "basic_salary" not in seen_clar:
        add_clar("basic_salary", "Your basic salary is higher than your gross salary. Which figure is correct?")

    # HRA dependencies: only when HRA exemption could matter in old regime
    hra = extracted.get("hra_received", 0) or 0
    rent = extracted.get("rent_paid", 0) or 0
    if hra > 0 and rent > 0:
        if "basic_salary" not in extracted and "basic_salary" not in seen_clar:
            add_clar("basic_salary", "What is your annual basic salary (and DA, if any) so I can compute the HRA exemption?")
        if "dearness_allowance" not in extracted and "dearness_allowance" not in seen_clar and "basic_salary" not in extracted:
            # basic missing already asked; DA will be asked as part of the same question
            pass
        if "metro_city" not in extracted and "metro_city" not in seen_clar:
            add_clar("metro_city", "Which city do you live in? (Delhi, Mumbai, Kolkata and Chennai are metros for HRA.)")
    # If rent is known positive and HRA status is explicitly ambiguous (e.g., "don't know HRA") -> already handled via ambiguity
    # If text says user doesn't know HRA/basic etc, LLM reports ambiguities.

    # 80D senior flags when amount exceeds normal cap and flag unknown
    sf80d = extracted.get("deduction_80d_self_family", 0) or 0
    p80d = extracted.get("deduction_80d_parents", 0) or 0
    if sf80d + (extracted.get("deduction_80d_self_family_preventive", 0) or 0) > 25000 and "self_family_senior" not in extracted:
        add_clar("self_family_senior", "Is either you or your spouse a senior citizen (age 60 or above)?")
    if p80d + (extracted.get("deduction_80d_parents_preventive", 0) or 0) > 25000 and "parents_senior" not in extracted:
        add_clar("parents_senior", "Are either of your parents a senior citizen (age 60 or above)?")
    # If senior flag is false, cap still 25k; if claimed >50k we still cap automatically; no question needed.

    if clarifications:
        # If only ambiguity was added, status stays needs_clarification.
        return ParseResult(
            status="needs_clarification",
            structured_input=None,
            extracted_fields=extracted,
            clarifications=clarifications,
            message="I need a little more information before calculating: "
            + "; ".join(c["question"] for c in clarifications),
            raw_extraction=extraction,
        )

    # Build complete structured input with defaults for unmentioned optional fields.
    complete: dict[str, Any] = {
        "financial_year": "FY2024-25",
        "age_category": extracted["age_category"],
        "gross_salary": extracted["gross_salary"],
    }
    for f, default in DEFAULTS.items():
        complete[f] = extracted.get(f, default)
    # If metro_city not mentioned and HRA/rent not active, default False (irrelevant).
    try:
        validated = TaxInput.model_validate(complete)
    except ValidationError as exc:
        fields = [".".join(str(p) for p in e["loc"]) for e in exc.errors()]
        clars = [_mk_clarification(f if f in FIELD_LABELS else "gross_salary", f"Please check your {FIELD_LABELS.get(f, f)}: {e['msg']}") for f, e in zip(fields, exc.errors())]
        return ParseResult(
            status="needs_clarification",
            structured_input=None,
            extracted_fields=extracted,
            clarifications=clars,
            message="I need you to confirm some details: " + "; ".join(c["question"] for c in clars),
            raw_extraction=extraction,
        )
    return ParseResult(
        status="ready",
        structured_input=validated.model_dump(),
        extracted_fields=extracted,
        clarifications=[],
        message="All required details are available.",
        raw_extraction=extraction,
    )


class PlainLanguageParser:
    def __init__(self, client: LLMClient | None = None, model: str | None = None):
        self.client = client or LLMClient(provider="gemini", model=model, temperature=0.0, max_output_tokens=2048, max_attempts=6)
        self.model = self.client.model

    def extract_raw(self, text: str) -> LLMResponse:
        prompt = f"USER DESCRIPTION:\n{text}\n\n{OUTPUT_SPEC}"
        return self.client.generate(prompt, system=SYSTEM_PROMPT, json_mode=True)

    def parse_raw(self, text: str) -> tuple[ParseResult, LLMResponse | None, str | None]:
        try:
            resp = self.extract_raw(text)
        except Exception as exc:
            res = ParseResult(
                status="needs_clarification",
                structured_input=None,
                extracted_fields={},
                clarifications=[_mk_clarification("gross_salary", "I could not read the description. Could you rephrase your salary and age?")],
                message=f"Parser error: {type(exc).__name__}",
            )
            res.meta = {"error": f"{type(exc).__name__}: {exc}", "model": self.model}
            return res, None, res.meta["error"]
        if not isinstance(resp.parsed, dict):
            res = ParseResult(
                status="needs_clarification",
                structured_input=None,
                extracted_fields={},
                clarifications=[_mk_clarification("gross_salary")],
                message="The parser returned an invalid response.",
                meta={"model": resp.model, "latency_s": resp.latency_s, "prompt_tokens": resp.prompt_tokens, "completion_tokens": resp.completion_tokens, "attempts": resp.attempts},
            )
            return res, resp, "invalid JSON object"
        result = validate_extraction(resp.parsed, text=text)
        result.meta = {
            "model": resp.model,
            "provider": resp.provider,
            "latency_s": resp.latency_s,
            "prompt_tokens": resp.prompt_tokens,
            "completion_tokens": resp.completion_tokens,
            "total_tokens": resp.total_tokens,
            "attempts": resp.attempts,
            "prompt_version": PROMPT_VERSION,
        }
        return result, resp, None

    def parse(self, text: str) -> ParseResult:
        result, _, _ = self.parse_raw(text)
        return result
