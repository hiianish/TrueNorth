# TrueNorth — Rules vs LLMs, Measured

A practical engineering study of **when deterministic rules beat LLMs, when statistical methods win, and when a hybrid design is the right answer** — applied to Indian income-tax calculation for salaried individuals.

> **Current scope:** the income-tax engine (old & new regimes, FY 2024-25 and FY 2025-26, plain-language input, three implementations, full measured evaluation) and the NYC 311 data-quality module (2023 raw profile, 12-type corruption injector, rule and statistical/ML detectors with measured results; LLM review, hybrid pipeline and scale design still to come).

---

## Why this exists

Tax calculation looks like a good job for an LLM until you need the answer to be **correct to the rupee**, explainable line-by-line, and cheap at scale. This project tests that assumption with measurements rather than opinions:

- **Rule-based engine** → exact, deterministic, instant, auditable, free.
- **LLM-compiled rules** → an LLM turns official legal text into an executable rulebook once; humans review it; execution remains deterministic.
- **LLM at query time** → the model reads the law and calculates on every request.
- **Hybrid input layer** → an LLM turns messy English/Hinglish into structured facts, while deterministic rules validate, ask clarifying questions, and compute.

The same four questions were answered before building each component:

1. Can it be solved with explicitly defined conditions?
2. Does it require understanding language?
3. Can statistical methods solve it better?
4. What happens if it is wrong?

| Question | Preferred approach |
|---|---|
| Do I know the exact conditions? | **Rules** |
| Do I need to discover unusual patterns? | **Statistics / ML** |
| Do I need to understand meaning and context? | **LLM** |
| Need more than one? | **Hybrid** |

---

## Results at a glance

### Tax calculation (414 structured test cases: 226 FY 2024-25 + 188 FY 2025-26)

| Implementation | Exact answers | Deterministic 10× | Mean latency | Cost / 1,000 requests | Clause-traced |
|---|---|---|---|---|---|
| **Hand-coded rules** | **414 / 414 (100%)** | Yes | **0.40 ms** | **$0** API | **100%** |
| **LLM-compiled rules** (reviewed, runs offline) | **414 / 414 (100%)** | Yes | **0.62 ms** | **$0** API (one-time compile $0.0065) | **100%** |
| **LLM at query time** (`gpt-4o-mini`, structured output) | **8.0%** FY24 / **8.5%** FY25 | 11% / 20% of cases identical | 5.5–5.7 s | ~$0.78–0.80 | Full audit pass 0% / 0% |

- **68 / 68** official CBDT calculator cross-checks matched on total tax (34 for AY 2025-26 + 34 for AY 2026-27).
- **Plain-language parser** (`gpt-4o-mini`, schema-enforced): 50/50 valid structured responses; 84% status accuracy; 82.9% field accuracy on ready cases; deterministic validation turns missing/ambiguous/contradictory input into clarifying questions instead of guesses.
- **Structured outputs** (Pydantic schemas sent to the provider, not just requested in the prompt) eliminated malformed JSON and schema errors; they did **not** make the model's arithmetic correct — which is the core lesson.

Full numbers, the FY 2025-26 law-change log (time, breakages, silent failures) and the shipped design are in **[RESULTS_A.md](RESULTS_A.md)**. Per-component decisions and trade-offs are in **[DECISION_MATRIX.md](DECISION_MATRIX.md)**.

---

## Architecture

```text
                         User's plain-language salary description
                                          │
                                          ▼
                   ┌─────────────────────────────────────────────┐
                   │  LLM — language understanding only          │
                   │  Pydantic-enforced structured extraction    │
                   └──────────────────┬──────────────────────────┘
                                      ▼
                   ┌─────────────────────────────────────────────┐
                   │  Rules — validation & clarification         │
                   │  missing / ambiguous / contradictory?       │
                   │        → ask a specific question, STOP      │
                   └──────────────────┬──────────────────────────┘
                                      ▼  ready structured input
                   ┌─────────────────────────────────────────────┐
                   │  Rules — tax engine (deterministic)         │
                   │  HRA → standard deduction → 80C/80CCD/80D   │
                   │  → 24(b) → slab tax → 87A → surcharge       │
                   │  → cess → old vs new + clause-level trace   │
                   └──────────────────┬──────────────────────────┘
                                      ▼
                    Recommended regime + exact rupee breakdown + reasons

   Offline (when tax law changes):
   Official Act text → LLM rule compiler (structured output) → human review
                     → official calculator checks + canary tests → reviewed rules JSON
```

