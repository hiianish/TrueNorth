# PRD — Rules vs LLMs Take-Home Assignment (Fire AI)

**Status:** **Stages 1–3 complete** — Project A built three ways, measured for FY 2024-25 and migrated to FY 2025-26 (414 test cases, 68 official-calculator checks, 50 language cases, Task 5 change log and canaries, `RESULTS_A.md` + final design, Project A `DECISION_MATRIX.md` rows). Prompts centralized in `prompts/`, Pydantic schemas in `schemas/`; LLM outputs provider-enforced structured outputs. Next: Stage 4 (Project B).
**Workspace:** `D:\rules-vs-llms-take-home` (renamed from `D:\fire ai assignment`; see note in §10).
**Working style:** both projects in full, in two subfolders (`project_a/`, `project_b/`), built step by step in 6 stages. At the end of every stage I explain what was done and what comes next before moving on; the user pushes to GitHub after each stage.
**Source of requirements:** `Rules vs LLMs Take-Home Assignment for AI Eng (1).pdf` (5 pages).
**Language / runtime:** Python 3.11 (assignment requires 3.10+), Windows laptop, CPU-only. No Node/Make dependency.

---

## 1. Purpose & success criteria

Build two systems three ways each, measure them honestly, and defend one final design per system.

- **Project A — Income-tax engine:** salary-only Indian income tax for FY 2024-25 (AY 2025-26), old vs new regime, correct to the rupee, with clause-level explanations. Then absorb the Finance Act 2025 changes for FY 2025-26.
- **Project B — Data-quality layer:** detect 12 classes of data problems in NYC 311 Service Requests (calendar year 2023), and decide which checks should be rules, statistics/ML, or LLM review.

**Winning condition:** choices backed by measurements, not by the number of models used. Use the LLM only where it demonstrably beats a cheaper deterministic check.

### Deliverables checklist (from the assignment)

| Deliverable | Location | Must contain |
|---|---|---|
| Project A code | `project_a/` | 3 implementations, plain-language parser, test suite (≥200 tax cases, ≥30 official-calculator checks, 50 plain-language descriptions), FY 2025-26 change support |
| Project A results | `RESULTS_A.md` | comparison table, Task 5 change log (time, breakages, silent failures), final design (max 2 pages) |
| Project B code | `project_b/` | profiler, corruption injector, 3 detector families, hybrid pipeline |
| Project B results | `RESULTS_B.md` | real 2023 issues found, per-problem/per-detector detection–false-alarm–cost table, hybrid results, scale design (max 2 pages) |
| Decision matrix | `DECISION_MATRIX.md` | one row per component/check: rule / statistical / LLM / hybrid + the measurement that justifies it |
| AI usage note | `AI_USAGE.md` | tools used, what for, one real case where AI was wrong and how it was caught |
| Reproducibility | `reproduce.py` | one command reproduces every reported number |

### 1.1 Decision framework — how every rule / LLM / statistics choice is made

**How this is used (working rule):** Before writing code for any feature or check, I silently run through the four questions below with the mental model and the simplest alternative in mind, then pick the approach. This is purely an internal extra-care check — no extra files or write-ups. The final choices and the measurements that justify them go into `DECISION_MATRIX.md` as required by the assignment.

Every component and every Project B check is evaluated with the same four questions, from the user's assignment notes:

1. **Can it be solved using explicitly defined conditions?**
2. **Does it require understanding language?**
3. **Can statistical methods solve it better?**
4. **What happens if the result is incorrect?** (cost of error)

**Mental model**

| Question | Preferred approach |
|---|---|
| Do I know the exact conditions? | **Rules** |
| Do I need to discover unusual patterns? | **Statistics / ML** |
| Do I need to understand meaning and context? | **LLM** |

When multiple capabilities are needed, **combine them** (hybrid).

**Final principle:** Don't ask whether an LLM can solve a problem. Ask whether an LLM solves it *better than the simplest alternative*, considering **accuracy, cost, latency, reliability and maintainability**. That is the engineering skill Fire AI is testing.

**Worked example — Income Tax Calculation**

1. Can it be solved using explicitly defined conditions? **Yes.** Tax slabs and deductions are defined by law.
2. Does it require understanding language? **The calculation doesn't, but extracting financial information from a user's description does.**
3. Can statistical methods solve it better? **No obvious advantage for exact tax calculation.**
4. What happens if the result is incorrect? **The user may pay the wrong amount of tax.**

**Decision:** Use an LLM for language interpretation where needed, but deterministic rules for final tax calculation.

#### Applied to Project A components (pre-measurement lean; validated in Stages 1–3)

