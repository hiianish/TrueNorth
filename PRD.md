# Product Requirements Document — Rules vs LLMs: Income-Tax Engine and NYC 311 Data-Quality Layer

## 1. Overview

Build two systems that demonstrate when deterministic rules are the right tool, when statistical/ML methods are better, when an LLM earns its cost, and when a combination is required. Both systems must be measured against correctness, cost, latency, auditability and ease of change, with decisions backed by evidence rather than preference.

- **Project A — Income-tax engine:** salary-only Indian income tax for a salaried resident individual, old and new regimes, correct to the rupee, explainable line by line, and resilient to a Finance Act change. Users can describe themselves in plain language.
- **Project B — Data-quality layer:** detect 12 classes of data problems in NYC 311 Service Requests for calendar year 2023, compare rule, statistical/ML and LLM checks, and combine the winners in a hybrid pipeline that can scale to 50M rows/day across 120 customers with different schemas.

Core principle: **do not ask whether an LLM can solve a problem; ask whether it solves it better than the simplest reliable alternative** considering accuracy, cost, latency, reliability, auditability and maintainability.

## 2. Decision Framework

Every component and every Project B check is evaluated against four questions:

1. Can it be solved using explicitly defined conditions? → **Rule**
2. Does it require understanding language or meaning? → **LLM**
3. Can statistical or ML methods solve it better? → **Statistical / ML**
4. What happens if the result is incorrect? → determines how much verification, deterministic guarding and audit trail is required.

When more than one capability is needed, combine them (**hybrid**). Every final choice must be marked `rule`, `statistical`, `LLM` or `hybrid` in `DECISION_MATRIX.md` with the measurement that justifies it and honest trade-offs (auditability, determinism, cost, latency, maintenance).

## 3. Project A — Income-Tax Engine Requirements

### 3.1 Scope

In scope:

- Resident salaried individuals, salary income only.
- FY 2024-25 (AY 2025-26) baseline and FY 2025-26 (AY 2026-27) Finance Act 2025 changes.
- Old and new regimes with a recommendation, savings amount and reasons.
- Standard deduction, HRA exemption under section 10(13A)/Rule 2A, section 80C, 80CCD(1B), 80D (including senior-citizen parents and preventive check-up sub-limit), home-loan interest on a self-occupied house under section 24(b), section 87A rebate with applicable marginal relief, surcharge with marginal relief, and 4% health and education cess.
- Correctness to the rupee against official sources and the official Income Tax Department calculator.
- Clause-level trace for every rupee line item.
- Absorbing the Finance Act 2025 changes for FY 2025-26.

Out of scope: capital gains, business/professional income, house-property income other than self-occupied interest, other income heads, professional tax, employer NPS 80CCD(2), gratuity, leave encashment and perquisites. These must be rejected or excluded explicitly, not approximated.

### 3.2 Official sources and rule pack

- Use only official sources: Income-tax Act provisions as amended by Finance Act 2024 / Finance Act 2025, Income Tax Department guidance and the official Income Tax Department calculator.
- Store official source texts as plain-text extracts with URLs, retrieval date and a stable clause-ID map.
- Maintain curated rule text per financial year with `[CLAUSE: ...]` tags used by LLM calls and trace citations.
- Any conflict between an official FAQ and the Act/validation rules must be resolved in favour of the Act/validation rules and documented.
- Document interpretation decisions (rounding, rebate cliffs, marginal relief, senior-citizen slab display quirks) explicitly.

### 3.3 Input / output contract

- One shared structured input model (`TaxInput`) for all implementations: financial year, age category, gross salary, basic salary, dearness allowance, HRA received, rent paid, metro city, section 80C, 80CCD(1B), 80D self/family (including preventive and senior flag), 80D parents (including preventive and senior flag), and self-occupied home-loan interest.
- Optional deductions default to zero when not claimed; contradictory or incomplete values must be rejected or clarified rather than guessed.
- One shared structured result model (`TaxResult`): old-regime result, new-regime result, recommended regime, savings, reasons, and a trace.
- Each trace step records the step, label, official clause ID, amount, formula and detail.
- Money is handled in integer rupees / Decimal with a documented half-up rounding rule matching the official calculator.
- All three implementations expose the same `calculate(input)` contract and are evaluated on the same test suite.

### 3.4 Three implementations

1. **Hand-coded rules:** rules written by the candidate as code and versioned configuration; no LLM at runtime.
2. **LLM at query time:** for each request, the model receives the relevant official rule text and structured input and must produce the answer itself, with no calculator tools or hidden code execution. This is a benchmark arm, not a requirement to ship it.
3. **LLM-compiled rules:** an LLM converts official rule text into an executable rule configuration once; the output is reviewed line by line against the sources, recorded in a review log, and then executed by a deterministic interpreter with no LLM at runtime.

