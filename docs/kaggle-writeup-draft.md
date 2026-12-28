# Checking engineering deliverables before optimizing them

> Historical draft from dce1dec. The [new experiments](EXPERIMENTS.md) use synthetic tasks and cannot fill the missing official results.

**[SpecTrace](https://github.com/AtharvPS13/SpecTrace) · Stage 1 writeup draft · AtharvPS13 · Gemini 4 Neon**

An engineering schedule can become cheaper when a required row disappears. A model that compares only totals can mistake that omission for an improvement. Our harness keeps a copy of the last candidate that passed its checks. Before accepting a cheaper proposal, it reopens the exported files, checks their contents against the requirements, and compares objectives in the same units.

## From project evidence to checks

The harness inventories project files, assigns source IDs and indexes excerpts with page, sheet or cell locations. The worker records which revisions govern each requirement and which entities must appear in each output. A scoped amendment can supersede one drawing detail while leaving the rest of the drawing applicable. For drawings, the worker can inspect a rendered crop. For local project apps, it searches the tool catalog and requests the schema of an individual tool before calling it.

The worker produces a first deliverable and a Python checker. The checker receives paths to serialized files. The runner records which files it actually opens, matches reported checks to the requirement register and assigns PASS, FAIL or UNKNOWN. Before trusting a passing checker, the runner repeats the check on pristine copies and introduces a fault into another copy. A checker that still approves a damaged schedule cannot promote it.

A separate model call sees the original instruction, source evidence and excerpts from the reopened outputs. It reconstructs requirements without seeing the worker’s verdict. Unresolved findings block optimization. A later candidate must pass the accepted checker and improve the recorded physical objective before it replaces the incumbent.

## Cost and portability

One model serves the task. The harness keeps its 13 tool declarations stable and transfers large logs and drawings on demand. It records model usage by phase, limits repair attempts and reserves time for final verification. The default USD 9.50 allowance uses configurable planning rates. Measured spend must come from evaluation runs.

## What we verified

Sixteen offline integration tests passed. In one test, the first schedule omitted a required row. The harness repaired the schedule, submitted it to independent review and rejected a later proposal that reduced its total by dropping the row again. A separate test detected a saved spreadsheet formula result ten times its independently recomputed value. These tests used a scripted model endpoint. They establish specific software behaviors. Engineering accuracy, model generalization and actual cost still require measured public-dev runs.

## Evaluation evidence pending

Before publication, add the final artifacts-bearing commit SHA, measured task coverage and scores, score versus compute, cross-model comparison, and ablation results. Report failed or ungraded runs and attach the figures required by the Kaggle form.