| Component | Q1: explicit conditions? | Q2: language understanding? | Q3: stats better? | Q4: cost if wrong | Initial decision |
|---|---|---|---|---|---|
| Tax arithmetic: slabs, HRA, 80C, 80CCD(1B), 80D, self-occupied home-loan interest, 87A, surcharge + marginal relief, 4% cess | Yes — formulas, caps and thresholds defined in law | No | No — exact computation; statistics has no advantage | High — wrong tax paid | **Rule** |
| Regime comparison and "why" (rupee drivers) | Yes — compare two computed liabilities and diff line items | No — wording can be templated from the trace | No | High — wrong recommendation | **Rule** (templated explanation from trace) |
| Clause-level audit trail (every rupee → clause) | Yes — each step maps to a clause ID | No | No | High — cannot defend/audit | **Rule** |
| Plain-language free-text → structured input | Partly (formats, number words) | **Yes** — varied phrasing, Hinglish, incomplete inputs | No labelled data; not reliable for extraction | High if silently wrong — errors propagate into tax | **Hybrid:** LLM extraction + deterministic validation |
| Missing / ambiguous / contradictory input → clarifying question | Once fields are extracted, completeness/consistency checks are explicit | Partly — ambiguity lives in the phrasing | No | High — guessing violates the requirement | **Hybrid:** LLM extracts; rules detect gaps/conflicts; templated questions |
| Rule authoring / FY change (LLM-compiled rules) | Target rule schema is explicit | **Yes** — reading legal text | No | High if miscompiled; mitigated by human review + tests | **Hybrid:** LLM compiles once + review + deterministic runtime **Rule** |
| LLM at query time (required experiment arm, not target design) | — | Yes | No | High — nondeterministic, cost/latency | **LLM** (measured to prove why it is not shipped for arithmetic) |

#### Applied to all 12 Project B corruption types (pre-measurement lean; validated in Stages 4–5)

| # | Problem | Q1: explicit conditions? | Q2: meaning / context? | Q3: stats/ML better? | Q4: cost if wrong | Initial decision |
|---|---|---|---|---|---|---|
| 1 | Renamed / dropped column | Yes — expected schema | Some — mapping an unseen renamed header | Weak — string similarity/profiles help, not primary | High — dashboards silently break | **Rule** for detection; **hybrid** (LLM assist + rule validation) only for mapping unknown renames |
| 2 | Column type change | Yes — dtype contract | No | Some — inferred-type/parse-rate drift | High — silent coercion/wrong aggregates | **Rule** primary; statistics as secondary drift signal |
| 3 | Date format switch partway | Yes — allowed format patterns | No | **Yes** — change-point tests over valid-but-mixed formats | High — misdated records | **Hybrid:** rule format checks + statistical change-point |
| 4 | Latitude / longitude swapped | Yes — NYC geographic bounds | No | Possible density anomaly, not needed for city bounds | High — broken maps/location filters | **Rule** primary; statistical density as backup |
| 5 | Exact duplicates | Yes — canonical hash on business columns | No | No advantage | Medium — double counting | **Rule** |
| 6 | Near-duplicates | Partly — blocking/tolerance heuristics | Maybe — paraphrased text | **Yes** — similarity + timestamp proximity | Medium — inflated counts | **Statistical/ML** primary with rule blocking; LLM only on ambiguous candidates |
| 7 | Null spike in one agency | Threshold yes; "spike vs normal" needs baseline | No | **Yes** — per-agency base rates, binomial/z-test, multiple testing | Medium — biased metrics | **Statistical/ML** primary; hard rule guardrail |
| 8 | Closed date earlier than created | Yes — timestamp order | No | Distribution anomaly works but exact comparison is simpler | High — impossible record, broken duration metrics | **Rule** |
| 9 | ZIP inconsistent with borough | Yes — reference lookup table | No | Empirical P(borough\|ZIP) works from the same knowledge | Medium-high | **Rule** via reference lookup; statistics for unseen/rare ZIPs |
| 10 | Complaint Type inconsistent with Descriptor | Partly — known legal pairs map | **Yes** — semantic mismatch on unseen combinations | **Yes** — classifier P(complaint\|descriptor) catches unusual pairs | Medium-high | **Hybrid:** rule for known pairs + ML classifier + LLM on ambiguous/unseen |
| 11 | Resolution contradicting Status | Partly — explicit contradiction phrases | **Yes** — negation and nuance | Some — text classifier helps, semantic nuance limited | High — false confidence in closed cases | **Hybrid:** rule for clear contradictions + LLM on nuanced/candidate rows; stats for monitoring |
| 12 | Personal data in free text | Yes for phone/email patterns | **Yes** for names/context | **Yes** — statistical NER for names | High — privacy exposure | **Hybrid:** rule regex for phones/emails + statistical NER for names + LLM on ambiguous/sampled text |

The "initial decision" column is a hypothesis only. `DECISION_MATRIX.md` will carry the final decision for each row with the measured evidence (accuracy/detection, false alarms, cost/million rows, latency, auditability, maintainability) that confirms or overturns it. Any LLM use must beat the simplest cheaper alternative on that evidence.

---

## 2. Scope and non-goals

### 2.1 Project A scope

- Salaried individuals only. **Excluded:** capital gains, business/professional income, house-property income other than the specified self-occupied interest deduction, other income heads, professional tax, employer NPS 80CCD(2), leave encashment, gratuity, perquisites.
- Both **old regime** and **new regime** for FY 2024-25 (AY 2025-26), with a recommendation and the rupee drivers behind it.
- Baseline provisions to cover:
  - Standard deduction (old and new regime amounts as per law)
  - HRA exemption u/s 10(13A) with Rule 2A (least-of-three, metro vs non-metro)
  - Section 80C (₹1.5L cap), 80CCD(1B) (₹50k cap), 80D (self/family + parents, senior-citizen limits including preventive checkup sub-limit)
  - Home-loan interest u/s 24(b) on a self-occupied house (₹2L cap)
  - Section 87A rebate, including new-regime marginal relief where applicable
  - Surcharge (old vs new regime rates) with marginal relief
  - 4% health and education cess
