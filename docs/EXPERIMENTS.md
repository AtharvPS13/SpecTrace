# What changed and what failed

All measurements below used synthetic projects on Linux. The [run contract](EVALUATION.md) defines the metrics, seeds, splits and commands. The seven experiments contain 598 trial records across all variants. The JSONL, flat CSV row counts, summary metrics and paired comparisons were reconciled offline. Each linked results folder contains configuration, JSONL observations, flat CSVs, a report and paired comparisons. The historical reference is this project's `dce1dec`. Google's bare starter is a different system.

**The strongest result concerns file acceptance.** The original verifier accepted a wrong unit and a positive but inadequate count. Reopening the CSV against supplied field constraints blocked both. A correct final file can still have a weak checker. The experiments separate those outcomes.

## 1. Can the verifier be trusted?

| Challenge and decision | Original | Revised | Revised without mutation |
|---|---:|---:|---:|
| [File/checker pairs](../evaluation/results/verification/) with correct PASS, FAIL or UNKNOWN | 16/25 | 25/25 | 22/25 |
| False acceptance among labeled FAIL | 7/15 | 0/15 | 2/15 |
| False rejection among labeled PASS | 0/6 | 0/6 | 0/6 |
| [Held-out schedule variants](../evaluation/results/schedules/) with correct verdict | 20/36 | 36/36 | 36/36 |
| False acceptance among invalid schedules | 16/28 | 0/28 | 0/28 |
| False rejection among valid schedules | 0/8 | 0/8 | 0/8 |

The first set is a development regression suite. A fractional count led to the integer rule. Its 15 FAIL cases include 13 bad files and two valid files paired with deficient checkers. Four inconclusive labels are scored separately from the acceptance and rejection denominators. The original also accepted a duplicate-check-ID case labeled UNKNOWN and returned UNKNOWN for an empty quantity labeled FAIL. These account for the two additional disagreements beyond seven false accepts.

The second set crosses four held-out projects with nine corruptions or controls each. The evaluator uses separate keys to write CSVs. The controller receives an accurate contract derived from the visible register and annex. The row constraints caught every bad file even without mutations. In the first set, disabling mutations let both a row-only checker and a constant checker pass. This is evidence for testing the checker as well as the file.

Timing is strongly bimodal. A malformed file often exits before launching a checker process. On the 36 variants, the revised median was 0.25 ms but p95 was 1,363 ms, against 646 and 1,174 ms originally. The extra controls can cost more on accepted candidates. No production throughput claim follows.

## 2. Can the controller recover?

The [workflow experiment](../evaluation/results/workflow/) drives real HTTP streaming, WebSocket exchanges, tools, temporary files, generated-checker fixtures and an independent CSV grader. The language model and reviewer are **scripted**. Each variant sees the same five scenarios once. They exercise an omission, a wrong unit, a short count, the wrong location and an insufficient checker. The script has predetermined proposals. It cannot establish that a model would discover a missing rule or choose the correct repair.

| Controller | Correct | Constraints | Mean model / tool calls | Median / p95 s |
|---|---:|---:|---:|---:|
| Tools only | 1/5 | 76% | 2.0 / 11.0 | 1.13 / 1.49 |
| Original | 3/5 | 88% | 4.4 / 14.4 | 3.89 / 5.09 |
| Revised | 5/5 | 100% | 5.0 / 16.2 | 4.13 / 5.82 |
| No fresh review | 4/5 | 96% | 3.8 / 15.4 | 3.81 / 5.96 |
| No mutations | 5/5 | 100% | 4.8 / 15.6 | 2.99 / 3.63 |
| No repair | 1/5 | 76% | 2.2 / 11.0 | 1.66 / 5.58 |
| No staging or rollback | 0/5 | 60% | 5.0 / 16.2 | 2.74 / 3.53 |
| Fixed effort | 5/5 | 100% | 5.0 / 16.2 | 2.01 / 2.40 |
| No worker search | 5/5 | 100% | 5.0 / 15.2 | 2.04 / 2.38 |

The original repaired two trials and restored the bytes it had before optimization in all five. The unit and count errors were already in that earlier version. The revised controller repaired five trials and preserved five correct schedules. Byte equality alone would miss this difference. Only the fresh review caught the wrong zone. With mutations disabled, the weak checker accepted an already correct file, so final quality alone also hides that failure.

The tools-only arm stops after extraction and generation. The no-repair arm simulates exhaustion at the repair turn. The no-rollback negative control disables both the staged path and the restore operation in the isolated peer. Every destructive optimization then reaches the final file. These controls are absent from the competition server. The no-search variant skips the worker's explicit search call. Review evidence remains, and the script knows the proposals. No benefit from that search is measurable here. With high effort as the primary setting on these engineering turns, adaptive and fixed effort made equivalent requests.

The revised workflow averaged 640 input and 125 output **fixture tokens**, compared with 563.2 and 110 originally. At the fixed illustrative rates this amounts to $0.003339 per proposed trial and $0.00293832 per original trial. Dividing all fixture spend by successes gives $0.003339 and $0.0048972 respectively. Each scripted call returns the same usage regardless of prompt length. The numbers test the accounting formula only. The cost fields for actual model use remain unavailable.

