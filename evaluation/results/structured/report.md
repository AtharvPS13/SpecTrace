# Live local inference

Real Qwen ChatML completions with graph context. The constrained arm also uses a syntax grammar with no task-specific facts. No provider or PLE data.

Missing measurements appear as —. Intervals are descriptive.

| Measure | graph | constrained |
| --- | ---: | ---: |
| n | 10 | 10 |
| passed | 0 | 0 |
| success_rate | 0 | 0 |
| wilson95 | 0.000–0.278 | 0.000–0.278 |
| answer_rate | 0.1 | 0.2 |
| parsed_rate | 0.1 | 1 |
| constraint_rate | 0.033333 | 0.3 |
| citation_correctness | — | 0.4 |
| unsupported_claim_rate | 1 | 1 |
| precision_at_3 | 0.56667 | 0.56667 |
| recall_at_3 | 1 | 1 |
| mrr | 1 | 1 |
| avg_input | 208 | 208 |
| avg_output | 47.2 | 24.8 |
| avg_model_calls | 1 | 1 |
| avg_tool_calls | 0 | 0 |
| median_ms | 28468 | 19099 |
| p95_ms | 45993 | 31424 |
