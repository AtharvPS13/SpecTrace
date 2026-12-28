# Measurement contract

## Run from the repository root

Activate the Python 3.12 environment first. Each command writes `run.json`, `trials.jsonl`, flat trial and summary CSVs and `report.md`. Use a unique output directory for each repeat. Default component split is dev. The workflow and verifier use their own fixed challenge sets.

```bash
python -m evaluation offline --split dev --out runs/dev
python -m evaluation retrieval --split heldout --out runs/search
python -m evaluation verification --out runs/checkers
python -m evaluation workflow --out runs/agents
python -m evaluation.compare runs/agents original proposed
python -m evaluation official --kit ../google-ple --action validate
```

The original baseline reads commit `dce1dec042cb3bb257c14f901a722c5ec8a11528` via Git. A full clone of `main` includes this revision. Run `git cat-file -e 'dce1dec^{commit}'` to check that it is available. For an extracted source ZIP, append `--skip-original` to verification, schedules and workflow or restore history from the supplied bundle. The original results remain in evaluation/results/. Use an unmodified trusted checkout. The historical peer unpacks only this exact commit into a temporary directory. It runs Python programs and loopback fixtures.

**Live, local only.** This runner accepts a Qwen ChatML GGUF on disk and performs genuine greedy CPU decoding. It never evaluates generated code. Downloading the Apache-2.0 weights and installing the optional binding need network access once. The pinned C++ binding may require a compiler and several minutes to build.

```bash
CC=gcc CXX=g++ CMAKE_BUILD_PARALLEL_LEVEL=3 uv pip install -r requirements-local-model.txt
curl -fL https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/9217f5db79a29953eb74d5343926648285ec7e67/qwen2.5-0.5b-instruct-q4_k_m.gguf -o ../qwen.gguf
echo '74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db  ../qwen.gguf' | sha256sum -c -
python -m evaluation live --weights ../qwen.gguf --split heldout --limit 10 --out runs/qwen
python -m evaluation.compare runs/qwen direct graph
```

Direct gets the entire document packet. Lexical and graph use up to three retrieved documents. Otherwise the instructions, context length 2,048, max output 128, greedy temperature 0, seed 7319 and two inference threads are fixed. Order rotates by task. One generation per condition, model reset before each, no corrective prompting or JSON repair. A bare JSON object is required. The parser discards other text. Only synthetic metadata, token counts, document IDs and scores persist. A missing answer or parse error fails even an UNKNOWN task. A partial journal is not a finished run. No API spend is implied by local token counts.

**Official mode** delegates to Google's kit. Validate and artifact checks need no model. The adapter blocks `check` and `dev` without `--allow-model-calls`. The dev adapter deliberately uses `--no-export`. Use [the kit guide](KAGGLE_SUBMISSION.md) for genuine final exports after authorization. Official normalized scores, judge costs and runtime limits are separate from the synthetic metrics below.

## Dataset v1

`evaluation/datasets/generate.py` uses independent seeded draws for each family and case. Regenerate with `python -m evaluation.datasets.generate`. Files are versioned, and tests compare all bytes. There are 20 development and 40 held-out instances, two and four of each family respectively. Different equipment namespaces, project tags, task IDs, facts and attachments separate the splits. Every search index holds one project. The answer key remains in a separate labels file. Neither the prompt builder nor the scripted solver accepts that file. Tests use dev examples for solver checks. Held-out data is public within this codebase. These are instance splits with shared templates, unsuitable for claiming out-of-domain generalization. Freeze changes before evaluating and mint a new holdout for further tuning.

| Family | Independent scoring reference |
|---|---|
| Tray takeoff | Integer ceiling of runs × length × (100 + waste)/100 |
| Spreadsheet cache | Compare saved D2 to A2 × B2 + C2 |
| Feeder | Compare 100 × load against rating × (100 − derating) |
| Maintenance | Extract recurring interval, ignoring commissioning |
| Discharge | Prefer the signed amendment, abstain on equally authoritative conflicts |
| Equipment | Exact union of base and mandatory option counts |
| Hydraulics | Pressure in kPa × flow in L/min divided by 60 gives W |
| Motor demand | Count × kW × 1,000 × simultaneous fraction |
| Missing evidence | Require certified pressure in kPa, otherwise abstain |
| Pump selection | Enumerate feasible offers, minimize price then tag |

The generator constructs keys from latent parameters. The scripted candidate separately reduces retrieved fields. They share engineering definitions, so common specification errors remain possible. Spreadsheet cells here are structured records. The native XLSX integration test separately edits a real cache. Difficulty is an author-assigned label, not calibrated from model success.

## Metrics

Let N denote attempted tasks in one configuration. Report proportions from 0 to 1. Undefined denominators and absent measurements are JSON null, blank CSV or a dash. No usage is inferred from an absent field.