All LLM calls must use provider-enforced structured output (Pydantic / JSON schema) and client-side validation. Prompts live in a project-local prompts folder; schemas live in a project-local schemas folder. Provider/model is pinned and recorded in every measurement artifact; provider fallback is allowed only explicitly and must never be mixed silently.

### 3.5 Plain-language input

- Turn free-text descriptions into structured inputs using a hybrid pipeline: LLM extraction with a strict schema → deterministic validation and clarification layer.
- Support varied styles: formal, terse, Hinglish, Indian number shorthand (lakh/crore), monthly vs annual amounts, CTC/in-hand ambiguity, missing fields, contradictions and out-of-scope mentions.
- When required information is missing, ambiguous or contradictory, the system must ask a specific clarifying question instead of guessing.
- Optional deductions not mentioned default to not claimed; this policy must be explicit in outputs and tests.
- LLM outputs are never accepted as tax values without deterministic validation.

### 3.6 Test suite requirements

- At least **200 structured test cases** with expected old-regime tax, new-regime tax and recommended regime, covering boundaries around every threshold: slab edges, 87A limits and marginal-relief bands, standard deduction, HRA least-of-three and 10% thresholds, 80C/80CCD(1B)/80D caps (including senior parents and preventive sub-limit), home-loan cap, surcharge thresholds and marginal relief, cess/rounding edges, age categories, low/high incomes and crossover points.
- At least **30 cases checked against the official Income Tax Department calculator**, recorded with inputs, outputs, date and evidence.
- **50 plain-language descriptions** in varied styles with expected status (ready / needs clarification / contradictory / out of scope), expected extracted fields and expected clarification topics.
- Invariant/property tests (e.g., caps never exceeded, deductions not allowed in new regime, monotonic marginal relief, identical outputs across repeated runs).
- FY 2025-26 canary tests: cases that must change under Finance Act 2025, cases that must not change (old regime, surcharge, disallowed deductions), and partial-update mutants (new slabs with old rebate, new rebate with old slabs, accidental old-regime change).

### 3.7 Measurement requirements — Project A

For each implementation, for FY 2024-25 and FY 2025-26:

| Metric | Definition |
|---|---|
| Rupee-exact accuracy | % of cases where old tax, new tax and recommendation match expected to the rupee; plus MAE and error counts |
| Determinism | Same input repeated 10×: exact-match consistency, distinct outputs, per-field variance (full suite for deterministic engines; pre-registered stratified subset for query-time LLM, actual N reported) |
| Latency | Per-request wall-clock mean, p50, p95 |
| Cost per 1,000 requests | Token usage × published list price; free-tier actual cost shown separately; compiled rules include amortised compile cost |
| Auditability | % of rupee line items with a correct clause ID; deterministic engines verified programmatically; query-time LLM evaluated by clause-key matching |
| FY 2025-26 change log | Wall-clock time per implementation, lines/files changed, what broke, silent failures before/after canary, final accuracy |

Artifacts: per-case predictions, summary metrics, raw LLM token/latency metadata and hardware/date notes. Numbers in `RESULTS_A.md` must be generated from these artifacts.

### 3.8 Final design requirement — Project A

In `RESULTS_A.md` (max 2 pages): choose the architecture to ship to **100,000 users**. Label every component `rule`, `LLM` or `hybrid`, justify each with the measured accuracy, determinism, latency, cost/1,000 and auditability, include runtime flow, failure handling/fallback, human-review gate, unit economics at 100,000 users, and a concrete process for keeping the system correct through the next Budget.

## 4. Project B — NYC 311 Data-Quality Layer Requirements

### 4.1 Dataset and scope

- Dataset: NYC 311 Service Requests (`erm2-nwe9`) from NYC Open Data, requests created in calendar year 2023.
- Record the exact query, row count, SHA-256 and download date in a manifest; raw data and caches are not committed.
- The 12 problem types to detect:
  1. Renamed or dropped column
  2. Column type change (e.g., numbers arriving as strings)
  3. Date format switch partway through a batch
  4. Latitude / longitude swapped
  5. Exact duplicates
  6. Near-duplicates (same request, slightly altered timestamp or text)
  7. Null spike in one agency's records
  8. Closed date earlier than created date
  9. ZIP code inconsistent with borough
  10. Complaint Type inconsistent with Descriptor
  11. Resolution Description contradicting Status
  12. Personal data (phone numbers, emails, names) inside free-text fields

Out of scope: dashboards/UI, real-time streaming deployment, non-2023 data, and fixing/editing the raw dataset.

### 4.2 Raw profiling

- Profile the real 2023 data with code: schema/dtypes, missingness by column and agency, exact duplicates, date anomalies, coordinate anomalies, ZIP–borough cross-tab anomalies, Complaint Type × Descriptor inconsistencies, Status/Resolution contradictions, PII-like patterns in free text and cardinalities.
- Record each real issue with count, rate, method, affected columns/agencies and 3–5 real examples.
- Output a machine-readable profile and a readable markdown summary in `project_b/results/`.