- **Task 5 change:** Finance Act 2025 rules for FY 2025-26 (new-regime slabs, rebate, marginal relief, and anything else the official Act changes that touches the listed scope). Old-regime rules are expected to stay unchanged — to be verified against the Finance Act 2025, not assumed.
- Rounding, marginal-relief formula, and old-regime 87A cliff/marginal-relief treatment will be resolved from the official Act/calculator and documented in the rule pack; no assumptions left unstated.

### 2.2 Project B scope

- Dataset: NYC 311 Service Requests (`erm2-nwe9` on NYC Open Data), rows with `created_date` in calendar year 2023. Source is the named public dataset only.
- All **12 injected problem types** from the assignment, each with ground-truth labels:
  1. Renamed or dropped column
  2. Column type change (numbers arriving as strings)
  3. Date format switch partway through a batch
  4. Latitude / longitude swapped
  5. Exact duplicates
  6. Near-duplicates (slightly altered timestamp or text)
  7. Null spike in one agency's records
  8. Closed date earlier than created date
  9. ZIP code inconsistent with borough
  10. Complaint Type inconsistent with Descriptor
  11. Resolution Description contradicting Status
  12. Personal data (phones, emails, names) in free-text fields
- Three detector families for every problem type: declarative rule/schema checks, statistical/ML detectors, LLM review (per-row or sampled).
- Hybrid pipeline, end-to-end measurement, and a scale/cost/latency design for 50M rows/day across 120 customers with different schemas.

**Non-goals:** UI/dashboard, real-time streaming deployment, tax filing/forms, non-2023 311 data, out-of-scope income heads.

---

## 3. Repository layout & reproducibility

```
rules-vs-llms-take-home/
├── PRD.md                      # this document
├── README.md                   # how to run, architecture summary
├── reproduce.py                # single command: runs tests + experiments + writes result tables
├── requirements.txt
├── .env.example                # GEMINI_API_KEY=...
├── .gitignore                  # .env, raw data, caches
├── project_a/
│   ├── rules/                  # official rule excerpts + clause IDs (fy2024_25, fy2025_26)
│   ├── engine/                 # schema, hand_coded, llm_compiled, trace, comparison
│   ├── llm_query_time/         # query-time LLM implementation + prompt + client
│   ├── parser/                 # plain-language extraction + clarification logic
│   ├── tests/                  # 200+ tax cases, calculator checks, 50 language cases, unit tests
│   ├── scripts/                # generate cases, run benchmarks, Task 5 migration runner
│   └── results/                # generated metrics, logs, raw LLM outputs (small JSONL)
├── project_b/
│   ├── data/                   # download script; raw CSV stays untracked
│   ├── profiling/              # raw-data profiling scripts + reports
│   ├── injector/               # clean-pool builder + 12-type injector + ground truth
│   ├── detectors/              # rules.py, statistical.py, llm_review.py
│   ├── hybrid.py               # combined pipeline
│   ├── eval/                   # evaluation harness + metrics
│   └── results/                # generated metrics, alert samples
├── RESULTS_A.md
├── RESULTS_B.md
├── DECISION_MATRIX.md
├── AI_USAGE.md
└── docs/                       # supplementary notes/evidence (if needed)
```

**Reproducibility rules**

- `python reproduce.py` runs Project A + Project B end-to-end, seeded, and regenerates all tables in the results docs/artifacts. Flags: `--project a|b|all`, `--offline` (replay committed LLM response cache), `--live` (re-query Gemini, used for reported numbers).
- Raw NYC 311 CSV and `.env` are never committed; download script is deterministic and records the exact API query, row count, SHA-256 hash and date.
- LLM calls: model ID and parameters pinned, raw responses + token usage cached in small JSONL files; every reported LLM number comes from `--live` runs; `--offline` replays the cache for fast verification without quota.
- Experiments use fixed seeds; machine specs recorded for all throughput/latency numbers.
- Git: initialize repo, small conventional commits per milestone, so the test-first order and Task 5 migration are visible in history.

---

## 4. Project A — Income-tax engine (detailed plan)

### 4.1 Rule pack and source of truth (first)

- Collect **official sources only**: Income-tax Act provisions as amended by Finance Act 2024 / Finance Act 2025, Income Tax Department guidance, and the official Income Tax Department calculator.
- Store dated excerpts and URLs in `project_a/rules/fy2024_25/` and `fy2025_26/`, each tagged with a stable `clause_id` (e.g., `ITA:s115BAC(1A)`, `FA2024:slab`, `Rule:2A:HRA`, `ITA:s87A`, `ITA:s2(29C)` age definitions).
- Build a provision-by-provision spec (slabs, thresholds, caps, rebate, marginal relief, surcharge, cess, rounding) with citations. Two versions: FY 2024-25 baseline and FY 2025-26 delta.
- Verify the official calculator's input assumptions and rounding behaviour before freezing expected values.

