# Retrieval only

Success requires all sources at 3. Warm query mean over 25 calls per task, excluding indexing. Peak is traced Python allocation during a separate query.

Missing measurements appear as —. Intervals are descriptive.

| Measure | lexical | bm25 | current | graph | drop_link |
| --- | ---: | ---: | ---: | ---: | ---: |
| n | 40 | 40 | 40 | 40 | 40 |
| passed | 16 | 16 | 16 | 40 | 16 |
| success_rate | 0.4 | 0.4 | 0.4 | 1 | 0.4 |
| wilson95 | 0.263–0.554 | 0.263–0.554 | 0.263–0.554 | 0.912–1.000 | 0.263–0.554 |
| precision_at_3 | 0.33333 | 0.33333 | 0.33333 | 0.56667 | 0.33333 |
| recall_at_3 | 0.68333 | 0.68333 | 0.68333 | 1 | 0.68333 |
| mrr | 0.4375 | 0.4375 | 1 | 1 | 1 |
| median_ms | 0.037366 | 0.01838 | 0.039223 | 0.08076 | 0.056101 |
| p95_ms | 0.078735 | 0.024319 | 0.08559 | 0.23517 | 0.11653 |
| avg_peak_python_bytes | 1710.7 | 1651.7 | 2358.7 | 5446.6 | 4510.5 |