### 4.3 Reference knowledge, clean pool and corruption injector

- Split rows deterministically by hash (e.g., 70% train / 30% held-out evaluation) so reference maps and models never learn from evaluation rows.
- Build reference knowledge from the train split: schema/type baseline, ZIP→borough consensus map, Complaint Type→Descriptor legal-pair map/co-occurrence counts, agency/global null-rate baselines, clean geographic/duration statistics and text baselines for ML models.
- Build a clean pool: rows passing defined validity rules, sampled only from the held-out split, with no exact duplicate business rows. This is test material, not a cleaned version of the raw dataset.
- Implement a deterministic, seedable injector that takes a clean batch and injects each of the 12 problem types at a controlled rate and returns both the corrupted batch and ground truth (problem type, impacted rows/batches/columns, mutation details). It must support structural/batch-level mutations and row-level mutations.
- Evaluation corpus: fixed-seed batches (target 5,000 rows), primary row-level injection rate ~1% (enough batches to yield stable estimates, e.g., 10 injected batches per problem) plus clean control batches; batch/structural problems injected once per batch.

### 4.4 Three detector families — all 12 problems

Every detector returns a common structured alert: `problem_type`, level (row/batch), affected row IDs/columns, confidence, reason and evidence. For each of the 12 problems, implement:

1. **Declarative rules / schema checks:** exact schema contract, dtype contracts, date-format regex, NYC geographic bounds, exact duplicate hash, legal-pair lookup, ZIP→borough map, status/contradiction phrase rules, regex PII.
2. **Statistical / ML detectors:** change-point/two-proportion test for date formats, robust coordinate/duration anomaly scores, binomial z-tests with multiple-testing control for agency null spikes, smoothed conditional probabilities P(borough|ZIP), P(complaint|descriptor), TF-IDF/cosine similarity for near-duplicates, and trained text classifiers (e.g., TF-IDF + logistic regression) for resolution/status contradictions and PII. Models are trained only on the train split.
3. **LLM review:** structured-output review per batch (batch summary for schema/type/date/null-spike problems) or on sampled rows/pairs for row-level problems. Prompts and schemas live in `project_b/prompts/` and `project_b/schemas/`; output is constrained by `LLMReviewAnswer`; raw responses/token usage are cached.

Fairness requirements:

- Every family is evaluated on the same evaluation corpus and ground truth.
- LLM detection is reported at the sample rate actually used; no hidden extrapolation.
- Detectors never receive ground truth labels at detection time.

### 4.5 Measurement requirements — Project B

For every problem type × detector family (plus hybrid):

| Metric | Definition |
|---|---|
| Detection rate | Row-level: injected rows flagged / injected rows. Batch/column-level (schema, type, date format, null spike): injected batches flagged / injected batches |
| False-alarm rate | Row-level: clean rows flagged / clean rows. Batch-level: clean control batches flagged / clean batches |
| Cost per million rows | LLM: measured tokens × list price scaled to 1M rows (free-tier actual $0 shown separately) plus call overhead; rules/statistics: $0 API + compute-hour estimate at stated cloud rate and laptop throughput |
| Throughput | Rows/sec on the laptop (hardware recorded) |
| Explanation clarity | Rubric 0–3: 3 = row/column + field + specific reason + expected value; 2 = precise location + reason; 1 = batch-level/vague; 0 = unexplained score |

### 4.6 Hybrid pipeline

- Layer 1: run declarative rules on every row/batch.
- Layer 2: run statistical/ML checks per batch (null spikes, change-point, near-duplicate similarity, text classifiers, learned baselines).
- Layer 3: call the LLM only where it adds value — rule/statistical disagreement or ambiguous rows/pairs, plus a small deterministic random audit sample (e.g., 0.5%) to catch what rules/statistics miss. Batch-level LLM only when rule/statistical batch verdicts disagree.
- Deduplicate alerts across layers, assign severity, and emit a per-batch report.
- End-to-end measurement: hybrid vs rules-only vs statistical-only vs LLM-only on the same corpus: per-problem detection, overall precision/recall, false-alarm rate, total LLM calls/tokens, cost per million rows, throughput/latency, explanation clarity, and ablations showing each layer's marginal contribution.

### 4.7 Scale and design requirement — Project B

In `RESULTS_B.md` (max 2 pages): project cost and latency at **50M rows/day across 120 customers with different schemas** using measured per-row/per-call numbers. Cover architecture (ingestion/micro-batches, per-customer schema registry + LLM-assisted onboarding with human approval, vectorised rules, per-partition statistics, candidate/sample routing to LLM, caching, audit store), cost breakdown per 1M/per day, latency budget, what changes at scale and why, failure modes, alert-fatigue controls, cost guardrails and backfills.

