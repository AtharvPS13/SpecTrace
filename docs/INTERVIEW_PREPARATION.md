# Interview preparation

Use these as speaking notes after reproducing the measurements. Describe which decisions you made yourself and which changes you reviewed with Codex. Never call a scripted turn a Gemini result.

## Thirty seconds

An engineering agent can reduce a schedule's apparent cost by deleting a required component. This project gives the agent a way to detect that mistake. It reopens the exported files, compares them with source-linked constraints, tests the checker on damaged copies and keeps a verified checkpoint. In five scripted end-to-end scenarios the revised controller left five correct schedules. The original left three. I would show the missing valve example first, then explain why real model performance needs a separate test.

## Two minutes

Physical-Engineering's Last Exam asks an agent to work across documents and applications and deliver files. A single fluent response gives little assurance that those files meet every constraint. The harness connects a streaming chat model to a Python controller over a set of 13 functions. Google's bridge carries file operations, commands and local app requests through the evaluator. It also handles cancellation.

The controller starts by indexing source evidence. SQLite handles lexical queries. The model can record revision and dependency edges, so a register hit can lead to an annex with no matching equipment tag. On 40 synthetic questions, recall at three rose from about 68% to 100% with supplied links. Removing those links erased that gain. That is a result about traversal under known metadata. Extracting links from real drawings is a separate problem.

For a schedule, the controller tracks the required tags, units and numeric bounds. It checks serialized data independently of a generated Python checker. Then it makes an intact copy and deliberately removes a row or corrupts a quantity. If the checker still approves the file, it cannot certify the candidate. A fresh context of the same model reviews source and output excerpts. An optimization has to preserve the constraints and improve a comparable objective. A rejected proposal leaves an earlier verified version available.

I would demonstrate those mechanisms with the offline replay and show the trial-level evidence. The local Qwen runs measure answer generation on a small synthetic sample. The scripted workflow measures recovery under known faults. Neither supplies an official competition score, and a deployment would require much broader validation and human engineering oversight.

## Walk the code in execution order

Start at `serve.solve`, then follow `Controller.execute` and `worker`. Read one recorded schedule from `evaluation/results/workflow/trials.jsonl` alongside `evaluation/experiments/peer.py`. The script predetermines proposed outputs. The verifier decides whether to accept each one. The final grader independently parses the CSV. Compare the final bytes with the file captured before optimization.

* **Transport.** Google owns the upstream taskbridge.py implementation. Session matches result IDs to pending futures and accepts cancel. Remote bounds six concurrent wire requests. A command, read, write or local MCP HTTP request executes through the evaluator.
* **Planning and observation.** Extraction establishes source authority, outputs and testable requirements. Search returns pointers into the project. Each worker exchange appends a complete assistant tool request and its matching results. Compaction reseeds state and at most two exchanges. The model may forget omitted information.
* **Review and optimization.** The separate reviewer sees the original instruction and selected evidence. It can dispute the worker, even after a local pass. A sourced resolution must add review-N checks. The staged proposal must pass with the accepted verifier and improve the same objective. The final summary discloses unresolved checks.
* **Measurement.** `evaluation/metrics.py` scores typed answers and set equality. `evaluation/compare.py` joins paired task IDs in SQLite. `harness/telemetry.py` emits small structured events. Inspect model, tool, promotion and rollback events in order. Do not use the raw conversation to reconstruct private reasoning.

## Explain all 13 functions

All declarations and top-level JSON Schemas live in `harness/tools.py`. Follow the implementation switch in `harness/controller.py::dispatch`. The names below are the public model interface.

| Function | What happens after schema validation |
|---|---|
| exec_cmd | Remote starts a shell in scratch/work, applies the optional write policy, redirects combined output to a log and returns a preview, exit code and timeout flag. |
| read_file_range | Maps the active candidate path, reads bounded bytes or finds a literal hit. A continuation offset avoids reading the entire file into context. |
| write_file | Requires exactly one of text or copy_from. Text goes through the bridge. A binary source must be a regular file under scratch/work. |
| edit_file | task_runtime.replace checks exactly one occurrence before substituting the text. Ambiguity is a failure. |
| evidence_search | Evidence selects lexical, status-filtered or scoped expansion results. Blank queries browse the chunk table. |
| evidence_read | An integer addresses a SQLite chunk. A string is validated as an MCP result handle. Both support bounded extraction. |
| drawing_view | Evidence.tile renders a page or crop, limits pixels and reuses a content-based cache. Only one copy of an image enters the current epoch. |
| ledger_update | Validates kind, source references, path or severity, appends a JSONL record and updates the current map. Optimization freezes structural changes. |
| run_audit | Acceptance runs a check on active files. A model-triggered check does not itself promote the result. |
| mcp_search | Gateway ranks the locally discovered tool catalog using BM25. A page has at most ten hits. |
| mcp_schema | Returns the exact server-specific inputSchema so the model can conform without carrying the whole catalog. |
| mcp_call | Gateway runs a second, tool-specific JSON Schema validation using an offline registry. It stores the response under a UUID and returns a preview and handle. |
| declare_phase_complete | Records a summary and ends the worker loop. Verification and finalization remain under controller control. |

