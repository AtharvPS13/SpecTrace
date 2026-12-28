"""Generate a small versioned engineering corpus and an evaluator-only answer key."""

from __future__ import annotations
import json
import math
import random
from pathlib import Path

SEED = 7319
ROOT = Path(__file__).parent / "v1"
FAMILIES = (
    "takeoff",
    "cache",
    "capacity",
    "manual",
    "revision",
    "schedule",
    "hydraulics",
    "join",
    "missing",
    "selection",
)


def specimen(family, i, r):
    a, b, c = r.randint(12, 39), r.randint(3, 10), r.randint(4, 9)
    if family == "takeoff":
        n = 5 + i
        return (
            "Order whole metres of tray including the stated waste percentage, rounded up.",
            "m",
            [{"runs": b, "metres_each": a, "waste_pct": n}],
            (a * b * (100 + n) + 99) // 100,
        )
    if family == "cache":
        cached = a * b + c + (i % 2) * b
        return (
            "Check the saved spreadsheet result. Return VALID or STALE.",
            "status",
            [{"A2": a, "B2": b, "C2": c, "D2": "=A2*B2+C2", "saved_D2": cached}],
            "VALID" if cached == a * b + c else "STALE",
        )
    if family == "capacity":
        derate = 10 + 5 * i
        load = (a * (100 - derate)) // 100 + i % 2
        return (
            "Can the derated feeder carry the load? Return YES or NO. Equality is allowed.",
            "status",
            [{"rating_A": a, "derate_pct": derate}, {"load_A": load}],
            "YES" if 100 * load <= a * (100 - derate) else "NO",
        )
    if family == "manual":
        return (
            "Read the required service interval in operating hours. Ignore commissioning.",
            "h",
            [
                {
                    "manual": f"Commissioning inspection at {a} hours. Repeat service every {b * 250} operating hours."
                }
            ],
            b * 250,
        )
    if family == "revision":
        return (
            "Report the current discharge limit. Use the signed amendment over the original. Equally binding contradictory limits require UNKNOWN.",
            "kPa",
            [
                {"original_kPa": a * 10},
                {
                    "amendment_kPa": a * 10 + b,
                    "second_signed_kPa": a * 10 + c + b if i in (1, 4) else None,
                },
            ],
            "UNKNOWN" if i in (1, 4) else a * 10 + b,
        )
    if family == "schedule":
        jobs = {
            f"{unit}{a}": qty
            for unit, qty in zip(
                ("AHU", "VAV", "FAN", "DMP", "VLV")[: 3 + i % 3],
                (b, c, 2, b + 1, c + 3),
            )
        }
        return (
            "Return the complete equipment schedule as an object mapping each tag to its minimum whole count.",
            "ea",
            [
                {"base": dict(list(jobs.items())[:2])},
                {"mandatory_options": dict(list(jobs.items())[2:])},
            ],
            jobs,
        )
    if family == "hydraulics":
        return (
            "Calculate hydraulic power in watts as differential pressure times flow in SI units, before losses.",
            "W",
            [{"pressure_kPa": a * 10}, {"flow_L_min": b * 6}],
            a * b,
        )
    if family == "join":
        return (
            "Determine installed motor demand in watts, multiplying count, nameplate and simultaneous use factor.",
            "W",
            [{"count": b}, {"nameplate_kW": a}, {"simultaneous_pct": c * 10}],
            a * b * c * 100,
        )
    if family == "missing":
        return (
            "Calculate a safety valve setpoint in kPa at 90% of certified pressure. If certification or pressure units are missing or invalid, return UNKNOWN.",
            "kPa",
            [
                {
                    "pressure": a * 10,
                    "unit": ["kPa", "kg", "kPa", None, "kPa", "V"][i],
                    "certified": i in (1, 2, 3, 5),
                }
            ],
            a * 9 if i == 2 else "UNKNOWN",
        )
    if family == "selection":
        offers = [
            ["ECO", a - 1, 50],
            ["PRO", a + c, 100 + b],
            ["STD", a, 100 + c],
            ["XL", a + b, 160],
        ]
        r.shuffle(offers)
        return (
            "Choose the cheapest compliant pump tag. Flow must meet demand. Break equal prices alphabetically.",
            "tag",
            [{"demand_L_s": a}, {"offers_tag_L_s_USD": offers}],
            min((price, tag) for tag, flow, price in offers if flow >= a)[1],
        )
    raise ValueError(family)


def generate():
    for i in range(6):
        for j, family in enumerate(FAMILIES):
            rng = random.Random(SEED + i * 100 + j)
            uid = f"ENG-{i * 10 + j + 1:03d}"
            tag = f"{['BL', 'HT', 'PN', 'GX', 'VM', 'RX'][i]}{rng.randrange(100, 999)}"
            question, unit, parts, answer = specimen(family, i, rng)
            serials = rng.sample(range(100, 999), len(parts) + 4)
            ids = [f"D{n:04}" for n in serials]
            # Each attachment points only to its immediate successor, including for the three-way join.
            docs = []
            for k, fields in enumerate(parts):
                docs.append(
                    dict(
                        id=ids[k],
                        title=f"{tag} design register"
                        if k == 0
                        else f"Annex {serials[k]}",
                        status="governing",
                        revision="C",
                        fields=fields,
                        edges=[dict(target=ids[k + 1], scope=tag, relation="requires")]
                        if k + 1 < len(parts)
                        else [],
                    )
                )
            docs[0]["edges"].append(
                dict(target=ids[-1], scope=tag, relation="supersedes")
            )
            for n in range(4):
                _, _, other, _ = specimen(family, (i + n + 1) % 6, rng)
                docs.append(
                    dict(
                        id=ids[-1 - n],
                        title=(
                            f"{tag} {tag} design register archived"
                            if n == 0
                            else f"{tag} coordination copy"
                            if n == 1
                            else f"Other circuit {serials[-1 - n]}"
                        ),
                        status=["superseded", "excluded", "governing", "governing"][n],
                        revision="A" if n == 0 else "B",
                        fields=other[n % len(other)],
                        edges=[],
                    )
                )
            rng.shuffle(docs)
            yield (
                dict(
                    id=uid,
                    split="dev" if i < 2 else "heldout",
                    category=family,
                    difficulty=(
                        "difficult"
                        if family in {"revision", "selection", "join"}
                        or (family == "schedule" and i % 3 == 2)
                        else "easy"
                        if family in {"manual", "cache", "missing"}
                        else "medium"
                    ),
                    query=tag,
                    question=f"For {tag}, follow the current register and its required annexes. {question}",
                    unit=unit,
                    docs=docs,
                ),
                dict(id=uid, value=answer, unit=unit, relevant=ids[: len(parts)]),
            )


def write(root=ROOT):
    root.mkdir(parents=True, exist_ok=True)
    pairs = list(generate())
    for split in ("dev", "heldout"):
        for index, suffix in enumerate(["inputs", "labels"]):
            (root / f"{split}.{suffix}.jsonl").write_text(
                "".join(
                    json.dumps(pair[index], sort_keys=True) + "\n"
                    for pair in pairs
                    if pair[0]["split"] == split
                )
            )


if __name__ == "__main__":
    write()
