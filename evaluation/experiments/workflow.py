"""Run an unchanged historical checkout and the working harness on identical scripted schedules."""

import json
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path
from .verification import ROOT, BASE
from evaluation.report import export

PEER = Path(__file__).with_name("peer.py").resolve()


def replay(root, configs):
    output = subprocess.check_output(
        [sys.executable, str(PEER), *configs], cwd=root, text=True
    )
    return [json.loads(line) for line in output.splitlines()]


def run(out, include_original=True):
    rows = []
    uid = uuid.uuid4().hex
    if include_original:
        with tempfile.TemporaryDirectory() as tmp:
            archive = subprocess.check_output(["git", "archive", BASE], cwd=ROOT)
            subprocess.run(["tar", "-xf", "-", "-C", tmp], input=archive, check=True)
            rows += replay(tmp, ["original"])
    rows += replay(
        ROOT,
        [
            "tools",
            "proposed",
            "no_review",
            "no_mutation",
            "no_repair",
            "no_rollback",
            "no_adaptive",
            "no_search",
        ],
    )
    for r in rows:
        r["run_id"] = uid
    export(
        out,
        rows,
        dict(
            mode="Scripted end-to-end workflow",
            reference=BASE,
            run_id=uid,
            description="Loopback protocol and real temporary CSV files. Identical scripted policy. Token counts and price arithmetic are fixture data only.",
        ),
    )