## Practice questions

### Architecture and protocols

1. **Why use an agent here?** A deliverable depends on intermediate observations such as drawing notes, computed quantities and failed checks. `Controller.worker` lets these change the next operation.
2. **What did Google provide?** The WebSocket bridge, MCP client, sample submissions, kit, public evaluation method and much of the stream assembly logic. The original project added its own policy, evidence, tool and verification layers. See [provenance](INITIAL_AUDIT.md).
3. **What was added with Codex?** Versioned synthetic data, scorers, runners, graph traversal, table contracts, additional mutation checks, staged publication safeguards, traces, comparison scripts, tests, CI, replay and documentation. Review the feature-branch diff before describing contributions.
4. **What is MCP?** A protocol for applications to expose resources and typed operations. Here JSON-RPC runs over evaluator-mediated HTTP. The client initializes, sends an initialized notification, pages through tools/list and issues tools/call.
5. **Why have both function calling and MCP?** The model sees a small stable function surface. The gateway discovers changing application-specific schemas behind three functions. This keeps large catalogs out of every prompt.
6. **What happens if a tool call times out after a write?** Outcome may be unknown. Do not replay blindly. Inspect the file or app state before retrying. The gateway has no automatic write replay and the loop guard catches consecutive duplicates.
7. **How does streaming work?** The adapter accumulates deltas and groups tool arguments by index or ID, retaining provider-specific fields. Missing finish signals and truncated tool calls can trigger a bounded retry. Incomplete actions are never dispatched.
8. **Why one model in two contexts?** The reviewer can examine evidence without inheriting the worker's self-assessment. Shared model biases and shared source omissions remain. A second provider would violate this entry's single-model design.
9. **How does cancellation work?** The bridge marks the session cancelled and releases pending calls. serve.py races worker and cancellation. It returns the current checkpoint summary when available. The cancellation tests include a pending model stream.
10. **What limits runaway execution?** A deadline reserve based on observed p95, per-phase turn allowances, command timeouts, bounded model retries, duplicate action checks, repeated failure signatures and spend admission. An alternating action loop can still run to a phase limit.

### Retrieval and SQL

11. **Why FTS5?** The task corpus is local and often contains exact tags, part identifiers and clauses. SQLite permits indexed retrieval with a separate row table and no service dependency.
12. **How is BM25 different from term count?** It discounts frequent terms, saturates repeated matches and normalizes by document length. In `search.py`, k1 is 1.2 and b is 0.75. FTS5 and the fallback tokenize differently.
13. **How do you avoid SQL injection in search?** Bind the MATCH expression and offsets as parameters. Format an OR expression from quoted terms. SQL parameterization and FTS query syntax are separate concerns.
14. **Where does graph traversal change the answer context?** A query can hit CH-04 in D0001. A requires edge leads to D0002, whose own body has no CH-04. The second snippet and the via path are returned in the tool result.
15. **How do you avoid cycles?** `EvidenceGraph.expand` uses a queue, a visited set, a two-hop cap and a result limit. Time grows with visited nodes and examined edges after constructing the ledger graph.
16. **What happens when revisions conflict?** A scoped amendment preserves unrelated older content. Explicit equalities with different values on matching component, property, scope and unit block acceptance until resolved. Other ambiguities require review.
17. **Why did MRR improve without recall improving?** Removing superseded results moves the register to first place. It still cannot retrieve an unmentioned annex without a link.
18. **Why avoid embeddings for now?** The known failure involves linked identifiers, and the runtime has constrained memory and egress. Compare a compact encoder on paraphrases, alongside latency and memory, before adding its dependency.
19. **Does high retrieval recall imply a correct answer?** No. A model can ignore a source, make a unit error or emit malformed JSON. Compare component, local-model and workflow reports independently.
20. **What makes the graph result optimistic?** The corpus supplies correct edges and statuses, and the queries are engineered to need those edges. The drop-link ablation estimates dependence on that metadata.

