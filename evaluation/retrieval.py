"""Source-level comparisons using the deployed Evidence index and real fallback."""

import json
import tempfile
import time
import tracemalloc
import uuid
from contextlib import contextmanager
from pathlib import Path
from harness.evidence_service import Evidence
from harness.search import BM25
from .metrics import rank_metrics
from .report import export, load


@contextmanager
def index(task, bm25=False):
    with tempfile.TemporaryDirectory() as tmp:
        store = Evidence(None, Path(tmp), True)
        try:
            if bm25:
                store.fallback = BM25()
            for doc in task["docs"]:
                store.rows["sources"][doc["id"]] = doc
                store.add(
                    doc["id"],
                    "section 1",
                    doc["title"] + " " + json.dumps(doc["fields"]),
                )
            store.db.commit()
            yield store
        finally:
            store.db.close()


def search(store, query, mode):
    hits = store.search(
        query, mode={"bm25": "lexical", "drop_link": "graph"}.get(mode, mode)
    )["hits"]
    return list(dict.fromkeys(h["doc"] for h in hits))


def run(split, out):
    rows = []
    uid = uuid.uuid4().hex
    keys = {item["id"]: item for item in load(split, "labels")}
    for t in load(split, "inputs"):
        for cfg in ("lexical", "bm25", "current", "graph", "drop_link"):
            with index(t, cfg == "bm25") as store:
                if cfg == "drop_link":
                    # Simulate a missed outgoing edge from the register at extraction.
                    for sid, d in store.rows["sources"].items():
                        if t["query"] in d["title"]:
                            store.rows["sources"][sid] = {
                                **d,
                                "edges": [
                                    e for e in d["edges"] if e["relation"] != "requires"
                                ],
                            }
                search(store, t["query"], cfg)
                start = time.perf_counter_ns()
                for _ in range(25):
                    hits = search(store, t["query"], cfg)
                ms = (time.perf_counter_ns() - start) / 25e6
                tracemalloc.start()
                search(store, t["query"], cfg)
                peak = tracemalloc.get_traced_memory()[1]
                tracemalloc.stop()
                metrics = rank_metrics(hits, keys[t["id"]]["relevant"])
                rows.append(
                    dict(
                        run_id=uid,
                        task_id=t["id"],
                        category=t["category"],
                        config=cfg,
                        hits=hits,
                        latency_ms=ms,
                        peak_python_bytes=peak,
                        success=metrics["recall"] == 1,
                        **metrics,
                    )
                )
    export(
        out,
        rows,
        dict(
            run_id=uid,
            split=split,
            mode="Retrieval only",
            description="Success requires all sources at 3. Warm query mean over 25 calls per task, excluding indexing. Peak is traced Python allocation during a separate query.",
        ),
    )
