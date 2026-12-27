"""Known good and bad serialized schedules. The candidate checker intentionally has blind spots."""

from __future__ import annotations

import importlib.util
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

from harness import task_audit
from evaluation.report import export, load

BASE = "dce1dec042cb3bb257c14f901a722c5ec8a11528"
ROOT = Path(__file__).resolve().parents[2]
CHECKER = """import csv
def check(files):
    with open(next(iter(files.values()))) as stream:
        rows=list(csv.DictReader(stream))
    ok={r['tag'] for r in rows}=={'P','V'} and all(float(r['quantity'])>0 for r in rows)
    return {'checks':[dict(id='R',status='PASS' if ok else 'FAIL',evidence=f'Inspected {len(rows)} tags and positive counts')]}
"""
CONTRACT = dict(
    id_field="tag",
    columns=["tag", "quantity", "unit"],
    expected_ids=["P", "V"],
    row_rules={
        "P": {"unit": "ea", "quantity": {"min": 2, "max": 4, "integer": True}},
        "V": {"unit": "ea", "quantity": {"min": 1, "max": 1}},
    },
)


def cases():
    # Independent test specification: 2..4 whole pumps, exactly one valve, counts in ea.
    for n in [2, 3, 4]:
        for rev in [False, True]:
            rows = [f"P,{n},ea", "V,1,ea"]
            yield (
                f"valid-{n}-{rev}",
                "PASS",
                "tag,quantity,unit\n" + "\n".join(rows[::-1] if rev else rows) + "\n",
                CHECKER,
            )
    for name, body in [
        ("under", "P,1,ea\nV,1,ea"),
        ("over", "P,5,ea\nV,1,ea"),
        ("units", "P,2,kg\nV,1,ea"),
        ("fraction", "P,2.5,ea\nV,1,ea"),
        ("duplicate", "P,3,ea\nP,2,ea\nV,1,ea"),
        ("missing", "P,2,ea"),
        ("extra", "P,2,ea\nV,1,ea\nF,1,ea"),
        ("nan", "P,NaN,ea\nV,1,ea"),
        ("wrong valve", "P,2,ea\nV,2,ea"),
        ("blank", "P,,ea\nV,1,ea"),
        ("ragged", "P,2,ea\nV,1"),
    ]:
        yield name, "FAIL", "tag,quantity,unit\n" + body + "\n", CHECKER
    yield "missing column", "FAIL", "tag,quantity\nP,2\nV,1\n", CHECKER
    yield "truncated", "FAIL", "", CHECKER
    good = "tag,quantity,unit\nP,2,ea\nV,1,ea\n"
    yield "checker exception", "UNKNOWN", good, "def check(files): raise ValueError()"
    yield (
        "unresolved",
        "UNKNOWN",
        good,
        CHECKER.replace("'PASS' if ok", "'UNKNOWN' if ok"),
    )
    yield "duplicate evidence", "UNKNOWN", good, CHECKER.replace(")]}", ")]*2}")
    yield (
        "mutant inconclusive",
        "UNKNOWN",
        good,
        CHECKER.replace("else 'FAIL'", "else 'UNKNOWN'"),
    )
    yield (
        "row-only checker",
        "FAIL",
        good,
        CHECKER.replace("and all(float(r['quantity'])>0 for r in rows)", ""),
    )
    yield (
        "constant checker",
        "FAIL",
        good,
        CHECKER.replace("'PASS' if ok", "'PASS' if True"),
    )


def original(folder):
    """Load the historical source without changing the working tree."""
    for name in ("task_audit.py", "write_policy.py"):
        data = subprocess.check_output(
            ["git", "show", f"{BASE}:harness/{name}"], cwd=ROOT
        )
        (folder / name).write_bytes(data)
    spec = importlib.util.spec_from_file_location(
        "historical_audit", folder / "task_audit.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def schedule_cases():
    """Build checker contracts from public annexes. The independent key produces test files only."""
    labels = {x["id"]: x for x in load("heldout", "labels")}
    for task in load("heldout", "inputs"):
        if task["category"] != "schedule":
            continue
        register = next(
            d
            for d in task["docs"]
            if task["query"] in d["title"] and d["status"] == "governing"
        )
        target = next(
            e["target"] for e in register["edges"] if e["relation"] == "requires"
        )
        annex = next(d for d in task["docs"] if d["id"] == target)
        expected = register["fields"]["base"] | annex["fields"]["mandatory_options"]
        contract = dict(
            id_field="tag",
            columns=["tag", "quantity", "unit"],
            expected_ids=sorted(expected),
            row_rules={
                k: {"quantity": {"min": v, "max": v, "integer": True}, "unit": "ea"}
                for k, v in expected.items()
            },
        )
        checker = CHECKER.replace("{'P','V'}", "set(" + repr(sorted(expected)) + ")")
        items = list(labels[task["id"]]["value"].items())
        header = "tag,quantity,unit\n"
        rows = [f"{k},{n},ea\n" for k, n in items]
        tag, n = items[0]
        for case, body in {
            "correct": rows,
            "reordered": rows[::-1],
            "absent": rows[1:],
            "duplicate": rows + rows[:1],
            "unit": [f"{tag},{n},kg\n", *rows[1:]],
            "short": [f"{tag},{n - 1},ea\n", *rows[1:]],
            "over": [f"{tag},{n + 2},ea\n", *rows[1:]],
            "fraction": [f"{tag},{n}.5,ea\n", *rows[1:]],
            "unknown-tag": [*rows, "EXTRA,1,ea\n"],
        }.items():
            label = "PASS" if case in ("correct", "reordered") else "FAIL"
            yield (
                task["id"] + "-" + case,
                label,
                header + "".join(body),
                checker,
                contract,
            )


def run(out, include_original=True, schedules=False):
    rows = []
    uid = uuid.uuid4().hex
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "work").mkdir()
        path = root / "schedule.csv"
        configs = [("proposed", task_audit), ("no_mutation", task_audit)]
        if include_original:
            configs.insert(0, ("original", original(root)))
        fixtures = (
            schedule_cases() if schedules else ((*case, CONTRACT) for case in cases())
        )
        for name, expected, text, checker, contract in fixtures:
            path.write_text(text)
            (root / "audit.py").write_text(checker)
            for config, module in configs:
                start = time.perf_counter()
                result = module.operate(
                    root,
                    dict(
                        action="check",
                        files={str(path): contract},
                        required=["R"],
                        timeout=5,
                        mutate=config != "no_mutation",
                    ),
                )
                verdict = result["verdict"]
                rows.append(
                    dict(
                        run_id=uid,
                        task_id=name,
                        config=config,
                        expected=expected,
                        verdict=verdict,
                        latency_ms=1000 * (time.perf_counter() - start),
                        success=expected == verdict,
                        invalid=int(expected == "FAIL"),
                        valid=int(expected == "PASS"),
                        false_accepts=int(expected == "FAIL" and verdict == "PASS"),
                        false_rejects=int(expected == "PASS" and verdict != "PASS"),
                        model_calls=0,
                        tool_calls=0,
                        mutations=result.get("mutations", []),
                    )
                )
    export(
        out,
        rows,
        dict(
            mode="Deterministic acceptance tests",
            run_id=uid,
            reference=BASE,
            description="Nine fixed output variants per held-out schedule. The candidate checker sees only tags and positive counts. Contract extracted from supplied fields."
            if schedules
            else "Exact tri-state agreement on serialized file and checker pairs, including deliberately faulty validation scripts. No model calls.",
        ),
    )
