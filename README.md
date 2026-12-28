# PLE engineering agent harness

A Python agent that reads project evidence, builds engineering deliverables and checks the exported files before accepting an optimization. Built for [Physical-Engineering's Last Exam](https://www.kaggle.com/competitions/physical-engineerings-last-exam). The evaluation suite and interactive replay work without Docker or an API key.

**Can a cheaper schedule still satisfy the specification?** Dropping a required valve makes the total look better. This harness stores an accepted file separately, tries changes on a copy and requires evidence that the new file still covers the original requirements. It also tests the generated checker by giving it deliberately damaged copies.

[Open the demo guide](docs/DEMO.md) · [Inspect measurements](docs/EXPERIMENTS.md) · [Review the architecture](docs/ARCHITECTURE.md) · [Check submission status](docs/KAGGLE_SUBMISSION.md)

![The offline replay identifies the missing valve and shows the two sources requiring it.](docs/demo.png)

## Try the missing-valve case

Open [demo/index.html](demo/index.html) locally after downloading the repository. It is a self-contained replay of five **scripted** scenarios. Alternatively, from the repository root run the following and visit [localhost](http://127.0.0.1:8766/).

```bash
python -m http.server 8766 --bind 127.0.0.1 --directory demo
```

Choose **Missing valve · CH-04**. Compare the register with its annex, step through the repair and download the CSV. The register requires P-401 in A and V-402 in B. The annex requires at least four pumps and two valves. The objective minimizes installed count, a simple proxy for cost.

```csv
tag,quantity,unit,zone
P-401,4,ea,A
V-402,2,ea,B
```

The first draft lists only the pumps. Verification detects the omission. After repair, the proposed four-unit optimization drops the valve again. The verifier rejects it and the final bytes match the six-unit checkpoint. **Compare runs** shows measured elapsed time alongside explicitly simulated token and price calculations.

## How a run works

```mermaid
flowchart TD
  A[Google evaluator] <-->|WebSocket v1| B[Session and controller]
  B <-->|Streaming tool calls| C[One declared model]
  B --> D[Inventory and plan]
  D --> E[FTS5 or BM25 and scoped links]
  E --> F[Source and requirement records]
  F --> G[Tools and local MCP apps]
  G --> H[Reopen exported files]
  H --> I[Contracts, generated checker and mutations]
  I -->|FAIL or UNKNOWN, within limits| J[Repair]
  J --> H
  I -->|PASS| K[Save verified bytes]
  K --> L[Review in a fresh context]
  L -->|Dispute| J
  L -->|Comparable objective| M[Try one staged optimization]
  M --> N[Recheck original scope and objective]
  N -->|Reject| O[Restore checkpoint]
  N -->|Improve| P[Publish checked copy]
  O & P --> Q[Final file checks and report]
  L -->|No objective| Q
```

* **Evidence.** Page, section and sheet locators accompany SQLite FTS5 results. A Python BM25 fallback keeps retrieval available. Explicit revision and dependency links bring supporting annexes into the tool response through up to two hops. [Retrieval design](docs/RETRIEVAL.md)
* **Control.** A Python 3.12 async controller uses 13 JSON Schema-validated functions, bounded calls and context compaction. It discovers MCP tools over the evaluator's HTTP relay. One model performs the work and a fresh review. A short, file-free prompt can use a format-only path. [State transitions](docs/ARCHITECTURE.md)
* **Acceptance.** Native file checks, declared CSV row constraints, workbook cache comparisons, checker read tracking and mutation probes produce PASS, FAIL or UNKNOWN. A staged optimization must keep the checker and accepted constraints fixed and improve a comparable objective. File replacement is atomic per file. [Verification contract](docs/VERIFICATION.md)
* **Measurement.** Session events omit model text and tool payloads. Independent scoring runs outside the server. JSONL trials, CSV exports, run metadata and paired SQLite comparisons separate scripted, local-model and official work. [Metric definitions](docs/EVALUATION.md)

The runtime uses the OpenAI-compatible streaming client, websockets, SQLite, jsonschema, PyMuPDF, openpyxl and python-docx. The local GGUF experiment uses an optional CPU-only llama.cpp binding. The browser demo uses plain HTML, CSS and JavaScript. Neither development path is imported by the competition service.

## Run the offline suite

### Linux and Windows with WSL2

On Windows, run `wsl --install -d Ubuntu` from an administrator PowerShell if needed. Restart when prompted, open Ubuntu and keep the checkout under the Linux home directory. Use a trusted private checkout or extract the ZIP. With Git, tar and [uv](https://docs.astral.sh/uv/getting-started/installation/) installed, run from the project root.

```bash
uv venv --python 3.12 .venv
source .venv/bin/activate
uv pip install -r requirements-dev.txt
python -m evaluation offline --split dev --out runs/dev
python -m evaluation retrieval --split heldout --out runs/search
python -m pytest -q --cov=harness --cov=evaluation --cov=serve
ruff check .
mypy
```

The three historical comparisons below read the original implementation from commit `dce1dec`. A full clone of `main` includes that history. To work offline, clone the supplied Git bundle with `git clone -b main ple-history.bundle ple` before setup. From an extracted ZIP, add `--skip-original` to each command. The archived [results](evaluation/results/) include the original baseline.

```bash
python -m evaluation verification --out runs/verification
python -m evaluation schedules --out runs/schedules
python -m evaluation workflow --out runs/workflow
```

The tests and scripted workflow execute repository-controlled commands and Python checkers on the host. Use only trusted fixtures. A real autonomous agent requires an isolated task environment. The [local-model runner](docs/EVALUATION.md) handles text only. Runtime packages are pinned separately in [requirements.txt](requirements.txt).

### Google Colab

Use a private, approved CPU notebook and upload only the source ZIP. Keep credentials and competition data out of the notebook. No Drive mount is required. In a fresh session run the following cells.

```python
!unzip -q /content/ple-harness.zip -d /content
%cd /content/ple-harness
!pip -q install uv
!uv venv --python 3.12 .venv
!uv pip install --python .venv/bin/python -r requirements-dev.txt
!bash -lc 'source .venv/bin/activate && python -m evaluation offline --out runs/dev && python -m pytest -q'
```

These instructions were exercised on Linux. WSL2, Colab and Azure have separate host policies and were not tested here. See the [Docker and Azure guide](docs/KAGGLE_SUBMISSION.md) for official validation on an authorized machine.

## What the experiments show

| Test | Reference | Revised condition | Scope |
|---|---:|---:|---|
| False acceptance of labeled FAIL pairs | 7/15 | **0/15** | Development cases include two inadequate checkers |
| False acceptance of invalid schedule variants | 16/28 | **0/28** | Four held-out projects with supplied contracts |
| Correct final schedules | 3/5 | **5/5** | Scripted controller, identical proposals and independent grading |
| Complete evidence in top three | 16/40 | **40/40** | FTS5 vs scoped traversal with supplied links |
| Local Qwen strict answers | 0/10 direct | **0/10** graph | Real greedy CPU inference on synthetic inputs |
| Parseable JSON with graph context | 1/10 | **10/10** | Separate development run with grammar, zero strict successes in either arm |

The stronger checks needed more orchestration in the scripted workflow. The revised controller averaged 5 model requests against 4.4 for the original. Removing dependency links erased the graph's recall advantage. The live experiment shows why retrieval and parse rates alone cannot establish answer quality. The clean test run passed **52 tests** with **77.19% statement coverage** across the harness, evaluation modules and server. See the [ablations, times and uncertainty](docs/EXPERIMENTS.md) and [test evidence](evaluation/results/quality/).

**Competition status.** The [manifest](submission.yaml) selects only Gemini 4 Neon. No official score, full live agent success, measured dollar saving or production deployment is claimed. The proxy checks and genuine public-dev export remain outstanding. This is experimental software. An engineering professional must review consequential decisions.

## Next experiments

Blindly annotate unseen project files to measure requirement and revision extraction. Repeat matched full-agent trials under an approved isolation and cost budget. Compare citation completeness, rejection errors, latency and billed usage on independent task families. Quantify the cost of a separate planner before adding another model turn. [Limitations and safety](docs/LIMITATIONS.md)

## Project history and attribution

[Google's Apache-2.0 starter](https://github.com/google-research/ple/tree/5cf736f8b6e6f28eea71cae52de0c3bedaa88fa2/sample_submissions) supplied the unmodified taskbridge.py and parts of the streaming assembly. The original project introduced the controller, tools, evidence store, checker and rollback workflow. The evaluation and reliability update added graph traversal, stronger acceptance checks, tracing, benchmarks, tests and replay with Codex assistance. See the [initial audit and research sources](docs/INITIAL_AUDIT.md), [change inventory](docs/IMPLEMENTATION_STATUS.md), [interview guide](docs/INTERVIEW_PREPARATION.md) and [résumé evidence](docs/RESUME_EVIDENCE.md).

The repository carries the [Apache License 2.0](LICENSE). Optional Qwen weights and competition data are excluded and retain their own terms. Keep the entry private and follow the current competition sharing rules.
