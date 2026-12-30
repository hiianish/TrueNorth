# Project B — LLM review vs rule/statistical/hybrid

- Generated: 2026-12-30T00:15:41+00:00
- Provider / model: `openai` / `gpt-4o-mini` (prompt `project_b_llm_review_v1_structured`), structured output enforced.
- Evaluation: 10 injected batches × 5,000 rows per problem at 1.0% row rate + 10 clean controls.
- Dataset splits: clean eval pool 217,532 rows (held-out hash split); clean train sample 72,495 rows.

## Detection / false-alarm comparison

| Problem | Level | Rule det / FAR | Stat det / FAR | LLM-only det / FAR (scope) | Rules+stats det / FAR | Hybrid det / FAR | Hybrid LLM calls | Hybrid tokens | Hybrid cost/1M batch rows |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| renamed or dropped column | batch | 100.0% / 0.0% | 100.0% / 0.0% | 100.0% / 0.0% (batch) | 100.0% / 0.0% | 100.0% / 0.0% | 0 | 0 | $0.0000 |
| column type change | batch | 100.0% / 0.0% | 100.0% / 0.0% | 100.0% / 0.0% (batch) | 100.0% / 0.0% | 100.0% / 0.0% | 0 | 0 | $0.0000 |
| date format switch | batch | 100.0% / 0.0% | 100.0% / 0.0% | 100.0% / 0.0% (batch) | 100.0% / 0.0% | 100.0% / 0.0% | 0 | 0 | $0.0000 |
| lat lon swapped | row | 100.0% / 0.0% | 100.0% / 0.0% | 23.8% / 3.9% (panel) | 100.0% / 0.0% | 100.0% / 0.0% | 20 | 29,931 | $0.0573 |
| exact duplicates | row | 100.0% / 0.0% | 100.0% / 0.0% | 7.0% / 0.8% (panel) | 100.0% / 0.0% | 100.0% / 0.0% | 20 | 57,332 | $0.0878 |
| near duplicates | row | 50.0% / 0.0% | 98.6% / 0.0% | 3.8% / 1.1% (panel) | 99.4% / 0.0% | 99.4% / 0.0% | 20 | 71,594 | $0.1217 |
| null spike agency | batch | 100.0% / 0.0% | 100.0% / 0.0% | 100.0% / 100.0% (batch) | 100.0% / 0.0% | 100.0% / 0.0% | 0 | 0 | $0.0000 |
| closed before created | row | 100.0% / 0.0% | 100.0% / 0.0% | 24.8% / 0.3% (panel) | 100.0% / 0.0% | 100.0% / 0.0% | 20 | 32,726 | $0.0507 |
| zip borough mismatch | row | 100.0% / 0.0% | 100.0% / 0.0% | 15.2% / 5.3% (panel) | 100.0% / 0.0% | 100.0% / 0.0% | 20 | 24,763 | $0.0432 |
| complaint descriptor mismatch | row | 100.0% / 0.0% | 85.0% / 0.0% | 17.6% / 6.2% (panel) | 100.0% / 0.0% | 100.0% / 0.0% | 20 | 31,712 | $0.0721 |
| resolution status contradiction | row | 100.0% / 0.0% | 100.0% / 0.0% | 26.2% / 2.3% (panel) | 100.0% / 0.0% | 100.0% / 0.0% | 20 | 33,039 | $0.0600 |
| pii in free text | row | 72.4% / 0.0% | 100.0% / 0.0% | 31.2% / 0.0% (panel) | 100.0% / 0.0% | 100.0% / 0.0% | 20 | 43,780 | $0.0871 |

## LLM token usage

| Scope | Calls planned | Calls done | Errors | Prompt tokens | Completion tokens | Total tokens | List cost (USD) | Rows sent to LLM |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| llm_only | 240 | 240 | 11 | 752,924 | 64,092 | 817,016 | $0.1514 | 12,000 |
| hybrid | 160 | 160 | 0 | 304,096 | 20,781 | 324,877 | $0.0581 | 3,694 |

## Overall micro-averaged summary

| Family | Row-level precision | Row-level recall | Row-level FAR | Batch-level detection | Batch-level FAR |
|---|---:|---:|---:|---:|---:|
| rule | 98.8% | 90.3% | 0.0% | 100.0% | 0.0% |
| statistical | 98.2% | 98.0% | 0.0% | 100.0% | 0.0% |
| llm only | 79.0% | 18.7% | 2.5% | 100.0% | 25.0% |
| rules plus stats | 98.2% | 99.9% | 0.0% | 100.0% | 0.0% |
| hybrid | 94.6% | 99.9% | 0.0% | 100.0% | 0.0% |

## Notes

- LLM-only is evaluated on stratified panels for row-level problems (all injected rows in each batch + deterministic clean control rows) and on every batch summary for batch-level problems; sample sizes are reported in `comparison_metrics.json` (no extrapolation hidden).
- Hybrid: rules + statistics run on every batch; row-level LLM reviews only rule/statistical disagreement rows plus a deterministic random audit sample (20 rows/batch); batch-level LLM is called only when rule and statistical batch verdicts disagree.
- Rule/statistical/rules+stats/hybrid metrics are on the full 10 injected + 10 clean control batches per problem.
- Cost is list-price at the pricing table in `common/pricing.py`; actual free-token eligibility depends on the OpenAI shared-traffic program.
