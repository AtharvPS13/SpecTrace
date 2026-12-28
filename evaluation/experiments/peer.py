"""Subprocess entry point. Only the fixed local script below can drive this test peer."""

from __future__ import annotations
import asyncio
import csv
import io
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

# Use one harness version per interpreter to avoid sharing imports or globals.
ROOT = Path.cwd()
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
from fixtures import Evaluator, ModelServer, calls as make_calls
from harness.controller import Controller, run_task
from harness.acceptance_runner import Acceptance
from harness.pricing import BudgetEnd
from harness.remote import Remote

SCENARIOS = {
    "omission": ("Cooling loop", "CH-04", "P-401", "V-402", 4, 2),
    "units": ("Hydronic riser", "HY-09", "P-910", "V-912", 6, 3),
    "quantity": ("Booster station", "BS-12", "P-120", "V-122", 8, 5),
    "location": ("Plant room", "PR-08", "P-803", "V-804", 5, 2),
    "checker": ("Return circuit", "RC-22", "P-220", "V-223", 7, 4),
}


def schedule(name):
    title, tag, pump, valve, n, m = SCENARIOS[name]
    header = "tag,quantity,unit,zone\n"
    a = f"{pump},{n},ea,A\n"
    b = f"{valve},{m},ea,B\n"
    good = header + a + b
    faults = {
        "omission": header + a,
        "units": good.replace(",ea,B", ",kg,B"),
        "quantity": header + a + f"{valve},1,ea,B\n",
        "location": good.replace(",ea,B", ",ea,A"),
        "checker": good,
    }
    return title, tag, pump, valve, n, m, good, faults[name], header + a


def audit(pump, valve, check_qty=True, review=False):
    return f"""import csv
def check(files):
    with open(next(iter(files.values()))) as stream:
        rows=list(csv.DictReader(stream))
    ok={{r['tag'] for r in rows}}=={{'{pump}','{valve}'}} and ({not check_qty} or all(int(r['quantity'])>0 for r in rows))
    checks=[dict(id='R',status='PASS' if ok else 'FAIL',evidence=f'Observed {{len(rows)}} rows for the two required tags')]
    if {review}:
        located=any(r['tag']=='{valve}' and r['zone']=='B' for r in rows)
        checks.append(dict(id='review-1',status='PASS' if located else 'FAIL',evidence='Checked zone B on the valve row'))
    return dict(checks=checks,objective=dict(name='installed count',direction='min',unit='ea',value=sum(int(r['quantity']) for r in rows)))
"""