## 3. What reaches the model?

[Search measurements](../evaluation/results/retrieval/) use 40 held-out single-tag queries. Each case has its own index. The last column measures Python allocations during one query and excludes native memory. Timings exclude index creation.

| Variant | Precision@3 | Recall@3 | MRR | Complete at 3 | Median / p95 ms | Mean peak bytes |
|---|---:|---:|---:|---:|---:|---:|
| FTS5 | .333 | .683 | .438 | 16/40 | .037 / .079 | 1,711 |
| Python BM25 | .333 | .683 | .438 | 16/40 | .018 / .024 | 1,652 |
| Current sources | .333 | .683 | 1 | 16/40 | .039 / .086 | 2,359 |
| Scoped traversal | .567 | 1 | 1 | 40/40 | .081 / .235 | 5,447 |
| Remove register links | .333 | .683 | 1 | 16/40 | .056 / .117 | 4,511 |

Filtering archived material fixes first-hit rank. Following supplied links fixes missing attachments at extra allocation and time cost. Precision penalizes empty slots where a project has fewer than three relevant documents. Removing the links loses all 24 additional complete retrievals. This test deliberately isolates traversal with clean metadata. The experiment does not measure extraction from unknown prose.

A separate [rule-based solver](../evaluation/results/offline/) consumed only the first three returned document IDs and their observable fields. It met all three answer requirements on 16/40 FTS5, 16/40 current-only and 40/40 graph tasks. The script knows the family and formulas. In each condition, four schema violations and four wrong-tool reads were injected. Selection and argument validity were both 44/48 for different reasons. Execution succeeded on 40/44 schema-valid attempts. All produced citations were relevant even when necessary citations were missing. This is why the success criterion requires the full set. No LLM was involved.

## 4. Did better context solve the problem for a real model?

[Held-out inference](../evaluation/results/live/) used Qwen2.5-0.5B-Instruct Q4_K_M through llama-cpp-python 0.3.16. The three arms share ENG-021 through ENG-030, one task per family. The direct baseline sees all documents. The two retrieval arms receive up to three. The model must give a JSON object containing the right typed value, unit and exact set of supporting document IDs. One greedy completion per arm, rotating order, no retries. No local model commands, hosted provider or external judge were used.

| Condition | Parsed | Right value | Strict success | Mean tokens in / out | Median / p95 s |
|---|---:|---:|---:|---:|---:|
| Direct, all documents | 1/10 | 1/10 | 0/10 | 339.5 / 42.5 | 23.6 / 79.1 |
| FTS5 | 1/10 | 1/10 | 0/10 | 256.4 / 41.2 | 25.4 / 41.8 |
| Graph | 1/10 | 1/10 | 0/10 | 209.5 / 49.7 | 25.3 / 63.5 |

Most responses failed the bare-object parser. None supplied a usable citation set. Graph context reduced mean input length by 130 tokens relative to direct prompting, yet output length increased. No strict quality improvement or reliable speedup was observed. The raw records retain scoring counts and parse status, excluding unrestricted model text.

After observing formatting failures, a separate [development experiment](../evaluation/results/structured/) paired the same graph prompt with and without [grammar constraints](../evaluation/answer.gbnf) on ENG-001 through ENG-010. Both used one CPU thread. The grammar increased parseable completions from 1/10 to 10/10. Correct values changed from 1/10 to 2/10. Only 2 of 5 cited IDs in the constrained arm were relevant. Strict success stayed at **0/10**. Its median / p95 was 19.1 / 31.4 seconds against 28.5 / 46.0 seconds unconstrained. The constrained arm averaged 24.8 output tokens against 47.2, at 208 input tokens in both. The grammar encodes permitted field shapes and order. It cannot enforce arithmetic or evidential support.

These are **50 completed local generations on 20 distinct problems**. An earlier longer-prompt development pilot was stopped before completion and is excluded. Local and scripted trials must not be compared as if they used one model. The full agent has yet to run against an authorized model inside a real task container.

## 5. Statistical interpretation

| Paired binary outcome | Wins / losses / ties | Mean difference | Descriptive paired bootstrap 95% |
|---|---:|---:|---:|
| Correct verdict, development | 9 / 0 / 16 | +.360 | [.160, .560] |
| Correct verdict, schedule variants | 16 / 0 / 20 | +.444 | [.278, .611] |
| Complete retrieval, graph vs FTS5 | 24 / 0 / 16 | +.600 | [.450, .750] |
| Final file, revised vs original | 2 / 0 / 3 | +.400 | [.000, .800] |
| Strict local answer, graph vs direct | 0 / 0 / 10 | .000 | [.000, .000] |

The all-ties bootstrap is degenerate. Each 0/10 condition has a Wilson interval of roughly 0–28%. The 5/5 file result spans 57–100%. Neither interval accounts for intentionally chosen faults, correlated projects or shared templates. Timing came from a shared CPU host with concurrent work. No inference on statistical superiority, pricing or domain generalization is warranted.

For a paired rerun use `python -m evaluation.compare evaluation/results/workflow original proposed`. See [known failure modes](LIMITATIONS.md) and the [official evaluation boundary](KAGGLE_SUBMISSION.md).