**Shipped choice:** LLM for language, rules for tax. LLM at query time is built and measured only as a benchmark arm; LLM-compiled rules are an offline authoring accelerator with mandatory review and tests.

---

## What's in the repository

| Path | Purpose |
|---|---|
| `project_a/` | Income-tax engine: three implementations, parser, rule packs, tests and measured results |
| `project_b/` | NYC 311 data-quality module: profiler, 12-type corruption injector, rule + statistical/ML detectors, measured results |
| `project_a/prompts/` | Project A LLM prompt templates (sectioned, versioned markdown) |
| `project_a/schemas/` | Project A Pydantic models: engine input/output + structured-output schemas |
| `common/` | Shared LLM client (retries, timeouts, token accounting, schema enforcement) and pricing/cost helpers |
| `RESULTS_A.md` | Comparison tables, FY 2025-26 change log, final design |
| `DECISION_MATRIX.md` | Component → rule / statistical / LLM / hybrid with the evidence behind it |
| `AI_USAGE.md` | Which AI tools were used and concrete mistakes they made (and how tests caught them) |
| `reproduce.py` | One-command reproduction of tests, measurements and summary artifacts |
| `project_a/rules/` | Official source text extracts, clause map, curated rule texts for FY 2024-25 & FY 2025-26 |

---

## Quick start

```powershell
python -m pip install -r requirements.txt
python -m playwright install chromium        # only needed to re-run official-calculator checks
# create .env with GEMINI_API_KEY (free tier) and/or OPENAI_API_KEY (optional fallback)

# Recompute deterministic measurements, rebuild LLM summaries from saved predictions, then test
python reproduce.py --project a

# Run only the test suite (no network; LLM summary checks skip until summaries are rebuilt)
python -m pytest project_a/tests -q

# Try the engine on a structured input
python -m project_a.cli calc --engine hand --input '{"financial_year":"FY2025-26","gross_salary":1500000}'

# Try a plain-language query (uses the configured LLM key)
python -m project_a.cli parse "I am 32, gross salary 15 lakh, 80C 1.5 lakh, rent 20k per month in Mumbai, HRA 2.4 lakh, basic 7.2 lakh"

# Re-run live LLM measurements with the fallback model (uses API credit)
python reproduce.py --project a --live-llm --concurrency 4
```

Configuration lives in `.env` (never committed). The client uses Gemini free tier as primary and accepts `OPENAI_API_KEY` (or `OPEN_AI_KEY`) as a fallback.

---

## Design principles

- **Determinism where the answer is a number.** Tax arithmetic, caps, rebates, surcharge, rounding and regime comparison are pure functions over versioned rule configs.
- **LLM only where language is the problem.** Free-text extraction and offline rule compilation are the only places a model is used; even there, outputs are schema-enforced and checked.
- **Every rupee has a clause.** Results emit a trace step with amount, formula and official clause ID for each line; tests verify trace coverage and arithmetic identities.
- **Test the law, not just the code.** Independent oracle, boundary cases around every threshold, official-calculator cross-checks, unchanged-provision canaries and simulated partial-update mutants.
- **Measure, don't assume.** Accuracy, 10× determinism, latency, cost per 1,000 requests, auditability and change-time are all recorded from raw artifacts.
- **No silent failures.** Unsupported years raise loudly; stale rules or wrong LLM numbers are caught by canaries; model errors are recorded, never hidden.

---

## Roadmap

- [x] Income-tax engine — old & new regimes, FY 2024-25 and FY 2025-26
- [x] Three implementations + plain-language parser with clarifying questions
- [x] Structured outputs, official-calculator checks, law-change canaries
- [ ] Data-quality checks for NYC 311 service requests — profiling, injector, rule + statistical/ML detectors measured; LLM review, hybrid pipeline and scale design pending
- [ ] Unified decision matrix and end-to-end reproduction for both modules