### 4.2 Shared input / output contract

- `TaxInput` (Pydantic): assessment year; age category (`<60`, `60–79`, `80+`); `gross_salary`; HRA group (`basic_salary`, `dearness_allowance`, `hra_received`, `rent_paid`, `metro_city`); deductions (`80c`, `80ccd_1b`, `80d_self_family`, `80d_self_family_senior`, `80d_parents`, `80d_parents_senior`, `80d_preventive`); `home_loan_interest_self_occupied`.
- Optional deductions default to 0 when not claimed. Required/conditional fields are validated rather than guessed.
- `CalcResult` per regime: gross salary → each exemption/cap → taxable income → slab tax → 87A rebate → surcharge + marginal relief → cess → total tax; plus recommendation, savings amount, human-readable reasons, and a **trace**: every line links to formula, inputs, amount and `clause_id`.
- Money handled in integer rupees / `Decimal`; rounding rule follows the official rules/calculator (documented).

### 4.3 Test suite first (Task 1)

1. **≥200 structured test cases** with expected old-regime tax, new-regime tax, and recommended regime.
   - Systematic boundary matrix around every threshold (±₹1/±₹100 where relevant): basic exemption, every slab edge, 87A eligibility and marginal-relief bands, standard deduction, HRA least-of-three terms, each deduction cap, 80D senior/parents/preventive caps, home-loan cap, each surcharge threshold and marginal-relief zone, cess/rounding edges, old-vs-new crossover points, zero/tiny/high incomes, senior/super-senior, HRA with rent below 10% of salary, etc.
   - Every case tagged (`slab_edge`, `rebate`, `surcharge_marginal_relief`, `hra`, `80d_senior_parents`, …) and stores provenance of its expected value.
2. **≥30 cases (target 40+) checked against the official Income Tax Department calculator**, recorded in `official_calculator_checks.csv` with calculator inputs/outputs, date, and evidence (screenshot/HTML/notes). Official-calculator cases are spread across regimes, slabs, rebates, surcharge and deductions.
3. **50 plain-language descriptions** in varied styles: formal, terse, Hinglish, numeric shorthand (lakh/crore, monthly vs annual), missing fields, ambiguous terms, contradictory statements, out-of-scope mentions. Each has expected status (complete / needs clarification / contradictory / out of scope), expected extracted fields, and expected clarification topics.
4. **Invariant / property tests** (e.g., new-regime zero tax up to rebate threshold after standard deduction; old-regime HRA/Chapter VI-A/home-loan deductions do not reduce new-regime tax; marginal relief monotonic; caps never exceeded; identical outputs across repeated runs).
5. Tests are committed **before** engine code (red → green history).

### 4.4 Three implementations (Task 2)

All three share the same `calculate(input)` contract, the same trace schema and the same test suite.

| Impl | How it works | Expected strengths | Expected weaknesses |
|---|---|---|---|
| **a. Hand-coded rules** | Pure Python + versioned config (slabs/caps/formulas) authored by us; each step emits clause-tagged trace; no network | Exact, deterministic, fast, auditable, $0 | Manual effort on each law change |
| **b. LLM at query time** | Per request: deterministic retriever supplies the relevant official rule text (by topic) + structured input → Gemini → strict JSON (both regimes, line items, citations, reasons) → schema validation | Adapts to rule-text edits with no code change | Cost/latency, nondeterminism, possible arithmetic/citation errors, silent inconsistency |
| **c. LLM-compiled rules** | One-time: Gemini reads official rule text + target rule-schema → emits `compiled_rules.json` (slabs, thresholds, formulas, caps, surcharge/rebate/marginal-relief definitions, clause IDs). We review it line-by-line against sources (`review_log.md`), then a generic deterministic interpreter runs it with no LLM | LLM assists rule encoding; runtime is exact/fast/auditable like (a); compile cost amortised | Review effort; compiler can silently misread a clause; schema must be expressive enough |

For the LLM query-time benchmark: no calculator tools, no hidden Python execution; prompt contains rule excerpts + input, model returns the numbers. Raw responses, token usage and latency saved per call.

Provider policy for all LLM components: **Gemini free tier is primary**; the user's OpenAI paid key is a fallback only when free-tier quota blocks a measurement, and the provider/model used is recorded with every result (never mixed silently).

### 4.5 Plain-language input (Task 3)

- Pipeline: free text → normalization (Indian number words, lakh/crore, monthly→annual, Hinglish terms) → LLM structured extraction with strict schema → deterministic validation/consistency layer → either `ready` (run all three calculators on parsed input) or `needs_clarification` / `contradictory` / `out_of_scope` with specific questions.
- **No guessing:** required fields missing, ambiguous terms (e.g., CTC vs gross, in-hand vs gross, unclear metro city), or conflicting values produce targeted clarifying questions instead of defaults. Optional deductions not mentioned are treated as "not claimed" (₹0) — stated explicitly in the output; this policy is written down and tested.
- Clarification rules (e.g., two different salary figures; basic+DA > gross; HRA claimed with no rent/basic; age inconsistent with senior-citizen claim) are deterministic checks over the extracted JSON, with LLM only for extraction.
- Evaluated on the 50 descriptions: extraction field accuracy, status accuracy, clarification correctness, **false-assumption count**, latency, cost per query. `RESULTS_A.md` shows sample dialogues including Hinglish and contradictory inputs.

