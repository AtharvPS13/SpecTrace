"""Compare reports and paired outcomes by task ID, without combining inference modes."""

import argparse
import json
import random
import sqlite3
from pathlib import Path


def paired(directory: Path, baseline: str, candidate: str):
    db = sqlite3.connect(":memory:")
    try:
        db.execute(
            "create table trials(task text, variant text, passed int, elapsed real, primary key(task,variant))"
        )
        rows = [
            json.loads(line)
            for line in (directory / "trials.jsonl").read_text().splitlines()
        ]
        if len({r["run_id"] for r in rows}) != 1:
            raise ValueError("cannot pool different runs")
        db.executemany(
            "insert into trials values(?,?,?,?)",
            [(r["task_id"], r["config"], r["success"], r["latency_ms"]) for r in rows],
        )
        pairs = db.execute(
            """select b.passed-a.passed, b.elapsed-a.elapsed from trials a
                         join trials b using(task) where a.variant=? and b.variant=? order by a.task""",
            (baseline, candidate),
        ).fetchall()
        n = len(pairs)
        if (
            not n
            or db.execute(
                "select count(*) from trials where variant in (?,?)",
                (baseline, candidate),
            ).fetchone()[0]
            != 2 * n
        ):
            raise ValueError("require two distinct variants with identical task IDs")
        diffs = [item[0] for item in pairs]
        rng = random.Random(7319)
        bootstrap = sorted(sum(rng.choices(diffs, k=n)) / n for _ in range(10000))
        return dict(
            n=n,
            wins=diffs.count(1),
            losses=diffs.count(-1),
            ties=diffs.count(0),
            delta=sum(diffs) / n,
            bootstrap95=[bootstrap[249], bootstrap[9749]],
            mean_latency_delta_ms=sum(p[1] for p in pairs) / n,
        )
    finally:
        db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("baseline")
    parser.add_argument("candidate")
    args = parser.parse_args()
    print(json.dumps(paired(args.directory, args.baseline, args.candidate), indent=2))
