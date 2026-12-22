# Deterministic acceptance tests

Exact tri-state agreement on serialized file and checker pairs, including deliberately faulty validation scripts. No model calls.

Missing measurements appear as —. Intervals are descriptive.

| Measure | original | proposed | no_mutation |
| --- | ---: | ---: | ---: |
| n | 25 | 25 | 25 |
| passed | 16 | 25 | 22 |
| success_rate | 0.64 | 1 | 0.88 |
| wilson95 | 0.445–0.798 | 0.867–1.000 | 0.700–0.958 |
| false_acceptance | 0.46667 | 0 | 0.13333 |
| false_rejection | 0 | 0 | 0 |
| avg_model_calls | 0 | 0 | 0 |
| avg_tool_calls | 0 | 0 | 0 |
| median_ms | 977.93 | 0.9245 | 0.3041 |
| p95_ms | 1828.2 | 1825.9 | 544.93 |
