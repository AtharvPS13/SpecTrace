"""A scripted client for the evidence tool. No label access during inference."""

from __future__ import annotations
import math
import re
import time
import uuid
from decimal import Decimal
import jsonschema
from harness.tools import validate
from .retrieval import index
from .report import export, load
from .metrics import grade, rank_metrics


def compute(family, f):
    """Scripted candidate uses public document fields, independent of generator formulas."""
    if family == "takeoff":
        return math.ceil(
            f["runs"] * f["metres_each"] * (1 + Decimal(f["waste_pct"]) / 100)
        )
    if family == "cache":
        return "STALE" if f["saved_D2"] - f["C2"] != f["B2"] * f["A2"] else "VALID"
    if family == "capacity":
        spare = f["rating_A"] - f["load_A"]
        return "NO" if spare * 100 < f["derate_pct"] * f["rating_A"] else "YES"
    if family == "manual":
        return int(re.search(r"every (\d+)", f["manual"])[1])
    if family == "revision":
        limits = {f["amendment_kPa"], f["second_signed_kPa"]} - {None}
        return limits.pop() if len(limits) == 1 else "UNKNOWN"
    if family == "schedule":
        return f["base"] | f["mandatory_options"]
    if family == "hydraulics":
        return round(f["pressure_kPa"] * 1000 * (f["flow_L_min"] / 60000), 6)
    if family == "join":
        return round(
            f["count"] * f["nameplate_kW"] * 1000 * f["simultaneous_pct"] / 100
        )
    if family == "missing":
        if not f["certified"] or f["unit"] != "kPa":
            return "UNKNOWN"
        return f["pressure"] * 9 / 10
    if family == "selection":
        offers = sorted(f["offers_tag_L_s_USD"], key=lambda o: (o[2], o[0]))
        return next(tag for tag, flow, _ in offers if flow >= f["demand_L_s"])
    raise ValueError(family)


def scripted(task, store, cfg):
    calls = []
    query = task["query"]
    # Fixed malformed and misrouted requests exercise recovery on both splits.
    fault = int(task["id"][-3:]) % 10
    actions = [("evidence_search", dict(query=query, mode=cfg))]
    if fault == 0:
        actions.insert(0, ("evidence_read", dict(id=9999)))
    if fault == 2:
        actions.insert(0, ("evidence_search", dict(cursor=-1)))
    docs = []
    for name, args in actions:
        event = {"tool": name, "valid": False, "success": False}
        calls.append(event)
        try:
            validate(name, args)
            event["valid"] = True
            if name == "evidence_read":
                store.read(**args)
            else:
                docs = list(
                    dict.fromkeys(h["doc"] for h in store.search(**args)["hits"])
                )
            event["success"] = True
        except (jsonschema.ValidationError, ValueError):
            continue
    # Only consume top-three evidence, and only current records.
    found = [
        store.rows["sources"][sid]
        for sid in docs[:3]
        if store.rows["sources"][sid]["status"] == "governing"
    ]
    fields = {key: value for doc in found for key, value in doc["fields"].items()}
    try:
        value = compute(task["category"], fields)
    except KeyError:
        value = "UNKNOWN"
    return (
        dict(unit=task["unit"], value=value, citations=[doc["id"] for doc in found]),
        docs,
        calls,
    )


def run(split, out):
    uid = uuid.uuid4().hex
    rows = []
    keys = {k["id"]: k for k in load(split, "labels")}
    for t in load(split, "inputs"):
        for cfg in ("lexical", "current", "graph"):
            with index(t) as store:
                start = time.perf_counter()
                answer, hits, calls = scripted(t, store, cfg)
                ms = (time.perf_counter() - start) * 1000
            key = keys[t["id"]]
            rows.append(
                dict(
                    run_id=uid,
                    task_id=t["id"],
                    category=t["category"],
                    difficulty=t["difficulty"],
                    config=cfg,
                    model="scripted Python",
                    model_calls=0,
                    tool_calls=len(calls),
                    decisions=len(calls),
                    selected=sum(c["tool"] == "evidence_search" for c in calls),
                    valid_args=sum(c["valid"] for c in calls),
                    executed=sum(c["success"] for c in calls),
                    events=calls,
                    reply=answer,
                    hits=hits,
                    latency_ms=ms,
                    **grade(answer, key),
                    **rank_metrics(hits, key["relevant"]),
                )
            )
    export(
        out,
        rows,
        dict(
            run_id=uid,
            mode="Scripted component evaluation",
            split=split,
            description="Synthetic rule-based answers from tool observations. Includes deliberate invalid calls. No LLM.",
        ),
    )
