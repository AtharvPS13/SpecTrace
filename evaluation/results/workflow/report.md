# Scripted end-to-end workflow

Loopback protocol and real temporary CSV files. Identical scripted policy. Token counts and price arithmetic are fixture data only.

Missing measurements appear as —. Intervals are descriptive.

| Measure | original | tools | proposed | no_review | no_mutation | no_repair | no_rollback | no_adaptive | no_search |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| n | 5 | 5 | 5 | 5 | 5 | 5 | 5 | 5 | 5 |
| passed | 3 | 1 | 5 | 4 | 5 | 1 | 0 | 5 | 5 |
| success_rate | 0.6 | 0.2 | 1 | 0.8 | 1 | 0.2 | 0 | 1 | 1 |
| wilson95 | 0.231–0.882 | 0.036–0.624 | 0.566–1.000 | 0.376–0.964 | 0.566–1.000 | 0.036–0.624 | 0.000–0.434 | 0.566–1.000 | 0.566–1.000 |
| constraint_rate | 0.88 | 0.76 | 1 | 0.96 | 1 | 0.76 | 0.6 | 1 | 1 |
| argument_validity | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 1 |
| execution_success | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 1 |
| repair_rate | 1 | — | 1 | 1 | 1 | — | 1 | 1 | 1 |
| rollback_rate | 1 | — | 1 | 1 | 1 | — | 0 | 1 | 1 |
| avg_model_calls | 4.4 | 2 | 5 | 3.8 | 4.8 | 2.2 | 5 | 5 | 5 |
| avg_tool_calls | 14.4 | 11 | 16.2 | 15.4 | 15.6 | 11 | 16.2 | 16.2 | 15.2 |
| median_ms | 3892.8 | 1129.8 | 4125.8 | 3805.4 | 2989.8 | 1659.1 | 2736.9 | 2009.6 | 2037.2 |
| p95_ms | 5090.6 | 1488.1 | 5822.2 | 5962.4 | 3625.9 | 5584.7 | 3531.9 | 2399.6 | 2384.6 |