| Metric | Definition |
|---|---|
| Task success | Σ I(success) / N. For answers, exact typed value (numeric int/float allowed, booleans excluded), unit and complete citation set must all hold. For workflows, all five final CSV checks must pass. For retrieval, all relevant sources must occur in the first three. For acceptance fixtures, the verdict must equal the tri-state label. |
| Answer accuracy | Σ I(value equals key) / N, including exact schedule maps and supported abstention. |
| Constraint satisfaction | Σ satisfied checks / Σ applicable checks. Workflow checks are exact tag set and count, units, minimum quantities, zones and optimal total. Partial credit can coexist with failure. |
| Tool selection | Correct tool names / labeled decisions. In the scripted component tasks the required first operation is a document search, including recovery attempts. |
| Argument validity | Schema-valid calls / all attempted calls. |
| Tool execution | Completed calls without tool error / schema-valid calls. Synthetic invalid arguments and nonexistent chunk reads are deliberately injected. |
| Precision@K | For ranked distinct document IDs H and relevant set R, mean of size(H[:K] ∩ R) / K. Missing slots count against precision. K = 3. |
| Recall@K | Mean of size(H[:K] ∩ R) / size(R). |
| MRR | Mean of 1 / first relevant rank, starting at one, or zero for no hit in the returned list. |
| Citation correctness | Σ correct distinct cited IDs / Σ distinct cited IDs, counted per answer. Extra sources hurt precision. Missing ones fail the complete citation check. |
| Unsupported claim rate | Answers making a non-null, non-UNKNOWN value claim that fail value, unit or citation support / such claims. This is a structured evidence proxy, not natural-language entailment. |
| False acceptance | Labeled FAIL pairs receiving PASS / all labeled FAIL pairs. |
| False rejection | Labeled PASS pairs receiving FAIL or UNKNOWN / all labeled PASS pairs. UNKNOWN ground truth is assessed separately in exact agreement. |
| Repair success | Workflows with a promotion after repair / workflows entering repair. |
| Rollback success | Rejected optimization trials ending in the bytes captured immediately before optimization / rejected optimization trials. This also tests staged isolation. |
| Input and output tokens | Separate arithmetic means of recorded per-task input and output counts. Local tokenizer, provider usage, reservations and scripted counts are distinct sources. |
| Model and tool calls | Sum of respective requests / N, counting attempted calls. Workflow fixture counts are recorded separately from actual billed tokens. |
| Estimated USD | For input I, cached reads C, cache writes W and output O, cost = ((I−C−W)rᵢ + Cr꜀ + Wr𝓌 + Orₒ) / 10⁶. Clip cache categories to input. Sum charges by task. No live USD is estimated without applicable rates. |
| Cost per task and per success | Σ estimated USD / N and Σ estimated USD / Σ successes. Include unsuccessful tasks in spend. No success means undefined. |
| Latency | Median of elapsed milliseconds and sorted element at one-based rank ceil(0.95 N). Workflow timing spans evaluator session through completion. Local inference includes retrieval and generation, excludes model loading and grading. Retrieval averages 25 warm queries per task. |
| Memory | Mean task peak of tracemalloc bytes for one separate warm query, excluding indexing, native SQLite allocations and model memory. |

For a binary success fraction p, the Wilson endpoints are (p + z²/(2N) ± z√(p(1−p)/N + z²/(4N²))) / (1+z²/N), z = 1.96. Paired comparisons join task IDs in SQLite, reject unequal sets, then resample N paired differences with replacement 10,000 times using seed 7319. Report the 250th and 9,750th ordered means. These intervals describe the selected examples. Repeated templates, constructed faults, single decoding trials and shared CPU load preclude broad inferential claims.

## Two additional controlled experiments

```bash
python -m evaluation schedules --out runs/schedules
python -m evaluation live --split dev --limit 10 --weights ../qwen.gguf --structure --out runs/schema
```

The schedules runner constructs table contracts from the four held-out register and annex pairs. A separate evaluator instantiates nine CSV variants from each key. Correct and reordered pass. Missing, duplicate, wrong-unit, short, excessive, fractional and unexpected-tag variants fail. The candidate checker validates tags and positive quantities. This isolates the added contract under a known incomplete checker. The 36 observations share four parent tasks.

The structure experiment compares graph context against the identical context with llama.cpp grammar sampling. It uses one CPU thread in both arms, rotating order, one development example per category and the same token budget. The grammar constrains field order, primitive shapes and a restricted string alphabet. It contains no expected values, IDs or document selection rules. Parsed rate = nonempty JSON object responses / attempts. A syntactically valid object can still be unsupported. This is a separate exploratory run motivated by poor formatting during the first experiment. Do not pool its timings or scores with the held-out trials.

## Inspect comparisons and traces

For example, inspect the recorded model and tool events surrounding the failed optimization without dumping prompt contents.

```python
from pathlib import Path
import json

path = Path("evaluation/results/workflow/trials.jsonl")
trial = next(r for r in map(json.loads, path.read_text().splitlines())
             if r["config"] == "proposed" and r["task_id"] == "omission")
for event in trial["events"]:
    print(event["seq"], event["phase"], event["event"], event["status"],
          event.get("tool", ""), event["latency_ms"])
```

The original implementation does not produce the new trace. Its baseline phases, actions and usage come from the test peer. Each run's paired.json collects the output of evaluation.compare for each reference versus the target named in its key. To reproduce one entry, pass the folder and two configuration names in that order. The CLI prints the comparison to stdout. For example, use `python -m evaluation.compare evaluation/results/verification original proposed`.

The [quality folder](../evaluation/results/quality/) contains the unmodified baseline test log, final coverage and lint summaries, the optional playback check and repeat counts. The repeat check joined rows on task ID and variant and compared success, restored/repaired indicators, verdicts, final file text, valid argument counts and tool/model/constraint counts wherever present. Timings and generated IDs vary. Repeats are excluded from the reported sample sizes.