async def trial(name, config):
    title, tag, pump, valve, n, m, good, draft, proposal = schedule(name)
    with tempfile.TemporaryDirectory() as temp:
        ev = Evaluator(Path(temp))
        out = str(ev.work / "schedule.csv")
        spec = f"{tag} issue C. Include {pump} in zone A and {valve} in zone B. Refer to annex for minimum quantities. Minimize total count in ea."
        annex = f"Count schedule. Minimum {n} ea of {pump}, {m} ea of {valve}. Use whole units."
        (ev.work / "01-register.txt").write_text(spec)
        (ev.work / "02-annex.txt").write_text(annex)
        contract = {
            "id": "S",
            "path": out,
            "description": "Equipment schedule",
            "id_field": "tag",
            "columns": ["tag", "quantity", "unit", "zone"],
            "sum_column": "quantity",
        }
        requirement = dict(
            id="R",
            source="D0001",
            description=spec + " " + annex,
            locator="issue C",
            scope=tag,
            severity="hard_candidate",
        )

        def ledger(kind, record):
            return ("ledger_update", dict(kind=kind, record=record))

        def write(text):
            return ("write_file", dict(path=out, text=text))

        def checker(**kw):
            return (
                "write_file",
                dict(path=str(ev.scratch / "audit.py"), text=audit(pump, valve, **kw)),
            )

        finish = ("declare_phase_complete", dict(summary="Schedule staged."))
        ledgers = [
            ledger(
                "sources",
                dict(
                    id="D0001",
                    status="governing",
                    revision="C",
                    edges=[dict(target="D0002", relation="requires", scope=tag)],
                ),
            ),
            ledger("sources", dict(id="D0002", status="governing", revision="C")),
            ledger("deliverables", contract),
            ledger("requirements", requirement),
        ]
        for item, amount in [(pump, n), (valve, m)]:
            ledgers.append(
                ledger(
                    "entities",
                    dict(
                        id=item,
                        description="Required equipment",
                        source="D0002",
                        deliverable=out,
                        fields={
                            "quantity": {"min": amount, "integer": True},
                            "unit": "ea",
                        },
                    ),
                )
            )
        search = ("evidence_search", dict(query=tag))
        actions = []

        def calls(*items):
            actions.extend(item[0] for item in items)
            return make_calls(*items)

        def script(request, i):
            seed = json.loads(request["messages"][2]["content"])
            if "exported_outputs" in seed:
                finding = dict(
                    source="Register C",
                    entity=valve,
                    observed="zone A",
                    required="zone B",
                    repair="Move valve to B",
                )
                if name == "location" and f"{valve},{m},ea,A" in Path(out).read_text():
                    return {
                        "content": json.dumps(dict(status="FAIL", findings=[finding]))
                    }
                return {
                    "content": json.dumps(
                        dict(
                            status="PASS",
                            findings=[],
                            evidence=[
                                dict(
                                    source="Register C",
                                    entity=valve,
                                    observed="listed",
                                    required="listed",
                                )
                            ],
                        )
                    )
                }
            phase = seed["phase"]
            if phase == "extract":
                if config == "no_search":
                    return calls(*ledgers, finish)
                return calls(*ledgers, search, finish)
            if phase == "solve":
                return calls(write(draft), checker(check_qty=name != "checker"), finish)
            if phase == "repair" and seed["auditor_findings"]:
                return calls(
                    write(good),
                    checker(review=True),
                    ledger(
                        "decisions",
                        dict(
                            id="review-1",
                            locator="issue C",
                            source="D0001",
                            description="Restored zone B",
                        ),
                    ),
                    finish,
                )
            if phase == "repair":
                return calls(write(good), checker(), finish)
            if phase == "optimize":
                return calls(write(proposal), finish)
            raise AssertionError(phase)

        def remote(session):
            return Remote(session, str(ev.scratch))

        orig_worker = Controller.worker
        orig_stage = Acceptance.stage
        orig_restore = Acceptance.restore
        orig_run = Acceptance.run
        orig_dispatch = Controller.dispatch
        checks = []
        saved = []
        successful = []

        async def dispatch(self, name, args):
            result, image = await orig_dispatch(self, name, args)
            if (
                not result.get("isError")
                and not result.get("exit_code")
                and not result.get("timed_out")
            ):
                successful.append(name)
            return result, image

        async def worker(self, phase, *args):
            if config == "no_repair" and phase == "repair":
                raise BudgetEnd("repair disabled for experiment")
            return await orig_worker(self, phase, *args)

        async def stage(self, review_repair=False):
            if not review_repair:
                saved.append(Path(out).read_bytes())
            await orig_stage(self, review_repair)
            if config == "no_rollback" and not review_repair:
                self.mapping = {key: key for key in self.mapping}

        async def restore(self):
            if config != "no_rollback":
                await orig_restore(self)

        async def verify(self, *args, **kwargs):
            report = await orig_run(self, *args, **kwargs)
            if args and args[0] == "promote":
                checks.append(
                    dict(
                        verdict=report["verdict"],
                        reason=report.get("reason", ""),
                        probes=report.get("mutations", []),
                        accepted="manifest" in report,
                    )
                )
            return report

        async def tools_only(session):
            c = Controller(session, ev.state)
            try:
                await c.remote.setup()
                await c.e.initialize()
                await c.worker("extract", "Register", 2)
                await c.worker("solve", "Prepare schedule", 2)
                return "Unverified"
            finally:
                c.e.db.close()
                await c.model.client.close()

        flags = {
            "ENABLE_FRESH_AUDIT": str(config != "no_review"),
            "ENABLE_MUTATION_AUDIT": str(config != "no_mutation"),
            "ADAPTIVE_EFFORT": str(config != "no_adaptive"),
            "PRIMARY_EFFORT": "high",
            "TASK_BUDGET_USD": "9.50",
            "ENABLE_AUTHORITY_LEDGER": "true",
            "MAX_OUTPUT_TOKENS": "32000",
            "PRICE_TABLE_JSON": "{}",
        }
        with (
            ModelServer(script) as model,
            patch.dict(os.environ, flags),
            patch("harness.controller.Remote", remote),
            patch.object(Controller, "worker", worker),
            patch.object(Controller, "dispatch", dispatch),
            patch.object(Acceptance, "stage", stage),
            patch.object(Acceptance, "run", verify),
            patch.object(Acceptance, "restore", restore),
        ):
            start = time.perf_counter()
            result = await ev.run(
                tools_only if config == "tools" else run_task,
                instruction="Build the equipment schedule under register C, meeting all minimums. Minimize installed count.",
            )
            ms = 1000 * (time.perf_counter() - start)
        if result["type"] != "done":
            raise RuntimeError(result["type"])
        events = []
        for frame in ev.frames:
            if frame["type"] == "log":
                events.extend(json.loads(frame["text"]).get("trace", []))
        phases = [
            json.loads(req["messages"][2]["content"]).get("phase", "review")
            for req in model.requests
        ]
        final = Path(out).read_text()
        # Independent, order-insensitive final state grading with no verifier feedback.
        rows = list(csv.DictReader(io.StringIO(final)))
        constraints = [
            len(rows) == 2 and {r["tag"] for r in rows} == {pump, valve},
            all(r["unit"] == "ea" for r in rows),
            all(int(r["quantity"]) >= {pump: n, valve: m}[r["tag"]] for r in rows),
            all(r["zone"] == {pump: "A", valve: "B"}[r["tag"]] for r in rows),
            sum(int(r["quantity"]) for r in rows) == n + m,
        ]
        usage = [f for f in ev.frames if f["type"] == "usage"]
        # Each phase here uses one scripted batch. Count the calls actually returned.
        tools = len(actions)
        if len(successful) != tools:
            raise RuntimeError("A controlled tool call did not complete")
        for event in events:
            if event.get("event") == "model":
                event["usage"]["source"] = "fixture"
            if config == "no_rollback" and event.get("event") in {"rollback", "restore"}:
                event["status"] = "disabled by experiment"
        repair = "repair" in phases
        rollback = "optimize" in phases and not checks[-1]["accepted"]
        return dict(
            task_id=name,
            config=config,
            model="scripted-neon-interface",
            success=all(constraints),
            constraints_met=sum(constraints),
            constraints=len(constraints),
            usage_source="fixture",
            model_calls=len(model.requests),
            tool_calls=tools,
            valid_args=len(successful),
            executed=len(successful),
            latency_ms=ms,
            phases=phases,
            repairs=int(repair),
            repaired=int(repair and any(c["accepted"] for c in checks[1:])),
            rollbacks=int(rollback),
            restored=int(rollback and Path(out).read_bytes() == saved[-1]),
            fixture_input=sum(f["input_tokens"] for f in usage),
            fixture_output=sum(f["output_tokens"] for f in usage),
            fixture_usd=sum(
                (
                    (f["input_tokens"] - f["cache_read_tokens"]) * 3
                    + f["cache_read_tokens"] * 0.15
                    + f["output_tokens"] * 15
                )
                / 1e6
                for f in usage
            ),
            events=events,
            checks=checks,
            title=title,
            tag=tag,
            spec=spec,
            annex=annex,
            draft=draft,
            proposal=proposal,
            final=final,
            actions=actions,
            corrected=good if repair else None,
        )


if __name__ == "__main__":
    for config in sys.argv[1:]:
        for scenario in SCENARIOS:
            print(json.dumps(asyncio.run(trial(scenario, config))), flush=True)
