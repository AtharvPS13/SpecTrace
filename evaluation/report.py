"""Write machine-readable trials plus flat summaries for inspection."""

import csv
import json
import platform
import sqlite3
from pathlib import Path
from collections import defaultdict
from .metrics import summarize

DATA = Path(__file__).parent / "datasets" / "v1"


def load(split, kind):
    if split not in {"dev", "heldout"} or kind not in {"inputs", "labels"}:
        raise ValueError("unknown partition")
    return [
        json.loads(line)
        for line in (DATA / f"{split}.{kind}.jsonl").read_text().splitlines()
    ]


def export(root, rows, metadata):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    groups = defaultdict(list)
    with (root / "trials.jsonl").open("w") as output:
        for row in rows:
            output.write(json.dumps(row, allow_nan=False) + "\n")
            groups[row["config"]].append(row)
    summaries = [{"config": key, **summarize(group)} for key, group in groups.items()]
    if not summaries:
        raise ValueError("no measurements")
    (root / "run.json").write_text(
        json.dumps(
            dict(
                metadata,
                python=platform.python_version(),
                sqlite=sqlite3.sqlite_version,
                dataset="v1",
                results=summaries,
            ),
            indent=2,
            allow_nan=False,
        )
        + "\n"
    )
    for filename, records in [("summary", summaries), ("trials", rows)]:
        with (root / f"{filename}.csv").open("w", newline="") as f:
            writer = csv.DictWriter(
                f,
                sorted(
                    {
                        k
                        for r in records
                        for k in r
                        if not isinstance(r[k], (list, dict))
                    }
                ),
                extrasaction="ignore",
                lineterminator="\n",
            )
            writer.writeheader()
            writer.writerows(records)
    cols = [k for k in summaries[0] if any(r[k] is not None for r in summaries)]

    def fmt(x):
        if x is None:
            return "—"
        if isinstance(x, tuple):
            return "–".join(f"{v:.3f}" for v in x)
        if isinstance(x, float):
            return f"{x:.5g}"
        return str(x)

    lines = [
        "# " + metadata["mode"],
        "",
        metadata["description"],
        "",
        "Missing measurements appear as —. Intervals are descriptive.",
        "",
        "| Measure | " + " | ".join(groups) + " |",
        "| --- |" + " ---: |" * len(groups),
    ]
    for k in cols[1:]:
        lines.append("| " + k + " | " + " | ".join(fmt(r[k]) for r in summaries) + " |")
    (root / "report.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
