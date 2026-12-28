# SpecTrace - LLM Agent for Engineering Documents

**Dec 2026** · [Kaggle | Physical-Engineering’s Last Exam (PLE)](https://www.kaggle.com/competitions/physical-engineerings-last-exam)

Python, SQLite FTS5, Model Context Protocol (MCP), JSON Schema

SpecTrace extends a multi-step LLM agent that uses [13 tools](harness/tools.py) to turn engineering specifications into equipment schedules. I used an AI coding assistant to add graph retrieval and check revised schedules against the original requirements.

A schedule can look cheaper simply because a required row disappeared. SpecTrace traces each required component back to its source, checks the exported CSV and keeps a verified copy. If a proposed revision drops a component, changes its units or violates a quantity constraint, the agent can restore the last accepted schedule.

[Try the offline demo](#try-the-offline-demo) · [Explore the experiments](docs/EXPERIMENTS.md) · [Review the architecture](docs/ARCHITECTURE.md) · [Run the tests](#run-the-offline-suite)

## Key results

| Experiment | What changed | What the comparison showed |
|---|---|---|
| [Retrieval](evaluation/results/retrieval/report.md) | Added two-hop graph traversal to SQLite full-text search | Recall@3 rose from **68.3% to 100%** on 40 held-out synthetic queries. Removing the supplied document links brought recall back to **68.3%**. |
| [Schedule verification](evaluation/results/schedules/report.md) | Checked equipment IDs, units and quantities against the register and annex | False acceptances fell from **16 to 0** on 28 invalid synthetic schedules. All **8 valid cases** passed in both versions. |
| [Local Qwen benchmark](evaluation/results/structured/report.md) | Compared retrieval and decoding methods across **50 responses** | On 10 paired prompts, constrained decoding increased parseable JSON outputs from **1 to 10**, but only **2 of the 10** contained the correct value. |

The retrieval and schedule tests used supplied project metadata. The Qwen benchmark ran real local inference on synthetic inputs. **None of the 50 responses passed all three checks** for value, unit and supporting sources. These experiments do not establish an official PLE score.

## Try the offline demo

[Download SpecTrace](https://github.com/AtharvPS13/SpecTrace/archive/refs/heads/main.zip), extract the ZIP and open [demo/index.html](demo/index.html) in a browser. The demo replays five scripted scenarios without Docker, an API key or a network connection. If your browser blocks local files, run the following from the project root and visit [localhost](http://127.0.0.1:8766/).

```bash
python -m http.server 8766 --bind 127.0.0.1 --directory demo
```

Choose **Missing valve · CH-04**. The design register places pump P-401 in zone A and valve V-402 in zone B. A separate annex specifies at least four pumps and two valves. The first draft includes only the pumps.

![SpecTrace detects the missing V-402 row and shows the design register and quantity annex.](docs/demo.png)

Step through **Repair** to see the corrected schedule.

```csv
tag,quantity,unit,zone
P-401,4,ea,A
V-402,2,ea,B
```

The next proposal reduces the installed count from six to four by removing both valves. SpecTrace rejects the proposal. At **Restore**, the downloaded CSV matches the verified six-unit schedule byte for byte.

Use **Tool trace** to inspect the calls and **Compare runs** to see how the original and revised controllers handled the same case. The file operations and elapsed times were measured locally. Model replies, token counts and cost estimates are scripted. [Full demo walkthrough](docs/DEMO.md)

## How SpecTrace works

```mermaid
flowchart TD
  A[Engineering documents] --> B[SQLite FTS5 and scoped document links]
  B --> C[Source-linked requirements]
  C --> D[Generate an equipment schedule]
  D --> E[Reopen the CSV and test the checker]
  E -->|FAIL or UNKNOWN| F[Repair within budget]
  F --> E
  E -->|PASS| G[Save a verified copy]
  G --> H[Review in a fresh model context]
  H -->|Dispute| F
  H -->|Comparable objective| I[Try one revision on a copy]
  I --> J{Same requirements and a better objective?}
  J -->|Yes| K[Publish the checked revision]
  J -->|No| L[Restore the verified copy]
  H -->|No objective| M[Final file checks and report]
  K --> M
  L --> M
```

1. **Retrieve evidence.** SpecTrace indexes PDF pages, document sections and spreadsheet rows with source locations. SQLite FTS5 finds the equipment tag. The graph follows explicit revision and dependency links for up to two hops, so the agent can find an annex even when it never mentions the tag. Python BM25 provides a lexical fallback. [Retrieval design](docs/RETRIEVAL.md)
2. **Build the schedule.** A Python 3.12 controller records governing sources, required components and output paths. It validates tool arguments with JSON Schema and uses MCP to discover and call local application tools through the evaluator. [Controller and execution flow](docs/ARCHITECTURE.md)
3. **Verify the exported file.** The verifier checks the saved rows against declared IDs, units and quantity bounds. It tests the generated checker on intact and deliberately damaged copies. A missing row or negative count should trigger an explicit failure. An inconclusive check returns `UNKNOWN` and blocks acceptance. [Verification rules](docs/VERIFICATION.md)
4. **Review and revise.** The same model reviews evidence and outputs in a fresh context. A proposed optimization must preserve the accepted requirements and checker, then improve an objective with the same name, direction and units. The controller bounds retries and records timing, tool status and usage without logging model reasoning. [Measurement definitions](docs/EVALUATION.md)

## What the benchmarks measure

The [versioned dataset](evaluation/datasets/v1/) contains 60 synthetic engineering tasks across 10 categories, split into 20 development and 40 held-out cases. Answer keys are stored separately from agent inputs. The splits share task templates.

- **Retrieval.** Recall@3 measures the share of relevant documents found within the first three results, averaged over queries. The graph used supplied links. Extracting those links reliably from unfamiliar documents remains an open question.
- **Verification.** The 36 schedule variants came from four held-out projects. A [separate test of 25 file and checker pairs](evaluation/results/verification/report.md) found that the original verifier accepted 7 of 15 pairs labeled FAIL. The revised verifier accepted none.
- **Scripted workflows.** An independent grader checked the final CSVs in [five scenarios](evaluation/results/workflow/report.md). The original controller produced 3 correct schedules and SpecTrace produced 5. Average scripted model requests increased from 4.4 to 5 per task.
- **Local inference.** Qwen2.5-0.5B-Instruct generated [30 responses](evaluation/results/live/report.md) across direct, lexical and graph conditions on 10 held-out prompts. A separate [20-response experiment](evaluation/results/structured/report.md) compared the same 10 development prompts with and without a JSON grammar. The model generated text only. The full agent has yet to run with an authorized competition model.

The [experiment report](docs/EXPERIMENTS.md) includes ablations, latency, uncertainty and negative results. The [raw records](evaluation/results/) include JSONL trials, CSV exports and run settings. The [test suite](evaluation/results/quality/pytest.txt) passed **52 tests** with **77.19% statement coverage** across the harness, evaluation modules and server.

## Run the offline suite

### Linux and Windows with WSL2

On Windows, run `wsl --install -d Ubuntu` from an administrator PowerShell if needed. Restart when prompted, open Ubuntu and keep the checkout under the Linux home directory. With Git, tar and [uv](https://docs.astral.sh/uv/getting-started/installation/) installed, clone [SpecTrace](https://github.com/AtharvPS13/SpecTrace) and enter the project folder.

```bash
git clone https://github.com/AtharvPS13/SpecTrace.git
cd SpecTrace
```

If you downloaded the ZIP, open the extracted `SpecTrace-main` folder instead. Run the following commands from the project root.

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

The three historical comparisons below read the original implementation from commit `dce1dec`. A full clone of `main` includes that history. If you have the offline bundle, use `git clone -b main SpecTrace-history.bundle SpecTrace` before setup. From an extracted ZIP, add `--skip-original` to each command. The archived [results](evaluation/results/) include the original baseline.

```bash
python -m evaluation verification --out runs/verification
python -m evaluation schedules --out runs/schedules
python -m evaluation workflow --out runs/workflow
```

The tests and scripted workflow execute repository-controlled commands and Python checkers on the host. Use only trusted fixtures. A real autonomous agent requires an isolated task environment. The [local-model runner](docs/EVALUATION.md) handles text only. Runtime packages are pinned separately in [requirements.txt](requirements.txt).

### Google Colab

Use a private, approved CPU notebook and upload [SpecTrace-main.zip](https://github.com/AtharvPS13/SpecTrace/archive/refs/heads/main.zip). Keep credentials and competition data out of the notebook. No Drive mount is required. In a fresh session run the following cells.

```python
!unzip -q /content/SpecTrace-main.zip -d /content
%cd /content/SpecTrace-main
!pip -q install uv
!uv venv --python 3.12 .venv
!uv pip install --python .venv/bin/python -r requirements-dev.txt
!bash -lc 'source .venv/bin/activate && python -m evaluation offline --out runs/dev && python -m pytest -q'
```

These instructions were exercised on Linux. WSL2, Colab and Azure have separate host policies and were not tested here. See the [Docker and Azure guide](docs/KAGGLE_SUBMISSION.md) for official validation on an authorized machine.

## Competition status and limitations

The [submission manifest](submission.yaml) selects Gemini 4 Neon. Google's kit validated the manifest and file layout. Official model checks and the public development evaluation still require authorized access. The [artifact check](evaluation/results/quality/kit-artifacts.json) reports 29 missing task outputs. [Kaggle validation and setup](docs/KAGGLE_SUBMISSION.md)

A verifier can miss a requirement that never entered the register. The next evaluation should use independently annotated projects to measure requirement and link extraction, then repeat full-agent trials with measured usage and latency. A qualified engineer should review consequential decisions. [Known limitations](docs/LIMITATIONS.md)

## Project history and attribution

[Google’s Apache-2.0 starter](https://github.com/google-research/ple/tree/5cf736f8b6e6f28eea71cae52de0c3bedaa88fa2/sample_submissions) supplied the unmodified `taskbridge.py` and parts of the streaming implementation. The original project introduced the controller, 13 tools, evidence store, checker and rollback workflow. The SpecTrace update used Codex to implement graph traversal, stronger verification, tracing, benchmarks, tests and the offline replay.

[Initial audit and research](docs/INITIAL_AUDIT.md) · [Implementation status](docs/IMPLEMENTATION_STATUS.md) · [Interview guide](docs/INTERVIEW_PREPARATION.md) · [Résumé evidence](docs/RESUME_EVIDENCE.md)

The code is licensed under [Apache 2.0](LICENSE). Optional Qwen weights and competition data are excluded and retain their own terms. Follow the [competition sharing rules](https://www.kaggle.com/competitions/physical-engineerings-last-exam/rules) and keep gated project data out of this repository.
