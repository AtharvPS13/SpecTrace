# PLE engineering harness

A Python 3.12 entry for the Physical-Engineering’s Last Exam agent-harness competition. The default model is Gemini 4 Neon. A controller tracks source authority, asks the model to build a task-specific acceptance checker, tests that checker on damaged copies and retains the last accepted set of deliverables during optimization.

## Local verification

From the repository root, run the following on Linux or WSL2 with Bash and uv. Dependency installation needs internet access. After installation the tests use only loopback WebSockets, a streaming HTTP fixture and temporary working directories. The task-side helper subprocesses inherit the activated virtual environment.

```bash
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements.txt
source .venv/bin/activate
python -m unittest discover -s tests -v
```

The suite exercises the upstream wire protocol, the single-file and MCP smoke paths, paginated JSON/SSE catalogs, provider request shapes, incomplete-stream retry, cost admission, long logs, image transmission, formula caches, candidate rollback, fresh-review disagreement and cancellation during a pending model request. In the full engineering fixture the first schedule omits a required entity. After repair, the model proposes a cheaper schedule that omits the entity again. The test compares the final serialized bytes with the verified schedule.

## Run the official evaluator

Use sibling directories called `ple` and `ple-harness`. Start from their parent for the checkout commands below. For an extracted source ZIP, initialize a local Git repository so the kit can build a committed entry.

```bash
git clone https://github.com/google-research/ple.git ple
git -C ple checkout 5cf736f8b6e6f28eea71cae52de0c3bedaa88fa2
git -C ple-harness init -b main
git -C ple-harness add .
git -C ple-harness commit -m "Add PLE engineering harness"
cd ple
uv run python -m kit validate ../ple-harness
```

