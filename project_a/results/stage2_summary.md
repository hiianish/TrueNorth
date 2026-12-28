# Stage 2 baseline measurements — FY 2024-25 (AY 2025-26)

All numbers below are generated from raw artifacts in `project_a/results/`. Free-tier actual API spend is $0; list-price costs are shown for comparability.

## Structured test suite (226 cases)

| Implementation | Exact full breakdown | Deterministic 10× | Latency mean / p95 | Cost / 1,000 requests | Clause-traceable |
|---|---|---|---|---|---|
| Hand-coded rules | 100.0% (226/226) | yes (10× on 226 cases) | 0.28 ms / 0.58 ms | $0 API + ~$0.000003 compute | 100.0% |
| LLM-compiled rules | 100.0% (226/226) | yes (10× on 226 cases) | 0.44 ms / 0.58 ms | $0 API + ~$0.000005 compute | 100.0% |

One-time compile cost (LLM-compiled rules): 3245 input + 1713 output tokens, 3.71s, $0.005256 list price (amortized: $0.005256/1k at 1k requests; $0.00000526/1k at 1M requests).


## LLM at query time (gemini-3.5-flash-lite)

| Metric | Value |
|---|---|
| Calls / valid JSON | 226 (218 valid, 8 errors) |
| Both regimes exact | 17.7% |
| Both regimes + recommendation exact | 17.7% |
| Both regimes exact (valid JSON only) | 18.3% |
| Recommendation exact | 95.1% |
| Old regime exact | 28.8% |
| New regime exact | 23.0% |
| Old MAE (₹) | 164742.80 |
| New MAE (₹) | 115804.76 |
| Latency mean / p50 / p95 (s) | 3.18 / 2.71 / 5.59 |
| Prompt tokens mean | 2975.00 |
| Completion tokens mean | 920.65 |
| List cost / 1,000 requests ($) | 3.19 |
| Citation coverage | 96.5% |
| Citation valid-clause rate | 96.5% |
| Key clause-family match rate | 96.4% |
| Full audit pass rate | 96.0% |

API errors: 8/226 (3.5%); calls with retry: 98; mean attempts (valid): 2.08.

## Determinism — LLM at query time (10 repeats per case)

*Model for this phase:* `gemini-3.1-flash-lite` (accuracy phase used `gemini-3.5-flash-lite`). The primary model hit its free-tier daily quota during Stage 2 (500 requests/day), so the determinism phase used Gemini 3.1 Flash-Lite free tier; the model is recorded per artifact and this is disclosed as a limitation.

| Metric | Value |
|---|---|
| Cases × repeats | 9 × 10 = 90 calls |
| Cases with identical old-regime tax across 10 runs | 100.0% |
| Cases with identical new-regime tax across 10 runs | 100.0% |
| Cases with both totals identical | 100.0% |
| Cases with identical full JSON output | 100.0% |
| Mean full-output modal share | 100.0% |

## Plain-language parser + clarification (50 descriptions)

| Metric | Value |
|---|---|
| Valid responses | 49/50 (API errors: 1) |
| Status accuracy (overall / valid-only) | 98.0% / 100.0% |
| Per-status accuracy | ready: 30/30; needs_clarification: 11/11; contradictory: 5/6; out_of_scope: 3/3 |
| Ready cases fully correct | 30/30 (100.0%) |
| Ready field accuracy | 100.0% (480/480) |
| Cases with false assumptions | 0 |
| Clarification topic recall | 95.0% (19/20) |
| Cases where ≥1 expected clarification asked | 100.0% |
| Latency mean / p95 (s) | 1.94 / 3.94 |
| Prompt / completion tokens mean | 1349.22 / 309.94 |
| List cost / 1,000 queries ($) | 1.1796 |
