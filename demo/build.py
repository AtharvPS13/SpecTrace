"""Pack only the fixed synthetic workflow fixtures. The resulting page needs no server."""

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def build(results: Path, output: Path):
    rows = [json.loads(line) for line in results.read_text().splitlines()]
    cases = {}
    for row in rows:
        if row["config"] in {"proposed", "original", "tools"}:
            cases.setdefault(row["task_id"], {})[row["config"]] = row
    if not cases or any("proposed" not in r for r in cases.values()):
        raise ValueError("Run the scripted workflow first")
    data = json.dumps(cases, separators=(",", ":"), ensure_ascii=True).replace(
        "<", "\\u003c"
    )
    output.write_text((HERE / "template.html").read_text().replace("/*DATA*/{}", data))


if __name__ == "__main__":
    build(HERE.parent / "evaluation/results/workflow/trials.jsonl", HERE / "index.html")
