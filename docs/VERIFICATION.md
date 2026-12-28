# Acceptance, repair and rollback

A candidate is the serialized file set at the declared paths. The worker's statement that a task is complete ends a phase. The task-side verifier makes a separate decision.

## Contract example

A register requires both P-401 and V-402. The quantity annex specifies at least four pumps and two valves in whole units. Alongside the source and requirement records, the worker can register these CSV contracts with ledger_update.

```json
[
  {"kind":"deliverables","record":{"id":"S","path":"/app/schedule.csv","id_field":"tag","columns":["tag","quantity","unit","zone"],"sum_column":"quantity"}},
  {"kind":"entities","record":{"id":"P-401","source":"D0002","description":"Pump","deliverable":"/app/schedule.csv","fields":{"quantity":{"min":4,"integer":true},"unit":"ea"}}},
  {"kind":"entities","record":{"id":"V-402","source":"D0002","description":"Valve","deliverable":"/app/schedule.csv","fields":{"quantity":{"min":2,"integer":true},"unit":"ea"}}}
]
```

`Acceptance.run` joins these records by path and passes the row contracts and requirement meanings to `task_audit.operate`. CSV/TSV parsing checks header uniqueness, required columns, rectangular rows, complete unique tags, exact strings and finite decimal bounds. Use sum_column only for additive objectives. The independent total must match the reported objective within relative and absolute tolerances of 1e-10. Cross-row physical formulas and constraints without declarations still need the generated checker or external review.

## Decision table

| Observation | Decision |
|---|---|
| A file is empty, malformed, missing a row, below a bound or has an incorrect unit | FAIL |
| A formula lacks a saved value or disagrees with a supplied recomputation | FAIL |
| An explicit governing conflict, missing independent recomputation, unavailable parser, timeout, duplicate check ID or unread output | UNKNOWN |
| A generated check fails or a checker accepts a corrupted copy | FAIL |
| A damaged copy produces only an exception or inconclusive response | UNKNOWN |
| All covered checks pass on observed files, cached values agree and all enabled negative controls return FAIL | Eligible for promotion subject to scope and objective checks |

An XLSX checker must return a map from each canonical path to cell identifiers such as `Sheet!A2` and independent values. The runner compares caches with relative tolerance 1e-8 and absolute tolerance 1e-10. It does not implement an Excel calculation engine. A checker that copies a stale value can still be wrong. IFC, DXF and PDF checks rely on available task libraries. Format-only checks do not establish engineering adequacy.

## A checker is itself a hypothesis

The generated audit runs in a separate Python process. Its `check(files)` must open the mapped files and return nonempty evidence with distinct IDs. A Python audit hook observes opens. It cannot prove correct interpretation. Before enabling optimization, the runner replays the checker on intact copies and then injects up to three faults. It deletes the final CSV/TSV row, substitutes −1 into an all-positive integer quantity, qty or count column, or removes another file. Independent controls are restored between probes. Signed adjustments, optional trailing rows and optional files can cause false alarms. The cap limits work and can miss later files. A passing checker can still be incomplete or adversarial.

The acceptance challenge set labels **file and checker pairs**. Six are valid, 15 require failure and four require abstention. The 15 include two valid CSVs paired with inadequate checkers. This distinction matters when quoting the false acceptance rate. A development run exposed an unhandled fractional count. The integer constraint was added before the final regression measurement, so the set is a development test.

## Replacement invariants

1. Copy verified files into a new folder. Verify each copy's digest, then record checks, objective, file contracts, requirement definitions and checker digest. Publish the current-manifest pointer by atomic rename.
2. Edit staged paths. The controller prevents audit-file edits and non-decision ledger changes during optimization. The task-side gate compares prior requirements and contracts, requires the same checker digest and an unchanged objective name, direction and unit, then requires strict improvement. Review repair is a separate route that can correct an audit and add obligations.
3. Before restoring any file, validate all saved digests. Replacement uses a temporary file in the destination directory and a checked rename. A failed copy triggers recovery from the prior snapshot. Individual replacements are atomic. A power loss or forced kill between multiple files can leave a mixed set. This is a task-local checkpoint, without cross-container crash recovery.
4. Reopen the final files. A dispute keeps the overall assessment UNKNOWN. The live evaluator grades the final state independently.

Run `python -m pytest -q tests/test_safety.py` for the individual invariants. Run `python -m evaluation verification` for the controlled comparison with historical code. The no-rollback negative control exists only inside evaluation/experiments/peer.py.
