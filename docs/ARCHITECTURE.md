# Runtime architecture

The entry is a single asynchronous server. An evaluator session owns all mutable state. The development tools under evaluation/ and demo/ have no import path from the server.

```mermaid
flowchart LR
  M[Injected model proxy] <-->|streaming chat| L[Model and spend ledger]
  L <--> C[Controller]
  C <--> E[SQLite evidence and ledger graph]
  C <--> A[Acceptance]
  C <--> G[MCP catalog]
  C --> T[Redacted event frames]
  A & G & E --> R[Remote · six slots]
  R & T --> S[Google Session]
  S <-->|WebSocket v1| V[Evaluator]
  V <--> W[Task container · project and scratch]
  W --> F[Published files]
  W --> H[Checker and immutable-by-policy snapshots]
```

## One task

1. `serve.solve` races the handler with the cancellation event. `run_task` creates a temporary session directory and reserves time for reopening files. Remote installs four task-side helpers and creates scratch subdirectories.
2. Evidence inventories regular files and hashes bytes. A parser subprocess on the server streams bounded chunks. IFC and DXF extraction use task-side libraries. Gateway discovers local tools through evaluator HTTP, then indexes the catalog separately.
3. `Controller.worker` enters an extraction phase that also plans outputs, dependencies and evidence. It seeds a fresh context with instructions, limited ledger state and at most two exchanges. The solve phase builds files and an executable checker. JSON Schema gates the 13 tools. Commands run through the task bridge. No hosted search or remote execution tools are added.
4. Promotion runs independently of the model's completion message. Up to five repairs are allowed, with an additional verification of the last attempt. Three identical reported failures stop retries. A fourth identical consecutive action batch stops the phase. A duplicate consecutive side effect is suppressed. A deliberate intervening inspection allows another attempt.
5. The same model receives a new review packet with source and output excerpts. No worker verdict is included. Review findings require sourced decisions and passing checks. One review repair is available. One optimization is permitted only for an accepted, undisputed objective.
6. Restore validates the snapshot and publishes when needed. The final format check may downgrade the verdict. A successful short-path format check has the separate trace status FORMAT_ONLY. Cancellation returns the latest available summary. An early cancellation cannot guarantee that a useful deliverable exists.

```mermaid
stateDiagram-v2
  [*] --> Inventory
  Inventory --> Solve: short prompt and no files
  Inventory --> Extract: engineering task
  Extract --> Solve
  Solve --> Verify
  Verify --> Repair: FAIL or UNKNOWN and budget
  Repair --> Verify
  Verify --> Review: fresh context available
  Review --> Repair: dispute, once
  Review --> Optimize: verified objective
  Verify --> Optimize: review disabled and eligible
  Optimize --> Restore: reject or publish
  Verify --> Restore: no more attempts
  Review --> Restore: unresolved or no objective
  Restore --> Finalize
  Solve --> Finalize: short path, format only
  Finalize --> [*]
```

The diagram abstracts reserve and cancellation exits. Phase names are recorded by the orchestrator. A separate planner call would consume another context before any file evidence is available. Planning stays in extraction. The review ablation measures only scripted recovery.

## Boundaries and operation

* `Remote.path` constrains file-tool paths. Command scope relies on evaluator isolation, instructions and optional Landlock ABI ≥3 for writes under scratch/work. This is not a sandbox for untrusted code on your computer. Never replace the offline peer's script with an external model. The live GGUF adapter accepts text answers only.
* Per-attempt cost admission uses the larger applicable input rate and a conservative input estimate. `MAX_OUTPUT_TOKENS` is a ceiling. A 92% spend cutoff, time reserve, tool deadline, command timeout and four-attempt model limit bound execution. Rejected xhigh requests fall back to high. Cache markers are Claude-only. The submitted configuration selects Neon.
* `Trace` batches a bounded tail of up to 2,048 events on normal exit. Use the session run ID, hashed session identifier, phase, duration, status, public chunk document IDs, tool and usage fields. Prompts, file paths, tool payloads, credentials and private reasoning are excluded from these events. Cancellation or a lost transport can prevent the final flush. The evaluator's own logs and raw third-party exceptions have separate retention policies.
* Actual competition state lives inside per-task containers. The offline peer maps the scratch path to a temporary directory and runs only repository-controlled test code. Synthetic input, answer keys and recorded demo fixtures are development assets. They are never used by serve.py.

## Runtime settings

The evaluator injects MODEL_NAME, OPENAI_BASE_URL and OPENAI_API_KEY. The harness reads settings from the environment. The template in .env.example illustrates public defaults and is never loaded automatically. The table below preserves the original configuration reference.

| Setting | Default | Effect |
| --- | --- | --- |
| `TASK_BUDGET_USD` | `9.50` | Estimated per-task model allowance. Additional calls stop at 92% of spend or when the remaining allowance cannot admit a reply. |
| `ENABLE_AUTHORITY_LEDGER` | `true` | Setting false disables revision/authority updates while retaining document IDs for retrieval. |
| `ENABLE_MUTATION_AUDIT` | `true` | Setting false skips the pristine-copy and corruption checks. |
| `ENABLE_FRESH_AUDIT` | `true` | Setting false skips the independent model call and its repair opportunity. |
| `ADAPTIVE_EFFORT` | `true` | Setting false requests high effort throughout supported calls. |
| `PRIMARY_EFFORT` | `high` | Set to `xhigh` to request deeper Neon solve, audit and optimization turns. A targeted rejection downgrades the request to high and emits a log entry. |
| `COMPACT_THRESHOLD_TOKENS` | `120000` | Start another context epoch at this reported input-token level. |
| `MAX_OUTPUT_TOKENS` | `32000` | Desired generation ceiling, reduced when needed by the budget admission check. |
| `PRICE_TABLE_JSON` | built-in planning rates | JSON keyed by the injected model name. Each entry has numeric `input`, `cached`, `output`, and `cache_write` rates in USD per million tokens. |
| `LOCAL_SEND_EFFORT` | `false` | Opt-in effort parameter for custom development endpoints. |

Replace planning rates with the applicable price sheet before comparing USD results. The ledger reserves text and image usage conservatively. If a stream starts and loses its final usage report, that attempt debits its reservation locally. Evaluator usage frames carry the counts actually observed. Billing outside the model call, including rubric judging, is outside this ledger.