### 4.6 Measurement protocol (Task 4)

For each implementation (FY 2024-25 baseline; repeated for FY 2025-26 in Task 5):

| Metric | Definition |
|---|---|
| Rupee-exact accuracy | % of ≥200 cases where old tax, new tax and recommendation all match expected to the rupee; plus error counts / MAE |
| Determinism | Same input repeated 10×: exact-match consistency, # distinct outputs, per-field variance. Hand-coded & compiled: full suite 10×. LLM: 10× on a pre-registered stratified subset (≥30 cases, all brackets/edge classes); expand to full suite if free-tier quota allows — actual N reported |
| Latency | Per-request wall-clock: mean, p50, p95 (local compute vs API separated) |
| Cost / 1,000 requests | Token usage from API metadata × published Gemini list price; free-tier actual = $0; compiled rules include amortised compile cost; hand-coded $0 API |
| Auditability | % of rupee line items in the result that carry a correct `clause_id`; for hand-coded/compiled verified programmatically (100% expected); for LLM-query evaluated by deterministic clause-key matching against gold traces for each case |

Artifacts: per-case predictions JSONL, summary metrics JSON/CSV, raw LLM JSONL, hardware/version metadata. `RESULTS_A.md` tables are generated from these artifacts.

### 4.7 Task 5 — FY 2025-26 law change protocol

1. Freeze FY 2024-25 results and commit. Tag `fy2024_25-baseline`.
2. Add official Finance Act 2025 excerpts to `rules/fy2025_26/` with a change list vs FY 2024-25 (expected: new-regime slabs, 87A rebate/limit and marginal relief; verify full list from the Act).
3. Apply to each implementation separately, with a stopwatch and git diff:
   - **Hand-coded:** edit config/code; run new + old tests.
   - **LLM-compiled:** re-run compiler on new rule text → diff compiled JSON → review changed lines against Act → accept into interpreter.
   - **LLM query-time:** swap retrieved rule pack to FY 2025-26 (label clearly); no code change expected.
4. Pre-register a canary suite to expose **silent failures**: cases where the new regime must change, cases where the new regime must be unchanged (old regime everywhere; surcharge; deductions disallowed in new), and mixed cases that catch partially applied rules (new slabs with old rebate, or updated rebate without marginal relief). Run across all implementations; any wrong answer without an exception is logged as a silent failure.
5. Record: wall-clock time per implementation, lines changed, what broke (test failures / schema issues / prompt issues), silent failures before/after canary, final accuracy.
6. Expected outcome to test (not assume): hand-coded fastest/safest; compiled close behind; query-time LLM may adapt with no code diff but drift on composite cases or produce inconsistent partial updates.

### 4.8 Final design (deliverable, max 2 pages in `RESULTS_A.md`)

Pick the architecture to ship to 100,000 users. Every component labelled **rule / LLM / hybrid** and justified with measured accuracy, determinism, latency, cost/1,000, auditability. Include: where LLM is allowed (e.g., plain-language extraction + offline compiler assist, never the tax arithmetic), runtime flow, fallback when LLM/schema fails, unit economics at 100k users, human-review gate, and the concrete process for the next Budget (rule-pack diff, recompile, review log, canary + full test gate, shadow mode, rollback). Explicitly answer the interview question: "the law changes live — how does your design cope?"

### 4.9 Project A milestones

- **A1** Rule pack + extracted official texts + clause map (FY24-25, FY25-26)
- **A2** 200+ structured cases + boundary generation + ≥30 official-calculator checks
- **A3** 50 plain-language descriptions
- **A4** Hand-coded engine + trace, all tests green
- **A5** LLM-compiled rule pipeline + review log + interpreter, tests green
- **A6** Query-time LLM implementation + evaluation runs
- **A7** Plain-language parser + clarification engine + evaluation
- **A8** Baseline measurements + Task 5 migration + change log
- **A9** `RESULTS_A.md`, Project A rows of `DECISION_MATRIX.md`, AI usage incidents

---

## 5. Project B — Data-quality checks (detailed plan)

### 5.1 Data acquisition & raw profiling (Task 1)

- Download NYC 311 (`erm2-nwe9`) for `created_date` in 2023 via Socrata API (paged or bulk CSV), save raw (untracked), record query/hash/row count.
- Profile the raw data with code: schema/dtypes, missingness by column and agency, exact duplicates, date anomalies (closed < created, impossible dates, mixed formats), coordinate anomalies (bounds/zero/swapped), ZIP–borough cross-tab anomalies, Complaint Type × Descriptor consistency, Status × Resolution Description contradictions, PII-like patterns in `Descriptor`/`Resolution Description` free text, cardinalities.
- Output `project_b/results/raw_profile.json` + markdown summary: each real issue with count, rate, 3–5 real examples, affected columns/agencies. These counts feed `RESULTS_B.md` and detector calibration.