The live runs require a **local Docker daemon** and model-proxy access. Put the real `MODEL_PROXY_URL` and `MODEL_PROXY_KEY` in `ple/local.env`, outside the entry. The public dev runner also needs Harbor and a judge for rubric tasks. The pinned upstream instructions cover model and judge setup, resources, and optional predownloaded data. [Model proxy](https://github.com/google-research/ple/blob/5cf736f8b6e6f28eea71cae52de0c3bedaa88fa2/docs/models.md) · [Dev evaluator](https://github.com/google-research/ple/blob/5cf736f8b6e6f28eea71cae52de0c3bedaa88fa2/eval/README.md)

```bash
uv tool install harbor==0.20.0 --with websockets
uv run python -m kit check ../ple-harness --env-file local.env --cancel-test
uv run python eval/run.py ../ple-harness --env-file local.env \
  --tasks engineers-estimate-check,data-hall-mep-routing,fire-test-validation-memo \
  --trials 1 --no-export
```

The first live command checks the model, server, file creation, MCP and cancellation. Fresh source checkouts lack the generated dev evidence that the official kit requires for its final submission-ready status. The second command runs three public tasks serially and preserves any existing exports. For the eventual competition entry, run the official full dev evaluation and commit its genuine exported outputs as directed by the kit. The ZIP contains source and offline fixtures.

## Where to change behavior

| File | Responsibility |
| --- | --- |
| `serve.py`, `taskbridge.py` | Listen on the injected port, process the evaluator’s WebSocket frames and return the latest checkpoint on cancellation. The bridge is the upstream file, copied byte for byte. |
| `harness/controller.py`, `prompts/` | Phase entry, deadlines, context epochs, one independent review, bounded repairs, and deterministic finalization. |
| `harness/llm_client.py`, `streaming.py`, `pricing.py` | Stream assembly, per-call provider fields, retry admission, usage reporting and phase spend. |
| `harness/evidence_service.py`, `formats.py`, `search.py` | Inventory, source-located excerpts, SQLite FTS5 with in-memory BM25 fallback, revision records and PDF crops. |
| `harness/mcp_gateway.py`, `tools.py` | Thirteen fixed model tools, searchable local catalogs, exact schemas, local argument validation and range-readable results. |
| `harness/acceptance_runner.py`, `task_audit.py` | Per-format file reopening, observed input reads, independently recomputed workbook values, mutation controls, objective comparison and restoration. |
| `harness/remote.py`, `task_runtime.py`, `write_policy.py` | Six concurrent evaluator requests, file transfer, producer-side log spooling, scratch-only shell workflow and optional kernel write enforcement. |

The serve container keeps a private per-session directory below `/tmp/harness_state/`. The evaluator gives each task its own task container. That container keeps all harness intermediates below `/tmp/ple_scratch/`. Shell commands start in its `work/` directory. Binary deliverables are assembled there and published through `write_file(path, copy_from)`. On Linux kernels exposing Landlock ABI 3 or newer, model-issued shell processes and generated Python audits have kernel-enforced write access only to that work directory. The inventory records whether the kernel supports enforcement. On other kernels the shell relies on scratch working paths and the worker instructions. The model-facing file tools validate paths separately.

## How a candidate is accepted

1. Inventory project inputs, hash files and index text. Collect governing revisions, scoped amendments, entities, requirements and requested output paths. An unreadable file has a searchable extraction-failure record. A page without usable text is a candidate for a rendered drawing view.
2. Write an early candidate, then generate `/tmp/ple_scratch/audit.py`. Its `check(files)` function receives a mapping from declared absolute output paths to the copies it must open. Every check returns an identifier, observed evidence and a tri-state verdict. Evidence, quantities and code editions come from this task’s source material.
3. Reopen every declared output and check its native structure. For spreadsheets, compare formula mode, saved results and the checker’s independently calculated `recomputed[final_path]["Sheet!Cell"]`. Missing evidence yields UNKNOWN or FAIL. CAD parsing depends on the libraries in the task image. Project-specific tolerances, placements, connectivity and clearances are obligations of the generated checker.
4. Run the checker on the originals and on pristine copies, then inject a defect into copies. A passing checker that also accepts the damaged copy cannot promote a candidate. The vault holds the serialized files, requirements, checks, objective, verifier hash and checksums. Candidate selection compares like-named physical objectives with matching units and directions.
5. Give a new model context the original task, source index, selected source excerpts and reopened outputs. The review excludes the worker’s verdict. A confirmed finding needs a sourced resolution and a corresponding passing check. A malformed or empty verdict keeps the review unresolved. Optimization uses staged copies and the accepted verifier. A failed proposal leaves the incumbent in place.
6. Finalize deterministically, reopen the chosen paths and report governing evidence, observed results, recorded checks and unresolved items. For a short smoke task the controller preserves the requested response after file QA.

The checker can validate only the constraints it recovered. A single mutation is a test of checker sensitivity. A successful local audit cannot establish an official hidden gate or a leaderboard score. An IFC model without a usable task-side geometry library, an illegible drawing, or a missing edition of a governing standard may leave a material requirement unresolved.

## Model selection, caching and budgets

Use the `model_api` field for the competition model and keep service credentials in the evaluator. The program reads `MODEL_NAME`, `OPENAI_BASE_URL` and `OPENAI_API_KEY` at runtime. To compare models, change the manifest declaration to `google-cloud/claude-opus-5-5`, `google-cloud/gemini-4-hydrogen` or `google-cloud/gemini-3.8-flash`. A development-only OpenAI-compatible model uses the official kit’s local-model configuration. The model provider must implement streaming chat completions with tool calls.

Gemini gets the stable tool declarations and an append-only conversation within each epoch. The adapter retains provider-specific fields on their original tool-call entries. Claude gets ephemeral cache markers on its system message and newest eligible text block. A compaction starts an epoch from the original instruction, a validated snapshot of the task ledgers, outstanding checks and at most two intact tool exchanges. Cache hits depend on the endpoint. Each completed call reports its observed token counts to the evaluator.

| Setting | Default | Effect |
| --- | --- | --- |
| `TASK_BUDGET_USD` | `9.50` | Estimated per-task model allowance. Additional calls stop at 92% of spend or when the remaining allowance cannot admit a reply. |
| `ENABLE_AUTHORITY_LEDGER` | `true` | A1. Setting false disables revision/authority updates while retaining document IDs for retrieval. |
| `ENABLE_MUTATION_AUDIT` | `true` | A2. Setting false skips the pristine-copy and corruption checks. |
| `ENABLE_FRESH_AUDIT` | `true` | A3. Setting false skips the independent model call and its repair opportunity. |
| `ADAPTIVE_EFFORT` | `true` | A4. Setting false requests high effort throughout supported calls. |
| `PRIMARY_EFFORT` | `high` | Set to `xhigh` to request deeper Neon solve, audit and optimization turns. A targeted rejection downgrades the request to high and emits a log entry. |
| `COMPACT_THRESHOLD_TOKENS` | `120000` | Start another context epoch at this reported input-token level. |
| `MAX_OUTPUT_TOKENS` | `32000` | Desired generation ceiling, reduced when needed by the budget admission check. |
| `PRICE_TABLE_JSON` | built-in planning rates | JSON keyed by the injected model name. Each entry has numeric `input`, `cached`, `output`, and `cache_write` rates in USD per million tokens. |
| `LOCAL_SEND_EFFORT` | `false` | Opt-in effort parameter for custom development endpoints. |

Replace planning rates with the applicable price sheet before comparing USD results. The ledger reserves text and image usage conservatively. If a stream starts and loses its final usage report, that attempt debits its reservation locally. Evaluator usage frames carry the counts actually observed. Billing outside the model call, including rubric judging, is outside this ledger.

## Provenance and license

The repository is licensed under Apache-2.0. The upstream transport and the streaming reply assembler originate from Google’s Apache-2.0 starter at commit `5cf736f8b6e6f28eea71cae52de0c3bedaa88fa2`. The SHA-256 digest of the verbatim transport is `2f15766091ff1be44d58128d690177c7756c75e06650a46f706533e6b31b12a6`. [Upstream transport and sample submissions](https://github.com/google-research/ple/tree/5cf736f8b6e6f28eea71cae52de0c3bedaa88fa2/sample_submissions)
