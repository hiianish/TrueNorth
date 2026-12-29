# Project B — rules vs statistical/ML detectors

- Generated: 2026-12-29T03:37:50+00:00
- Dataset source: `D:\TrueNorth\project_b\data\cache\nyc311_2023.parquet`
- Evaluation: **10 injected batches × 5,000 rows** per problem type, primary injection rate **1.0%** for row-level problems; **10 clean control batches**.
- Clean eval pool: 217,532 rows (held-out hash split); clean train sample: 72,495 rows.
- Costs: API cost is $0 for both families; compute cost is estimated at $0.04/vCPU-hour from measured laptop throughput.

| Problem | Level | Rule detect | Rule FAR | Rule clarity | Rule thr (rows/s) | Rule cost/1M | Stat detect | Stat FAR | Stat clarity | Stat thr (rows/s) | Stat cost/1M |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| renamed or dropped column | batch | 100.0% | 0.00% | 2.00 | 19,388,113 | $0.0000 | 100.0% | 0.00% | 2.00 | 481,755 | $0.0000 |
| column type change | batch | 100.0% | 0.00% | 2.00 | 6,760,731 | $0.0000 | 100.0% | 0.00% | 2.00 | 1,464,367 | $0.0000 |
| date format switch | batch | 100.0% | 0.00% | 2.00 | 1,131,634 | $0.0000 | 100.0% | 0.00% | 2.00 | 591,638 | $0.0000 |
| lat lon swapped | row | 100.0% | 0.00% | 3.00 | 2,295,494 | $0.0000 | 100.0% | 0.00% | 3.00 | 1,847,394 | $0.0000 |
| exact duplicates | row | 100.0% | 0.00% | 2.00 | 5,796 | $0.0019 | 100.0% | 0.00% | 3.00 | 4,297 | $0.0026 |
| near duplicates | row | 50.0% | 0.04% | 2.00 | 3,100 | $0.0036 | 98.6% | 0.04% | 3.00 | 3,857 | $0.0029 |
| null spike agency | batch | 100.0% | 0.00% | 2.00 | 31,035 | $0.0004 | 100.0% | 0.00% | 2.00 | 26,281 | $0.0004 |
| closed before created | row | 100.0% | 0.00% | 3.00 | 236,079 | $0.0000 | 100.0% | 0.00% | 3.00 | 238,165 | $0.0000 |
| zip borough mismatch | row | 100.0% | 0.00% | 3.00 | 10,202 | $0.0011 | 100.0% | 0.00% | 3.00 | 9,412 | $0.0012 |
| complaint descriptor mismatch | row | 100.0% | 0.00% | 3.00 | 10,256 | $0.0011 | 85.0% | 0.00% | 3.00 | 9,433 | $0.0012 |
| resolution status contradiction | row | 100.0% | 0.00% | 3.00 | 9,223 | $0.0012 | 100.0% | 0.00% | 3.00 | 13,541 | $0.0008 |
| pii in free text | row | 72.4% | 0.00% | 3.00 | 6,283 | $0.0018 | 100.0% | 0.03% | 3.00 | 11,555 | $0.0010 |

## Notes

- Row-level metrics: detection = injected rows flagged / injected rows; FAR = clean rows flagged / clean rows (clean rows include non-injected rows inside injected batches plus all clean control batch rows).
- Batch-level metrics (renamed/dropped column, column type change, date-format switch, null spike): detection = injected batches flagged / injected batches; FAR = clean control batches flagged / clean control batches.
- Explanation clarity rubric (0–3): 3 = row/column + field + specific reason + expected value; 2 = precise location + reason; 1 = vague; 0 = unexplained. Values are averages over emitted alerts.
- Statistical/ML models are trained only on the train split; the evaluator never fits on held-out evaluation batches.