### 5.2 Clean pool, reference tables & corruption injector (Task 2)

- Build reference knowledge from the 2023 data with a train/eval split (seeded by row hash) so detectors aren't evaluated on rows used to learn reference maps:
  - ZIP→borough consensus map; Complaint Type→Descriptor legal-pair map; status/resolution patterns; schema/dtype baseline; geographic clean training sample.
- **Clean pool:** rows passing all validity rules + sampled control batches with no injected defects. Keep fixed-seed holdout batches.
- **Injector** (`project_b/injector/`): deterministic, seedable, emits `(corrupted_batch, ground_truth)` where ground truth records problem type, row IDs, column/field, mutation details (e.g., switch index), and rate. Implements all 12 types:
  1. Renamed/dropped column (schema-level)
  2. Type change (numeric/timestamp columns rewritten as strings)
  3. Date format switch partway through a batch (e.g., ISO → MM/DD/YYYY)
  4. Lat/lon swapped
  5. Exact duplicates (business columns identical, fresh/duplicated key options)
  6. Near-duplicates (slight timestamp offset and/or edited text)
  7. Null spike in one agency's records
  8. Closed date earlier than created date
  9. ZIP inconsistent with borough
  10. Complaint Type inconsistent with Descriptor
  11. Resolution Description contradicting Status
  12. PII in free-text fields (phone, email, name)
- **Evaluation corpus:** fixed-seed batches (target batch size 5,000 rows) per problem type: injected at a primary controlled rate (default 1%; structural/batch issues injected per batch) + clean control batches. Enough batches to yield stable detection-rate estimates (e.g., ≥10 injected batches / ≥500 positive injections per row-level type where feasible; adjust and report). Optionally a second rate (e.g., 5%) for sensitivity if quota/time allows.

### 5.3 Three detector families for all 12 problems (Task 3)

Every detector returns a common `Alert {problem_type, level, row_ids/columns, confidence, reason, evidence}`. Plan (final choice of algorithm per cell confirmed during implementation):

| # | Problem | Rule / schema detector | Statistical / ML detector | LLM review detector |
|---|---|---|---|---|
| 1 | Renamed/dropped column | exact schema contract check | header fuzzy-match + profile/drift comparison against baseline | expected schema + actual header/sample → identify rename/drop |
| 2 | Type change | dtype contract validation | inferred-type/parse-rate drift + column-profile anomaly | expected schema + sample values → type drift |
| 3 | Date format switch | format-pattern consistency per batch | change-point / two-proportion test on format indicators over row order | sample consecutive date values → format-change detection |
| 4 | Lat/lon swapped | NYC bounding-range check | multivariate density / IsolationForest on clean coordinates | coordinates + NYC bounds → flag swapped rows |
| 5 | Exact duplicates | hash duplicate detection on business columns | similarity/blocking nearest-neighbor (distance 0) | candidate pairs/rows → exact duplicate judgment |
| 6 | Near-duplicates | normalised blocking + exact-key candidate rules | blocking + TF-IDF/MinHash similarity + timestamp proximity classifier | candidate pairs → same-request judgment |
| 7 | Null spike (one agency) | absolute null-rate threshold by agency | per-agency binomial/z-score vs baseline + multiple-testing control | agency null summary + sample rows → identify spike |
| 8 | Closed < created | timestamp comparison | duration-distribution anomaly (robust z-score) | date pairs sample → invalid rows |
| 9 | ZIP vs borough | reference-map lookup | empirical P(borough\|ZIP) / smoothed frequency anomaly | sampled ZIP/borough rows → mismatch |
| 10 | Complaint vs Descriptor | reference legal-pair map | text classifier / co-occurrence probability P(complaint\|descriptor) | (complaint, descriptor) pairs → semantic mismatch |
| 11 | Resolution vs Status | status-specific contradiction phrase rules | text classifier / likelihood of resolution given status | (status, resolution) pairs → contradiction |
| 12 | PII in free text | regex/pattern checks (phone, email, patterns) | probabilistic NER (e.g., statistical model) + pattern scoring | free-text samples → extract phones/emails/names |

- LLM review uses Gemini free tier with structured JSON output (OpenAI paid key is a documented fallback only if free-tier quotas block the batch runs); sampling policy defined per problem (e.g., batch summary for aggregate problems, sampled rows/pairs for row-level problems, or candidate pairs). Same prompt/model pinned per detector; raw outputs cached.
- For fairness, every family runs on the same evaluation corpus and ground truth; LLM detection is reported at the sample rate actually used (no extrapolation hidden).

### 5.4 Measurement protocol (Task 4)

For each of the 12 problems × 3 families (plus hybrid):

| Metric | Definition |
|---|---|
| Detection rate | Row-level: injected rows flagged / injected rows; batch/column-level (problems 1–3, 7): injected batches/columns flagged / injected |
| False-alarm rate | Row-level FP on clean rows / clean rows; batch-level clean batches with any alert / clean batches; both shown where useful |
| Cost / million rows | LLM: measured tokens/row × list price × 1e6 (actual free-tier $ = 0 shown separately), plus call overhead; rule/stat: $0 API + estimated compute-hour cost at a stated cloud rate (laptop throughput also reported) |
| Throughput | rows/sec on this laptop (hardware recorded), including vectorised/parallel settings |
| Explanation clarity | rubric 0–3: 3 = row/column + field + specific reason + expected value; 2 = precise location + reason; 1 = batch-level/vague; 0 = unexplained score; averaged per detector family |