## 5. Deliverables

| Deliverable | Location | Required content |
|---|---|---|
| Project A code | `project_a/` | All three implementations, plain-language parser, test suite, rule packs, prompts, schemas |
| Project A results | `RESULTS_A.md` | Comparison table, FY 2025-26 change log (time, breakages, silent failures), final design (max 2 pages) |
| Project B code | `project_b/` | Profiler, corruption injector, 3 detector families, hybrid pipeline, prompts, schemas, tests |
| Project B results | `RESULTS_B.md` | Real 2023 issues found, per-problem/per-detector detection–false-alarm–cost–throughput–clarity table, hybrid results, scale design (max 2 pages) |
| Decision matrix | `DECISION_MATRIX.md` | One row per component/check marked rule / statistical / LLM / hybrid with the measurement that justifies it and trade-offs |
| AI usage note | `AI_USAGE.md` | Which AI tools were used, for what, and 3–4 concrete cases where AI was wrong and how they were caught |
| Reproducibility | `reproduce.py` | One command reproduces every reported number; flags for project selection and optional live LLM runs |

## 6. Non-Functional Requirements

- **Language/runtime:** Python 3.10+; CPU-only laptop; no Make/Node requirement.
- **Single-command reproducibility:** `python reproduce.py` runs deterministic tests, recomputes measurements from saved artifacts and regenerates reported tables; LLM measurement runs are seeded/pinned and can be replayed offline from saved outputs where possible. Raw data and API keys are never committed.
- **Clean structure:** one root README plus one README per project; prompts and schemas within each project folder; shared LLM client/pricing/prompt loader in `common/`.
- **Explicit failure:** unsupported years, schema violations, missing data or LLM errors must raise or be recorded — never silently accepted. The request that would cross a free-token daily budget must be prevented by a preflight token estimate and guard.
- **Determinism and seeds:** all experiments use fixed seeds; train/eval splits are hash-based; model/provider/prompt versions are recorded in artifacts.
- **Security/privacy:** `.env` secrets and raw downloaded data stay untracked; official/private data is handled read-only; synthetic PII is used only for controlled testing.
- **Measurement honesty:** report list-price cost and free-tier actual cost separately; report actual sample counts/sample rates for LLM review; report failures and regressions rather than hiding them.

## 7. Risks and Mitigations

| Risk | Mitigation |
|---|---|
| Provider free-tier quota/rate limits block LLM measurements | Pin provider/model; explicit documented fallback with provider/model recorded per measurement; cache raw responses; estimate tokens before live runs and enforce a daily budget guard |
| LLM output is valid JSON but semantically/arithmetically wrong | Provider-enforced structured output + independent oracle/test suite + deterministic validation; LLMs never own tax arithmetic or unreviewed rules |
| Official calculator/FAQ conflicts or display quirks | Resolve from the Act/validation rules and official calculator; record interpretation decisions and evidence |
| Raw 2023 NYC data is large (~3.2M rows) | Deterministic paged download, Parquet cache, resumable parts, SHA-256 manifest, DuckDB aggregation |
| Detectors overfit or leak rows between reference and evaluation | 70/30 hash split; reference maps and ML models use train only; clean evaluation pool from held-out rows; disclosed stratified LLM panels |
| High false-alarm rate or high LLM cost at scale | Measure FAR per detector; route only disagreements/candidates + small audit sample to the LLM; report cost per million rows and ablations; prefer rules/statistics where they win |
| Free-token budget exceeded by LLM benchmark | Dry-run token estimate (`project_b/results/llm_budget.json`), conservative prompt estimate × safety factor + output buffer, hard refusal above configured max tokens, cached predictions so a stopped run can resume |
| Environment constraints (Windows/PowerShell, no Node) | Pure Python/CLI scripts; repo-root-relative paths; documented dependency setup |

## 8. Acceptance Criteria

- Project A: all three implementations pass the structured test suite; ≥200 structured cases, ≥30 official calculator checks, 50 plain-language cases; 10× determinism, latency, cost/1,000 and clause-trace auditability measured; FY 2025-26 change log records time, breakages and silent failures; final design with labelled components and unit economics.
- Project B: raw profile documents real 2023 issues with counts and examples; deterministic 12-type injector with ground truth; every problem type has rule, statistical/ML and LLM review detectors; hybrid pipeline implemented; all measurement metrics reported per problem and family; scale design covers 50M rows/day × 120 heterogeneous customers; LLM review runs within the single-run free-token budget guard.
- Cross-cutting: `DECISION_MATRIX.md`, `AI_USAGE.md`, READMEs and `reproduce.py` complete and consistent with measured artifacts; tests pass offline; no secrets or raw data committed.
