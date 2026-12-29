"""Hand-coded deterministic income-tax engine (Implementation A).

Rules are expressed as versioned JSON configuration plus explicit Python formulas.
No network or LLM calls are made. Every amount in the result has a trace entry with
an official clause ID.
"""

from __future__ import annotations

import json
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any

from project_a.schemas.engine import RegimeResult, TaxInput, TaxResult, TraceStep

CONFIG_DIR = Path(__file__).resolve().parent / "config"
ZERO = Decimal("0")


def round_rupee(value: Decimal) -> int:
    """Round half-up to the nearest rupee (matches the official CBDT calculator)."""
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


class HandCodedEngine:
    engine_name = "hand_coded_rules"

    def __init__(self, config_dir: Path | str | None = None):
        self.config_dir = Path(config_dir) if config_dir else CONFIG_DIR
        self._configs: dict[str, dict[str, Any]] = {}
        # Every versioned rule config available in the directory is loaded. Both
        # fy2024_25_hand_written_rules.json and fy2025_26_hand_written_rules.json are picked up
        # automatically; adding a new year config is all that a slab/rebate change needs.
        for path in sorted(self.config_dir.glob("fy*.json")):
            cfg = _load_json(path)
            self._configs[cfg["financial_year"]] = cfg

    def config_for(self, financial_year: str) -> dict[str, Any]:
        if financial_year not in self._configs:
            raise ValueError(
                f"No rule configuration for {financial_year} in {self.config_dir}. "
                f"Available: {sorted(self._configs)}"
            )
        return self._configs[financial_year]

    # ------------------------------------------------------------------ pieces
    @staticmethod
    def _slab_tax(total_income: int, slabs: list[dict[str, Any]]) -> tuple[Decimal, list[str]]:
        """Compute slab tax and return a human-readable breakdown of non-zero bands."""
        if total_income <= 0:
            return ZERO, []
        tax = ZERO
        parts: list[str] = []
        lower = 0
        for slab in slabs:
            up_to = slab["up_to"]
            rate = Decimal(str(slab["rate"]))
            if up_to is None:
                amount_in_band = max(0, total_income - lower)
            else:
                amount_in_band = max(0, min(total_income, up_to) - lower)
            if amount_in_band > 0 and rate > 0:
                band_tax = Decimal(amount_in_band) * rate
                tax += band_tax
                parts.append(f"{rate * 100:g}% of ₹{amount_in_band:,} = ₹{band_tax:.2f}")
            if up_to is None or total_income <= up_to:
                break
            lower = up_to
        return tax, parts

    @staticmethod
    def _hra_exemption(inp: TaxInput, cfg: dict[str, Any]) -> tuple[int, str]:
        hra = inp.hra_received
        rent = inp.rent_paid
        salary_for_hra = inp.basic_salary + inp.dearness_allowance
        if hra <= 0 or rent <= 0 or salary_for_hra <= 0:
            return 0, (
                f"HRA exemption is nil (HRA received ₹{hra:,}, rent paid ₹{rent:,}, "
                f"basic + DA ₹{salary_for_hra:,})."
            )
        hra_cfg = cfg["hra"]
        metro_pct = Decimal(hra_cfg["metro_percent"])
        non_metro_pct = Decimal(hra_cfg["non_metro_percent"])
        rent_pct = Decimal(hra_cfg["rent_base_percent"])
        pct = metro_pct if inp.metro_city else non_metro_pct
        term_actual = Decimal(hra)
        term_rent = Decimal(rent) - rent_pct * Decimal(salary_for_hra)
        term_pct = pct * Decimal(salary_for_hra)
        exempt = min(term_actual, term_rent, term_pct)
        if exempt <= 0:
            return 0, (
                f"HRA exemption is nil: least of HRA ₹{hra:,}; rent − 10% of salary "
                f"(₹{rent:,} − ₹{rent_pct * 100:g}% × ₹{salary_for_hra:,} = ₹{term_rent:,}); "
                f"{pct * 100:g}% of salary = ₹{term_pct:,}."
            )
        rounded = round_rupee(exempt)
        place = "metro" if inp.metro_city else "non-metro"
        detail = (
            f"Least of: actual HRA ₹{term_actual:,}; rent paid − 10% of salary "
            f"(₹{term_rent:,}); {pct * 100:g}% of (basic + DA ₹{salary_for_hra:,}) = ₹{term_pct:,} "
            f"[{place}]. Exempt = ₹{exempt} → ₹{rounded:,}."
        )
        return rounded, detail

    @staticmethod
    def _deduction_80d(inp: TaxInput, cfg: dict[str, Any]) -> tuple[int, int, int, str]:
        d = cfg["deductions"]
        sf_cap = d["80d_self_family_senior_cap"] if inp.self_family_senior else d["80d_self_family_cap"]
        p_cap = d["80d_parents_senior_cap"] if inp.parents_senior else d["80d_parents_cap"]
        preventive_cap = d["80d_preventive_cap"]

        sf_nonprev = min(max(0, inp.deduction_80d_self_family), sf_cap)
        p_nonprev = min(max(0, inp.deduction_80d_parents), p_cap)
        sf_room = max(0, sf_cap - sf_nonprev)
        p_room = max(0, p_cap - p_nonprev)
        sf_prev_usable = min(max(0, inp.deduction_80d_self_family_preventive), sf_room)
        p_prev_usable = min(max(0, inp.deduction_80d_parents_preventive), p_room)
        total_preventive = min(preventive_cap, sf_prev_usable + p_prev_usable)
        sf_prev = min(sf_prev_usable, total_preventive)
        p_prev = min(p_prev_usable, total_preventive - sf_prev)
        sf_allowed = sf_nonprev + sf_prev
        p_allowed = p_nonprev + p_prev
        detail = (
            f"Self/family: min(₹{inp.deduction_80d_self_family:,}, cap ₹{sf_cap:,}) = ₹{sf_nonprev:,} "
            f"+ preventive ₹{sf_prev:,} = ₹{sf_allowed:,}; parents: min(₹{inp.deduction_80d_parents:,}, "
            f"cap ₹{p_cap:,}) = ₹{p_nonprev:,} + preventive ₹{p_prev:,} = ₹{p_allowed:,}; "
            f"aggregate preventive capped at ₹{preventive_cap:,}."
        )
        return sf_allowed, p_allowed, sf_allowed + p_allowed, detail

    @staticmethod
    def _surcharge(
        after_rebate_exact: Decimal,
        total_income: int,
        bands: list[dict[str, Any]],
        slab_tax_at_threshold_fn,
    ) -> tuple[Decimal, Decimal, Decimal, str]:
        """Return (net_surcharge_exact, before_relief_exact, relief_exact, explanation)."""
        rate = ZERO
        threshold = None
        for band in bands:
            if total_income > band["above"]:
                rate = Decimal(str(band["rate"]))
                threshold = band["above"]
            else:
                break
        if rate == 0 or after_rebate_exact <= 0:
            return ZERO, ZERO, ZERO, "No surcharge: total income does not exceed ₹50,00,000 or tax after rebate is nil."
        assert threshold is not None
        before = after_rebate_exact * rate
        tax_at_threshold = slab_tax_at_threshold_fn(threshold)
        rate_at_threshold = ZERO
        for band in bands:
            if threshold > band["above"]:
                rate_at_threshold = Decimal(str(band["rate"]))
        base_total = tax_at_threshold + tax_at_threshold * rate_at_threshold
        allowed_total = base_total + Decimal(total_income - threshold)
        max_surcharge = max(ZERO, allowed_total - after_rebate_exact)
        net = min(before, max_surcharge)
        relief = before - net
        detail = (
            f"Total income ₹{total_income:,} exceeds ₹{threshold:,}: surcharge rate {rate * 100:g}% on "
            f"income-tax after rebate = ₹{before:.2f}. Marginal relief cap: income-tax+surcharge at "
            f"₹{threshold:,} (₹{base_total:.2f}) + excess income ₹{total_income - threshold:,} − tax after "
            f"rebate ₹{after_rebate_exact:.2f}; surcharge allowed ₹{net:.2f}, relief ₹{relief:.2f}."
        )
        return net, before, relief, detail

    # ------------------------------------------------------------------ engine
    def calculate(self, data: TaxInput | dict[str, Any]) -> TaxResult:
        inp = data if isinstance(data, TaxInput) else TaxInput.model_validate(data)
        cfg = self.config_for(inp.financial_year)
        old = self._compute_regime(inp, cfg, "old")
        new = self._compute_regime(inp, cfg, "new")

        if old.total_tax_liability < new.total_tax_liability:
            recommended = "old"
            savings = new.total_tax_liability - old.total_tax_liability
        elif new.total_tax_liability < old.total_tax_liability:
            recommended = "new"
            savings = old.total_tax_liability - new.total_tax_liability
        else:
            recommended = "new"
            savings = 0

        reasons = self._comparison_reasons(old, new, recommended, savings)
        return TaxResult(
            financial_year=inp.financial_year,
            assessment_year=cfg["assessment_year"],
            old_regime=old,
            new_regime=new,
            recommended_regime=recommended,
            savings=savings,
            reasons=reasons,
            rule_version=cfg["version"],
            engine=self.engine_name,
            metadata={
                "config_sources": cfg.get("sources", []),
                "rounding": cfg.get("rounding", {}),
                "input": inp.model_dump(),
            },
        )

    def _compute_regime(self, inp: TaxInput, cfg: dict[str, Any], regime: str) -> RegimeResult:
        trace: list[TraceStep] = []
        disallow_clause = cfg["new_regime_disallowances_clause_id"]
        std_clause = cfg["standard_deduction"]["clause_id"]
        hra_clause = cfg["hra"]["clause_id"]
        ded = cfg["deductions"]
        slab_clause = cfg["slab_clause_ids"][regime]
        rebate_cfg = cfg["rebate"][regime]
        surcharge_cfg = cfg["surcharge"]

        trace.append(
            TraceStep(
                step="gross_salary",
                label="Gross salary",
                clause_id="ITA:s17(1)",
                amount=inp.gross_salary,
                formula="Input",
                detail="Salary chargeable under the head 'Salaries' (before exemptions and standard deduction).",
            )
        )

        # --- exemptions & salary-side deductions ---
        if regime == "old":
            hra_ex, hra_detail = self._hra_exemption(inp, cfg)
            trace.append(
                TraceStep(
                    step="hra_exemption",
                    label="HRA exemption",
                    clause_id=hra_clause,
                    amount=hra_ex,
                    formula="least(actual HRA, rent paid − 10% of (basic+DA), 50%/40% of (basic+DA))",
                    detail=hra_detail,
                )
            )
        else:
            hra_ex = 0
            trace.append(
                TraceStep(
                    step="hra_exemption",
                    label="HRA exemption (not allowed in new regime)",
                    clause_id=disallow_clause,
                    amount=0,
                    formula="Not available",
                    detail=(
                        "HRA exemption under s.10(13A) is not available in the new regime."
                        if (inp.hra_received or inp.rent_paid)
                        else "No HRA received / rent paid; exemption is nil."
                    ),
                )
            )

        std_cap = cfg["standard_deduction"][regime]
        salary_before_std = max(0, inp.gross_salary - hra_ex)
        std_ded = min(std_cap, salary_before_std)
        salary_after_exemptions = salary_before_std - std_ded
        trace.append(
            TraceStep(
                step="standard_deduction",
                label="Standard deduction",
                clause_id=std_clause,
                amount=std_ded,
                formula=f"min(₹{std_cap:,}, salary after HRA exemption ₹{salary_before_std:,})",
                detail=f"{regime.title()} regime standard deduction (cap ₹{std_cap:,}).",
            )
        )
        trace.append(
            TraceStep(
                step="salary_after_exemptions",
                label="Salary after exemptions and standard deduction",
                clause_id=f"{hra_clause};{std_clause}",
                amount=salary_after_exemptions,
                formula=f"₹{inp.gross_salary:,} − HRA ₹{hra_ex:,} − standard deduction ₹{std_ded:,}",
                detail="Taxable salary before house-property set-off and Chapter VI-A.",
            )
        )

        if regime == "old":
            hl_cap = ded["home_loan_interest_cap"]
            hl_raw = max(0, inp.home_loan_interest_self_occupied)
            home_loan = min(hl_cap, hl_raw, salary_after_exemptions)
            hl_detail = (
                f"min(interest ₹{hl_raw:,}, cap ₹{hl_cap:,}, available salary ₹{salary_after_exemptions:,}) "
                f"= ₹{home_loan:,} (self-occupied house; current-year interest only)."
            )
            hl_clause = ded["home_loan_clause_id"]
        else:
            home_loan = 0
            hl_detail = "Interest on borrowed capital for a self-occupied house is not allowed in the new regime."
            hl_clause = disallow_clause
        trace.append(
            TraceStep(
                step="home_loan_interest_deduction",
                label="Home-loan interest deduction (self-occupied)",
                clause_id=hl_clause,
                amount=home_loan,
                formula="min(interest, ₹2,00,000 cap, salary available)" if regime == "old" else "Not available",
                detail=hl_detail,
            )
        )

        gti = max(0, salary_after_exemptions - home_loan)
        trace.append(
            TraceStep(
                step="gross_total_income",
                label="Gross total income (before Chapter VI-A)",
                clause_id=f"ITA:s24(b);{std_clause}" if regime == "old" else std_clause,
                amount=gti,
                formula=f"₹{salary_after_exemptions:,} − home-loan interest ₹{home_loan:,}",
                detail="Salary income after house-property set-off, before Chapter VI-A deductions.",
            )
        )

        # --- Chapter VI-A ---
        if regime == "old":
            d80c_raw = max(0, inp.deduction_80c)
            d80c_eligible = min(d80c_raw, ded["80c_cap"])
            d80ccd_raw = max(0, inp.deduction_80ccd_1b)
            d80ccd_eligible = min(d80ccd_raw, ded["80ccd_1b_cap"])
            sf_80d, p_80d, d80d_eligible, d80d_detail = self._deduction_80d(inp, cfg)

            remaining = gti
            d80c = min(d80c_eligible, remaining)
            remaining -= d80c
            d80ccd = min(d80ccd_eligible, remaining)
            remaining -= d80ccd
            d80d = min(d80d_eligible, remaining)
            remaining -= d80d
            chapter_via = d80c + d80ccd + d80d
            # Allocate allowed 80D between self/family and parents proportionally in order.
            sf_allowed_final = min(sf_80d, d80d)
            p_allowed_final = d80d - sf_allowed_final
            if p_allowed_final > p_80d:  # shouldn't happen, but keep allocation exact
                p_allowed_final = p_80d
                sf_allowed_final = d80d - p_allowed_final
            trace.append(
                TraceStep(
                    step="deduction_80c",
                    label="Deduction u/s 80C",
                    clause_id=ded["80c_clause_id"],
                    amount=d80c,
                    formula=f"min(claimed ₹{d80c_raw:,}, cap ₹{ded['80c_cap']:,}, GTI room ₹{gti:,})",
                    detail=f"Eligible ₹{d80c_eligible:,}; allowed after aggregate GTI cap ₹{d80c:,}.",
                )
            )
            trace.append(
                TraceStep(
                    step="deduction_80ccd_1b",
                    label="Deduction u/s 80CCD(1B) (NPS)",
                    clause_id=ded["80ccd_1b_clause_id"],
                    amount=d80ccd,
                    formula=f"min(claimed ₹{d80ccd_raw:,}, cap ₹{ded['80ccd_1b_cap']:,}) capped by remaining GTI",
                    detail=f"Eligible ₹{d80ccd_eligible:,}; allowed after aggregate GTI cap ₹{d80ccd:,}.",
                )
            )
            trace.append(
                TraceStep(
                    step="deduction_80d",
                    label="Deduction u/s 80D (health insurance / medical / preventive)",
                    clause_id=ded["80d_clause_id"],
                    amount=d80d,
                    formula="25k/50k self-family + 25k/50k parents; preventive 5k aggregate; aggregate capped by remaining GTI",
                    detail=f"{d80d_detail} Allowed after GTI cap: self/family ₹{sf_allowed_final:,}, parents ₹{p_allowed_final:,}, total ₹{d80d:,}.",
                )
            )
        else:
            d80c = d80ccd = d80d = chapter_via = 0
            sf_allowed_final = p_allowed_final = 0
            if (inp.deduction_80c + inp.deduction_80ccd_1b + inp.deduction_80d_self_family +
                    inp.deduction_80d_self_family_preventive + inp.deduction_80d_parents +
                    inp.deduction_80d_parents_preventive) > 0:
                trace.append(
                    TraceStep(
                        step="chapter_via_deductions",
                        label="Chapter VI-A deductions (not allowed in new regime)",
                        clause_id=disallow_clause,
                        amount=0,
                        formula="Not available",
                        detail="80C, 80CCD(1B) and 80D are not allowed if tax is computed under s.115BAC(1A).",
                    )
                )

        trace.append(
            TraceStep(
                step="chapter_via_total",
                label="Total Chapter VI-A deductions",
                clause_id=f"{ded['80c_clause_id']};{ded['80ccd_1b_clause_id']};{ded['80d_clause_id']}" if regime == "old" else disallow_clause,
                amount=chapter_via,
                formula=f"₹{d80c:,} + ₹{d80ccd:,} + ₹{d80d:,} (capped at GTI ₹{gti:,})",
                detail="Aggregate Chapter VI-A deduction allowed in the old regime." if regime == "old" else "Nil in the new regime.",
            )
        )

        total_income = max(0, gti - chapter_via)
        trace.append(
            TraceStep(
                step="total_income",
                label="Total income",
                clause_id=f"ITA:s80C;s80D;s80CCD(1B);{std_clause}" if regime == "old" else slab_clause,
                amount=total_income,
                formula=f"GTI ₹{gti:,} − Chapter VI-A ₹{chapter_via:,}",
                detail="Total income on which slab tax and rebate are computed.",
            )
        )

        # --- slab tax ---
        slabs = cfg["old_slabs"][inp.age_category] if regime == "old" else cfg["new_slabs"]
        tax_exact, band_parts = self._slab_tax(total_income, slabs)
        income_tax_before_rebate = round_rupee(tax_exact)
        trace.append(
            TraceStep(
                step="income_tax_before_rebate",
                label="Income-tax before rebate (slab rates)",
                clause_id=slab_clause,
                amount=income_tax_before_rebate,
                formula="; ".join(band_parts) if band_parts else "Nil (total income within basic exemption)",
                detail=f"Exact slab tax ₹{tax_exact:.2f}, rounded to ₹{income_tax_before_rebate:,}.",
            )
        )

        # --- rebate u/s 87A ---
        limit = rebate_cfg["income_limit"]
        max_rebate = Decimal(rebate_cfg["max_rebate"])
        if total_income <= limit:
            rebate_exact = min(tax_exact, max_rebate)
            after_rebate_exact = tax_exact - rebate_exact
            rebate_reason = f"Total income ₹{total_income:,} ≤ ₹{limit:,}; rebate = min(tax ₹{tax_exact:.2f}, ₹{max_rebate:,.0f})."
        elif rebate_cfg["marginal_relief"]:
            excess = Decimal(total_income - limit)
            if tax_exact > excess:
                after_rebate_exact = excess
                rebate_exact = tax_exact - after_rebate_exact
                rebate_reason = (
                    f"Total income exceeds ₹{limit:,} by ₹{total_income - limit:,}; marginal relief: "
                    f"tax ₹{tax_exact:.2f} − excess ₹{excess:,.0f} = rebate ₹{rebate_exact:.2f}; tax after rebate capped at excess."
                )
            else:
                rebate_exact = ZERO
                after_rebate_exact = tax_exact
                rebate_reason = f"Total income exceeds ₹{limit:,} and tax ₹{tax_exact:.2f} does not exceed excess income ₹{excess:,.0f}; no rebate."
        else:
            rebate_exact = ZERO
            after_rebate_exact = tax_exact
            rebate_reason = f"Total income ₹{total_income:,} exceeds ₹{limit:,}; no rebate (old regime has no marginal relief at this threshold)."
        rebate_87a = round_rupee(rebate_exact)
        income_tax_after_rebate = round_rupee(after_rebate_exact)
        trace.append(
            TraceStep(
                step="rebate_87a",
                label="Rebate u/s 87A",
                clause_id=rebate_cfg["clause_id"],
                amount=rebate_87a,
                formula=f"limit ₹{limit:,}; max rebate ₹{max_rebate:,.0f}; marginal_relief={rebate_cfg['marginal_relief']}",
                detail=f"{rebate_reason} Exact rebate ₹{rebate_exact:.2f} → ₹{rebate_87a:,}.",
            )
        )
        trace.append(
            TraceStep(
                step="income_tax_after_rebate",
                label="Income-tax after rebate",
                clause_id=rebate_cfg["clause_id"],
                amount=income_tax_after_rebate,
                formula=f"₹{tax_exact:.2f} − rebate ₹{rebate_exact:.2f}",
                detail=f"Exact ₹{after_rebate_exact:.2f}, rounded to ₹{income_tax_after_rebate:,}.",
            )
        )

        # --- surcharge and marginal relief ---
        bands = surcharge_cfg[regime]

        def tax_at_threshold(t: int) -> Decimal:
            slab_tax_t, _ = self._slab_tax(t, slabs)
            return slab_tax_t

        surcharge_exact, surcharge_before_exact, relief_exact, surcharge_detail = self._surcharge(
            after_rebate_exact, total_income, bands, tax_at_threshold
        )
        surcharge_before = round_rupee(surcharge_before_exact)
        surcharge = round_rupee(surcharge_exact)
        surcharge_marginal_relief = surcharge_before - surcharge
        trace.append(
            TraceStep(
                step="surcharge",
                label="Surcharge (after marginal relief)",
                clause_id=surcharge_cfg["marginal_relief_clause_id"] if surcharge_marginal_relief > 0 else surcharge_cfg["clause_id"],
                amount=surcharge,
                formula=f"rate applies on total income above band thresholds; marginal relief applied",
                detail=f"{surcharge_detail} Surcharge before relief ₹{surcharge_before:,}, marginal relief ₹{surcharge_marginal_relief:,}, net ₹{surcharge:,}.",
            )
        )

        # --- cess & total ---
        cess_rate = Decimal(str(cfg["cess"]["rate"]))
        cess_exact = cess_rate * Decimal(income_tax_after_rebate + surcharge)
        cess = round_rupee(cess_exact)
        trace.append(
            TraceStep(
                step="cess",
                label="Health and Education Cess",
                clause_id=cfg["cess"]["clause_id"],
                amount=cess,
                formula=f"4% × (income-tax after rebate ₹{income_tax_after_rebate:,} + surcharge ₹{surcharge:,})",
                detail=f"Exact cess ₹{cess_exact:.2f}, rounded to ₹{cess:,}.",
            )
        )
        total_tax_liability = income_tax_after_rebate + surcharge + cess
        trace.append(
            TraceStep(
                step="total_tax_liability",
                label="Total tax liability",
                clause_id=f"{rebate_cfg['clause_id']};{surcharge_cfg['clause_id']};{cfg['cess']['clause_id']}",
                amount=total_tax_liability,
                formula=f"₹{income_tax_after_rebate:,} + surcharge ₹{surcharge:,} + cess ₹{cess:,}",
                detail="Total tax liability for the financial year.",
            )
        )

        return RegimeResult(
            regime=regime,
            gross_salary=inp.gross_salary,
            hra_exemption=hra_ex,
            standard_deduction=std_ded,
            salary_after_exemptions=salary_after_exemptions,
            home_loan_interest_deduction=home_loan,
            gross_total_income=gti,
            deduction_80c=d80c,
            deduction_80ccd_1b=d80ccd,
            deduction_80d=d80d,
            deduction_80d_self_family=sf_allowed_final,
            deduction_80d_parents=p_allowed_final,
            chapter_via_total=chapter_via,
            total_income=total_income,
            income_tax_before_rebate=income_tax_before_rebate,
            rebate_87a=rebate_87a,
            income_tax_after_rebate=income_tax_after_rebate,
            surcharge_before_relief=surcharge_before,
            surcharge_marginal_relief=surcharge_marginal_relief,
            surcharge=surcharge,
            cess=cess,
            total_tax_liability=total_tax_liability,
            trace=trace,
        )

    @staticmethod
    def _comparison_reasons(old: RegimeResult, new: RegimeResult, recommended: str, savings: int) -> list[str]:
        reasons: list[str] = []
        if savings == 0:
            reasons.append(
                f"Both regimes result in the same total tax liability of ₹{old.total_tax_liability:,}."
            )
            reasons.append("The new regime is recommended because it is the default regime under section 115BAC(1A).")
            return reasons
        if recommended == "old":
            reasons.append(
                f"The old regime is cheaper by ₹{savings:,}: total tax ₹{old.total_tax_liability:,} vs "
                f"₹{new.total_tax_liability:,} under the new regime."
            )
            extra_deductions = old.hra_exemption + old.home_loan_interest_deduction + old.chapter_via_total
            reasons.append(
                f"Old-regime exemptions/deductions: HRA ₹{old.hra_exemption:,}, home-loan interest "
                f"₹{old.home_loan_interest_deduction:,}, Chapter VI-A ₹{old.chapter_via_total:,}; standard deduction "
                f"₹{old.standard_deduction:,} vs ₹{new.standard_deduction:,} in the new regime."
            )
            reasons.append(
                f"Old-regime taxable income is ₹{old.total_income:,} vs ₹{new.total_income:,} in the new regime; "
                f"those extra deductions (₹{extra_deductions:,}) outweigh the new regime's lower slab rates."
            )
        else:
            reasons.append(
                f"The new regime is cheaper by ₹{savings:,}: total tax ₹{new.total_tax_liability:,} vs "
                f"₹{old.total_tax_liability:,} under the old regime."
            )
            reasons.append(
                f"The new regime's standard deduction is ₹{new.standard_deduction:,} vs ₹{old.standard_deduction:,} "
                f"and its slab rates are lower; old-regime taxable income ₹{old.total_income:,} vs new-regime "
                f"₹{new.total_income:,}."
            )
            old_deductions = old.hra_exemption + old.home_loan_interest_deduction + old.chapter_via_total
            reasons.append(
                f"Old-regime exemptions/deductions of ₹{old_deductions:,} (HRA ₹{old.hra_exemption:,}, home-loan "
                f"₹{old.home_loan_interest_deduction:,}, Chapter VI-A ₹{old.chapter_via_total:,}) are not enough to "
                f"offset the new regime's rate and standard-deduction advantage."
            )
        return reasons