### Verification and safety

21. **What is the difference between FAIL and UNKNOWN?** FAIL records a demonstrated violation. UNKNOWN indicates insufficient evidence, missing capability or an inconclusive test. Both block promotion.
22. **How could a false acceptance happen?** An original checker can test positive quantities while overlooking a unit mismatch. A structurally correct row with kg in an ea schedule passes that predicate. The field contract independently checks the stored string.
23. **Why test an intact copy first?** A script using a hard-coded file path or relying on the original directory can fail on every copied input. A failing intact control invalidates the mutation evidence.
24. **What does mutation survival mean?** The checker accepted a known defect. In the weak-checker scenario, a row-only test misses a negative count. A crash is also insufficient evidence under the revised policy.
25. **Is the checker an independent oracle?** Its authorship and assumptions come from the worker. Opening a file proves only access. Machine-enforced table constraints and separately labeled evaluation cases provide additional checks.
26. **How do you detect stale Excel values?** Read formula and cached-value views, require recomputation at each declared formula coordinate, then compare by type and tolerance. The original integration test uses a saved 40 where twice 2 equals 4.
27. **How is a lower objective rejected?** The candidate must preserve scope, pass all checks, use the same verifier and provide a comparable improved objective. The four-pump proposal lacks two valves, so it fails before total comparison.
28. **What if restoration itself fails?** Snapshot digests are checked before writing. Each replacement uses a checked same-directory file. Corruption raises an error. A forced stop during multi-file publication remains a risk.
29. **What does the guard protect against?** Repeating the immediately preceding side effect and repeating identical function batches. It cannot recognize semantically equivalent commands or guarantee idempotency across process restarts.
30. **Can you execute arbitrary model code in the offline test peer?** Do not do that. The peer runs trusted fixed fixtures on the host. Use the evaluator's isolated environment for a real full agent. Local Qwen emits answer text only.

### Experiments and communication

31. **How is task success scored?** The answer benchmark requires correct value, unit and complete supporting ID set. Workflow success requires all five file constraints. The official benchmark has different normalized scoring.
32. **How do you compute false acceptance?** Divide invalid pairs receiving PASS by all labeled FAIL pairs. The historical verifier accepted seven of fifteen. Four inconclusive ground truths are outside this denominator.
33. **What does 5/5 tell you?** The controller handled five deliberately designed trajectories. The descriptive 95% Wilson interval spans about 57–100%. The scenarios are correlated and hand-selected, so this is weak evidence about future tasks.
34. **How do you compare variants fairly?** Match task IDs and prompt policy, isolate processes for historical code, fix generation settings and record failures. Use a paired difference. Timing is sensitive to scheduling, cache state and host contention.
35. **How do you estimate model cost?** Multiply uncached input, cache reads, cache writes and output tokens by their respective rates per million. Sum by phase. Include failed attempts in cost per success. Unknown usage can reserve an upper estimate.
36. **What is a concrete token example?** With 128 input, 32 cached and 25 output tokens at planning rates 3, 0.15 and 15 per million, the fixture computes (96×3 + 32×0.15 + 25×15)/10⁶ = 0.0006678 USD per turn. It is an arithmetic example, never an invoice.
37. **What if constrained decoding helps?** It can make output parseable while leaving arithmetic and citation errors intact. Report both parse rate and end-to-end success. Compare only within the matched development arms.
38. **What negative result should you discuss?** A fixed script already knows the schedule, so removing search need not reduce its final quality. Use the separate observation-dependent component experiment to test retrieval. The adaptive effort settings also coincide for these high-effort turns.
39. **How would this transfer to payments?** As an analogy, a proposed adjustment should preserve authorizations, currency and reconciliation constraints before a side effect. This project has no payments data, production traffic, or evidence of fraud model performance.
40. **What should you do next personally?** Design a new case before seeing outputs, review the implementation for silent failure, reproduce both successes and failures, and propose a falsifiable change. Obtain approval and legitimate access before any billable or gated evaluation.

## Before the interview

Trace a row from issue C through the ledger, the staged mapping and the final digest. Recalculate one metric directly from trials.jsonl. Change a bound on a private scratch branch and write the failing regression test first. Explain how a correct checkpoint can be restored yet still miss an unmodeled requirement. Be precise about what you personally ran, corrected and learned.
