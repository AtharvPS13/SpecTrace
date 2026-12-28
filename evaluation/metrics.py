"""Pure scoring functions. Empty denominators remain missing."""

import math
import statistics
from typing import Any


def ratio(n: float, d: int) -> float | None:
    return n / d if d else None


def wilson(successes: int, n: int) -> tuple[float, float] | None:
    if not n:
        return None
    z = 1.95996398454
    p = successes / n
    center = p + z * z / (2 * n)
    width = z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n)
    return max(0.0, (center - width) / (1 + z * z / n)), min(
        1.0, (center + width) / (1 + z * z / n)
    )


def rank_metrics(hits: list[str], relevant: list[str], k: int = 3) -> dict:
    if k < 1 or not relevant:
        raise ValueError("Positive k and nonempty relevance set required")
    ranked = list(dict.fromkeys(hits))
    count = len(set(ranked[:k]) & set(relevant))
    return {
        "precision": count / k,
        "recall": count / len(set(relevant)),
        "rr": next((1 / i for i, d in enumerate(ranked, 1) if d in relevant), 0.0),
    }


def match(value: Any, expected: Any) -> bool:
    if isinstance(expected, dict):
        return (
            isinstance(value, dict)
            and value.keys() == expected.keys()
            and all(match(value[k], v) for k, v in expected.items())
        )
    if type(expected) in (float, int):
        return type(value) in (float, int) and value == expected
    return value == expected


def grade(reply: dict, key: dict) -> dict:
    refs = reply.get("citations", [])
    well_formed = isinstance(refs, list) and all(isinstance(r, str) for r in refs)
    citations = set(refs) if well_formed else set()
    gold = set(key["relevant"])
    correct = match(reply.get("value"), key["value"])
    checks = [
        correct,
        reply.get("unit") == key["unit"],
        well_formed and citations == gold,
    ]
    return dict(
        success=all(checks),
        answer_correct=correct,
        constraints_met=sum(checks),
        constraints=3,
        citations=len(citations),
        correct_citations=len(citations & gold),
        claims=int(reply.get("value") not in (None, "UNKNOWN")),
        unsupported=int(
            reply.get("value") not in (None, "UNKNOWN") and not all(checks)
        ),
    )


def summarize(rows: list[dict]) -> dict:
    n = len(rows)
    if n == 0:
        raise ValueError("No tasks to summarize")

    def total(key):
        return sum(r.get(key, 0) for r in rows)

    def avg(key):
        values = [r[key] for r in rows if r.get(key) is not None]
        return statistics.mean(values) if values else None

    times = sorted(r["latency_ms"] for r in rows)
    ok = total("success")
    cost = (
        avg("estimated_usd")
        if all(r.get("estimated_usd") is not None for r in rows)
        else None
    )
    return dict(
        n=n,
        passed=ok,
        success_rate=ok / n,
        wilson95=wilson(ok, n),
        answer_rate=avg("answer_correct"),
        parsed_rate=avg("parsed"),
        constraint_rate=ratio(total("constraints_met"), total("constraints")),
        citation_correctness=ratio(total("correct_citations"), total("citations")),
        unsupported_claim_rate=ratio(total("unsupported"), total("claims")),
        selection_accuracy=ratio(total("selected"), total("decisions")),
        argument_validity=ratio(total("valid_args"), total("tool_calls"))
        if all("valid_args" in r for r in rows)
        else None,
        execution_success=ratio(total("executed"), total("valid_args")),
        repair_rate=ratio(total("repaired"), total("repairs")),
        rollback_rate=ratio(total("restored"), total("rollbacks")),
        false_acceptance=ratio(total("false_accepts"), total("invalid")),
        false_rejection=ratio(total("false_rejects"), total("valid")),
        precision_at_3=avg("precision"),
        recall_at_3=avg("recall"),
        mrr=avg("rr"),
        avg_input=avg("input_tokens"),
        avg_output=avg("output_tokens"),
        avg_model_calls=avg("model_calls"),
        avg_tool_calls=avg("tool_calls"),
        cost_per_task=cost,
        cost_per_success=ratio(cost * n, ok) if cost is not None else None,
        median_ms=statistics.median(times),
        p95_ms=times[math.ceil(0.95 * n) - 1],
        avg_peak_python_bytes=avg("peak_python_bytes"),
    )