### 5.5 Hybrid pipeline (Task 5)

- Stage 1 — **Rules on every row/batch:** schema/dtype/date, geo bounds, exact dup, closed<created, ZIP–borough, complaint–descriptor, status–resolution phrase rules, PII regex.
- Stage 2 — **Statistics per batch:** null-spike tests, date format change-point, near-duplicate similarity, ML classifiers for semantic inconsistencies (complaint–descriptor, resolution–status), learned geo density; outputs candidates/confidence.
- Stage 3 — **LLM only where it adds value:** ambiguous flagged rows/pairs/columns (not explained by rule or with low rule confidence) + a small random audit sample (e.g., 0.5–1%) to catch what rules miss; responses become structured alerts with explanations.
- Deduplicate alerts, assign severity, and emit a per-batch report.
- **End-to-end measurement:** hybrid vs rules-only vs stats-only vs LLM-only on the full evaluation corpus: per-problem detection, overall precision/recall, false alarm rate, total LLM calls/tokens, cost per million rows, throughput, latency; plus ablations showing each stage's marginal contribution.

### 5.6 Scale & design (deliverable, max 2 pages in `RESULTS_B.md`)

- Extrapolate measured per-row and per-call numbers to **50M rows/day, 120 customers, heterogeneous schemas** (state base rates/peak factor/partition size assumptions from measurements).
- Cover: architecture (streaming/micro-batch ingestion, per-customer schema registry + LLM-assisted onboarding with human approval, vectorised rule engine, per-partition statistics, sampling/candidate routing to LLM, caching, audit store); cost breakdown per 1M / per day by component; latency budget; what changes at scale and why (e.g., rules stay per-row, statistical models become per-customer baselines, LLM becomes sampled/candidate-only with cheap-model routing and caching, schema-onboarding moves mostly to hybrid LLM+rules); failure modes, alert-fatigue controls, cost guardrails, backfills.

### 5.7 Project B milestones

- **B1** Download + profile raw 2023 data; real-issue report
- **B2** Clean pool + reference maps + train/eval split
- **B3** Injector (12 types) + ground-truth + evaluation corpus
- **B4** Rule detectors + eval
- **B5** Statistical/ML detectors + eval
- **B6** LLM review detectors + eval
- **B7** Full 12 × 3 measurement table
- **B8** Hybrid pipeline + end-to-end eval + ablations
- **B9** Scale design, `RESULTS_B.md`, Project B rows of `DECISION_MATRIX.md`

---

## 6. Decision matrix & AI usage note

- `DECISION_MATRIX.md` — one row per component/check, marked `rule` / `statistical` / `LLM` / `hybrid`, with the measurement that justifies it and honest trade-offs (auditability, determinism, maintenance, cost/latency). Includes Project A (arithmetic engine, regime comparison/explanation, clause tracing, free-text extraction, clarification/validation, rule authoring/update, FY change workflow) and Project B (each of the 12 checks, near-dup candidate generation, schema onboarding, alert routing, audit sampling).
- `AI_USAGE.md` — tools/models used (OpenCode coding agent, Gemini free tier, etc.), what each was used for, prompt/versioning notes, and **at least one concrete instance where AI output was wrong and how tests/measurements caught it** (recorded during implementation).

---

## 7. Execution plan — 6 stages

Each stage ends with: (1) a plain-language explanation of what was done, evidence/results, and what comes next; (2) git handling — Stage 1: local commit made by the assistant; **Stage 2 onward: the assistant only stages the files (`git add`), and the user writes the commit message, commits and pushes**; (3) only then do we start the next stage.

