# Live local inference

Qwen ChatML, one real greedy completion per condition. Direct receives all documents. Retrieval supplies up to three. No controller, provider billing, or official PLE data.

Missing measurements appear as —. Intervals are descriptive.

| Measure | direct | lexical | graph |
| --- | ---: | ---: | ---: |
| n | 10 | 10 | 10 |
| passed | 0 | 0 | 0 |
| success_rate | 0 | 0 | 0 |
| wilson95 | 0.000–0.278 | 0.000–0.278 | 0.000–0.278 |
| answer_rate | 0.1 | 0.1 | 0.1 |
| parsed_rate | 0.1 | 0.1 | 0.1 |
| constraint_rate | 0.033333 | 0.033333 | 0.033333 |
| unsupported_claim_rate | 1 | 1 | 1 |
| precision_at_3 | — | 0.33333 | 0.56667 |
| recall_at_3 | — | 0.68333 | 1 |
| mrr | — | 0.45 | 1 |
| avg_input | 339.5 | 256.4 | 209.5 |
| avg_output | 42.5 | 41.2 | 49.7 |
| avg_model_calls | 1 | 1 | 1 |
| avg_tool_calls | 0 | 0 | 0 |
| median_ms | 23644 | 25419 | 25265 |
| p95_ms | 79081 | 41828 | 63533 |
