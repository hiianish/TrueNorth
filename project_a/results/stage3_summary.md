# Stage 3 / Task 5 summary — FY 2025-26 (AY 2026-27)

Finance Act 2025 changes applied: new-regime slabs (s.25) and s.87A rebate ₹12,00,000 / ₹60,000 with marginal relief (s.20). Everything else (old regime, deductions, surcharge, cess, standard deduction) stayed unchanged and is protected by canary tests.

## Test suite and official checks

- Structured cases: **414** total — FY 2024-25: 226, FY 2025-26: 188
- Official CBDT calculator checks: **34** FY 2024-25 + **34** FY 2025-26 = **68** (all total-tax matches: 68)

## Deterministic implementations (structured inputs)

| Implementation | Cases exact (all 414) | FY24 exact | FY25 exact | Deterministic 10× | Mean latency | API cost/1,000 | Clause-traceable |
|---|---|---|---|---|---|---|---|
| Hand-coded rules | 100.0% (414/414) | 100.0% | 100.0% | yes (10×, 4140 calls) | 0.65 ms | $0 API | 100.0% |
| LLM-compiled rules | 100.0% (414/414) | 100.0% | 100.0% | yes (10×, 4140 calls) | 0.64 ms | $0 API | 100.0% |

LLM compile calls: [{"financial_year": "FY2024-25", "provider": "gemini", "model": "gemini-3.5-flash-lite", "prompt_tokens": 3245, "completion_tokens": 1713, "latency_s": 3.7092, "attempts": 2, "schema_enforced": false, "one_time_cost_usd_list_price": 0.005256}, {"financial_year": "FY2025-26", "provider": "openai", "model": "gpt-4o-mini", "prompt_tokens": 4125, "completion_tokens": 1138, "latency_s": 16.1614, "attempts": 1, "schema_enforced": true, "one_time_cost_usd_list_price": 0.00130155}]

## LLM at query time — structured output enforced (OpenAI `gpt-4o-mini`)

| Metric | FY 2024-25 baseline | FY 2025-26 |
|---|---|---|
| Model | gpt-4o-mini | gpt-4o-mini |
| Prompt version | query_time_v3_structured | query_time_v3_structured |
| Calls / valid JSON (schema enforced) | 226 / 226 | 188 / 188 |
| Both regimes rupee-exact | 13.7% | 13.8% |
| Recommendation exact | 94.7% | 92.6% |
| Old regime MAE (₹) | 419739.87 | 502207.79 |
| New regime MAE (₹) | 417401.83 | 361914.28 |
| Latency mean / p50 / p95 (s) | 6.89 / 6.58 / 8.87 | 7.20 / 6.78 / 9.51 |
| Prompt / completion tokens mean | 3140.91 / 646.80 | 3219.95 / 666.59 |
| List cost / 1,000 requests ($) | 0.8592 | 0.8829 |
| Citation coverage | 100.0% | 100.0% |
| Citation valid-clause rate | 79.8% | 40.6% |
| Full audit pass rate | 0.9% | 0.0% |

Structured-output query-time determinism (10 repeats per case, `gpt-4o-mini`):
- FY 2024-25: 9 cases × 10 = 90 calls; both totals identical in 11.1% of cases; full JSON identical in 0.0% of cases.
- FY 2025-26: 10 cases × 10 = 100 calls; both totals identical in 0.0% of cases; full JSON identical in 0.0% of cases.

## Parser + clarification — structured output (OpenAI `gpt-4o-mini`)

- Valid responses: 50/50; schema enforced: 50/50; model: gpt-4o-mini / openai
- Status accuracy: 88.0%; ready cases fully correct: 26/30; ready field accuracy: 95.8%; cases with false assumptions: 4; clarification topic recall: 70.0%
- Latency mean/p95: 3.36s / 4.19s; list cost/1,000 queries: $0.4306

## Task 5 change log

| Implementation | Before change | Change applied / time | What broke | Silent failures | Final accuracy |
|---|---|---|---|---|---|
| Hand-coded rules | FY25 requests fail loudly: 5/5 ValueError; silent: 0 | Added 1 config file; apply 0.0016s + verify 0.2841s | None after config added | 0 (mutants: 3/3 caught) | 100.0% (414 cases) |
| LLM-compiled rules | FY25 requests fail loudly: 5/5 ValueError; silent: 0 | Recompiled rulebook with gpt-4o-mini (schema enforced=True), 16.1614s, 4125+1138 tokens, $0.001302 list cost; verify 0.2725s | No numeric errors in LLM output; review normalized formatting only | 0 after review | 100.0% (414 cases) |
| LLM at query time (gpt-4o-mini) | 5/5 canary answers silently wrong (always used FY24 rule text) | Added FY rule-text selector + prompt files; canary after run 33.527s | Stale rule text caused silent wrong answers; after fix canaries still wrong on 5/5 due to model arithmetic | 5 before; canary tests detect model errors after (no false acceptance) | 13.8% both-exact on FY25 suite (188 cases) |

*Task 5 canary mutants (hand-coded config): M1_new_slabs_old_rebate, M2_new_rebate_old_slabs, M3_old_regime_accidentally_changed — 3/3 caught.*

