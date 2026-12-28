# Implementation and evidence status

The evaluation and reliability update is part of `main`. Merge commit `1eb21e2` includes all nine commits from `feature/agent-evaluation-and-reliability` through `1ae94f5`. The [initial audit](INITIAL_AUDIT.md) predates the engineering changes. The historical comparison runners still use the original implementation at `dce1dec042cb3bb257c14f901a722c5ec8a11528`.

The merge produced the same source tree as the tested feature tip. A local rerun on the merge passed all 52 tests in 24.17 seconds with 77.19% statement coverage. Ruff, scoped mypy, the development benchmark and the held-out retrieval run also passed. The table retains the original clean-install timing for comparison.

**History note.** The 11 commits in this update use reconstructed dates spanning 14–28 December 2026. The original commits were recorded on 28 December 2026. Each commit message identifies the original author, timestamp and revision. The first nine were authored by Codex. The three earlier baseline commits retain their original metadata.

## What is established

| Capability | Implementation and test status | Evidence boundary |
|---|---|---|
| Reproducible engineering corpus | 60 versioned instances, seeded regeneration, independent labels, split and byte checks | Synthetic design and shared families |
| Evaluation | Offline client, component and workflow experiments, local GGUF runner, Google kit adapter, metric exports and paired comparison | [Seven experiment folders](../evaluation/results/) with disjoint measurement modes |
| Verification | Schema and row constraints, quantity checks, strict mutation failures, comparable objectives, requirement freeze, verified file replacement | 25 labeled file/checker pairs and 36 schedule variants. Both reran consistently |
| Index and graph | FTS5 and fallback retained, filtered results, scoped revisions, traversal, impact and conflict queries | 40 held-out queries with supplied links. No learned retrieval or automatic relation extraction result |
| Orchestration | Bounded repairs, last-attempt recheck, phase traces, timeout and loop safeguards, review and staged optimization | 45 scripted trials across nine configurations. Repeated final-state comparisons matched |
| Local inference | 30 held-out Qwen generations and 20 exploratory development generations | Real local text inference. Zero strict successes. No autonomous model-driven commands |
| Demo | Single-file replay, original comparison, tool events, CSV downloads | Playwright with Chromium checked five cases, six steps and two widths. Scripted turns |
| Testing | Clean Python 3.12.14 environment with development dependencies only. 52 tests passed in 32.87 s | 2,014 of 2,609 statements covered (77.19%) across harness/, evaluation/ and serve.py. Python child processes are outside the coverage collection. No branch or frontend coverage claim |
| Static checks | Pinned dependency check and Ruff passed. Mypy passed on graph, telemetry, metrics and pricing | Hosted GitHub Actions configured, not executed. The upstream bridge is excluded from lint and coverage |
| Official evaluation | Neon manifest validated. Local Docker diagnostic and separate kit checks documented | [Blocked](KAGGLE_SUBMISSION.md) by missing model access and genuine artifacts. No official dev score, Stage 1 package, Stage 2 trial or submission |

## File inventory relative to the original

* **New development code** — evaluation/__main__.py, report.py, metrics.py, compare.py, offline.py, retrieval.py, live.py, answer.gbnf, official.py, experiments/ and datasets/. The four versioned JSONL files separate visible inputs from labels. evaluation/results/ contains measurements and quality logs.
* **Runtime changes** — harness/graph.py and telemetry.py are new. Changes to controller.py, acceptance_runner.py, task_audit.py, evidence_service.py, search.py, tools.py, llm_client.py, pricing.py and prompts/engineer.txt implement the new behavior. The original 13-function interface remains.
* **Quality and demonstration** — tests/test_dispatch.py, test_evaluation.py, test_file_contracts.py and test_safety.py are new. Added demo/build.py, template.html, index.html and check_ui.py, requirements-dev.txt, requirements-local-model.txt, pyproject.toml, .env.example and .github/workflows/ci.yml. Updated .gitignore.
* **Communication** — replaced the README, retained the historical writeup with a status note, added a screenshot, [design diagrams](ARCHITECTURE.md), [retrieval](RETRIEVAL.md), [verification](VERIFICATION.md), [evaluation protocol](EVALUATION.md), [experiments](EXPERIMENTS.md), [demo guide](DEMO.md), [limitations](LIMITATIONS.md), [interview guide](INTERVIEW_PREPARATION.md), [résumé evidence](RESUME_EVIDENCE.md), this status, the audit and competition checklist.
* **Unchanged contracts** — submission.yaml, serve.py, harness.py, taskbridge.py, requirements.txt, LICENSE, tests/fixtures.py and tests/test_harness.py. No competition files, weights, API keys, Docker layers or local environments are distributed.

Run `git diff --name-status dce1dec..1eb21e2` to see the files included in the merge or `git log --oneline dce1dec..1ae94f5` to inspect the nine feature commits. The Git bundle carries both branches and the history needed by the historical runners. The ZIP contains the tracked source and reports from `main`.

## Remaining decisions

1. Measure source, edge and requirement extraction on independently annotated unfamiliar projects. The current corpus measures traversal given a correct graph.
2. Test isolated full-agent behavior on approved models with fixed parameters and repeated trials. Compare tool decisions, latency, billed usage and failures. The local Qwen trial cannot answer whether fresh review helps a real model.
3. Complete the [official checklist](KAGGLE_SUBMISSION.md) with authorized credentials, data access and cost approval. Preserve the actual exports and collect cross-model evidence before finishing the historical writeup.
4. Review [contributions and evidence](RESUME_EVIDENCE.md) and add independently authored cases before presenting the work as your own. The project is hosted at [AtharvPS13/SpecTrace](https://github.com/AtharvPS13/SpecTrace). No paid services or Kaggle submissions were used for this update.