| Stage | Name | Main outputs | Assignment tasks covered |
|---|---|---|---|
| **0** | PRD & scaffolding | This PRD; repo skeleton (`project_a/`, `project_b/`, docs), `.gitignore`, `.env.example`, `requirements.txt`, git init, shared utilities plan | Deliverable structure |
| **1** | Project A — FY 2024-25 baseline rules, tests & hand-coded engine | Official FY 2024-25 rule pack with clause IDs (FY 2025-26 delta researched for Stage 3); shared input/output schema + trace format; **226 baseline test cases** (edge cases around every threshold); **34 official-calculator checks**; **50 plain-language descriptions**; hand-coded rules engine passing all tests | A1, A2, A3, A4 |
| **2** | Project A — LLM-compiled rules, query-time LLM, plain-language parser & baseline measurements | LLM-compiled rule JSON + review log + deterministic interpreter; query-time LLM implementation; plain-language parser + clarification flow evaluated on 50 descriptions; FY 2024-25 benchmark table (accuracy, 10× determinism, latency, cost/1,000, auditability) | A5, A6, A7, Task 4 baseline |
| **3** | Project A — FY 2025-26 law change + results + final design | Add FY 2025-26 rule text and new expected test cases/canaries; apply Finance Act 2025 changes to all 3 implementations (config/code edit, LLM recompile, query-time rule-text swap) with timed change log, breakages, silent-failure canaries; FY 2025-26 results; `RESULTS_A.md` (including ≤2-page final design); Project A rows of `DECISION_MATRIX.md`; AI-usage incident(s) | A8, A9, Task 5, Task 6, part of matrix/AI note |
| **4** | Project B — Raw profile, injector, rules & statistical/ML detectors | 2023 NYC 311 download + raw profile with real-issue counts/examples; clean pool + reference maps; 12-type corruption injector with ground truth; declarative rule detectors and statistical/ML detectors; per-detector evaluation for all 12 problems | B1, B2, B3, B4, B5 |
| **5** | Project B — LLM review, hybrid pipeline, end-to-end measurement & scale design | LLM review detectors for all 12 problems; hybrid pipeline; full 12 × 3 (+ hybrid) metrics table (detection, false alarms, cost/million, throughput, explanation clarity); `RESULTS_B.md` (including ≤2-page scale design); Project B rows of `DECISION_MATRIX.md`; AI-usage incident(s) | B6, B7, B8, B9, Tasks 3–6 |
| **6** | Final integration & reproducibility | `reproduce.py` one-command end-to-end reproduction; README; complete `DECISION_MATRIX.md`, `AI_USAGE.md`; cross-check every assignment requirement against artifacts; final commit and defence-interview cheat sheet | All deliverables |

Notes:
- **Pre-coding check (internal, every feature/check):** before writing code, silently run the 4 questions + mental model + simplest-alternative test and pick the approach. No extra files or user-facing write-up; final choices + measured evidence go into `DECISION_MATRIX.md`.
- Stage 1 is deliberately test-first: the test suite is committed before the engine code.
- The raw NYC 311 download (B1) may be started in the background during Stage 2/3 only if it does not delay the active stage; otherwise it stays in Stage 4 as planned.
- `reproduce.py` skeleton is created in Stage 0 and extended as each stage lands, so the final stage is integration/verification rather than a rewrite.

---

## 8. Risks & mitigations

| Risk | Mitigation |
|---|---|
| Gemini free-tier rate limits / quota for many LLM calls | Gemini free tier is primary. User has an OpenAI paid key as a fallback only if free-tier quota blocks measurements; model/provider is pinned and reported per result (never mixed silently). Pacing/backoff/retry, response cache, pre-registered stratified determinism subset if needed; actual N reported |
| Official calculator hard to automate | Try Playwright/Chromium; fall back to assisted capture; record evidence CSV/screenshots; target ≥30 verified cases |
| Tax rule ambiguity (rounding, marginal relief, old-regime 87A) | Resolve from official Act + official calculator, document interpretation and source; boundary tests |
| 2023 NYC dataset ~3M rows / API limits | Bulk CSV export/paged fetch, Parquet cache, vectorised pandas/DuckDB; resume logic; full year preferred |
| LLM output schema violations / nondeterminism | Strict JSON schema, low temperature, retries, raw logging, deterministic post-validation; report variance honestly |
| Too much scope for 2 days | Strict requirement-first prioritisation, parallel data download, reuse shared Gemini client/cost ledger; deliver all mandatory items before optional extras |
| Windows environment (no make/node) | Python-only CLI, `python reproduce.py`, PowerShell-compatible, pinned paths |

---

## 9. Resolved decisions (user answers)

1. **Scope & working style:** Build **both Project A and Project B in full**, in two subfolders (`project_a/`, `project_b/`), step by step in the 6 stages defined in §7. At the end of each stage I explain what was done and what is next before moving on.
2. **Gemini API key:** User will add the free-tier key to `D:\rules-vs-llms-take-home\.env` as `GEMINI_API_KEY=...` (not pasted in chat). No key existed at PRD time. Primary provider = Gemini free tier; model pinned once the key is available.
3. **LLM budget policy:** Gemini free tier is primary. The user also has an OpenAI paid key with credit as a **fallback** if free-tier quotas block full measurements; fallback usage must be explicit and reported per measurement.
4. **Git / submission:** User will push to GitHub after each stage. We initialise local git with clean per-stage commits; no remote is configured by us.
5. **Folder name:** `D:\rules-vs-llms-take-home` confirmed. The old empty `D:\fire ai assignment` folder is still locked by the running OpenCode process and can be deleted after OpenCode restarts.

---

## 10. Current environment findings

- Workspace contents moved to `D:\rules-vs-llms-take-home` (assignment PDF preserved). Old empty folder remains locked by the running OpenCode process and should be deleted after restart.
- Python 3.11.9; installed: pandas, numpy, pydantic, httpx, requests, pytest, scikit-learn, scipy, faker, tenacity, tqdm, jinja2. Not installed yet: google-genai, duckdb, pyarrow, rapidfuzz, spaCy etc. (will install).
- Git available; no `gh`, no `node`/`npm`, no `make`; `curl.exe` and `winget` present.
- Internet works; NYC Open Data API (`erm2-nwe9`) reachable. No LLM API key in environment.
- Hardware: 12 logical CPUs, 16 GB RAM, ~740 GB free on `D:`.
