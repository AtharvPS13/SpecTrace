"""Regression tests use real local WebSockets and HTTP, with no provider keys."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import jsonschema
import pymupdf
from fixtures import Evaluator, ModelServer, calls, rpc_response

import serve
from harness.acceptance_runner import Acceptance
from harness.controller import Controller
from harness.evidence_service import Evidence
from harness.llm_client import Model
from harness.mcp_gateway import Gateway
from harness.remote import Remote
from harness.tools import TOOLS

SCHEMA = {
    "type": "object",
    "properties": {"id": {"type": "integer"}},
    "required": ["id"],
    "additionalProperties": False,
}
CHECK = """import csv
from pathlib import Path
def check(files):
    with open(next(iter(files.values()))) as f:
        rows=list(csv.DictReader(f))
    ok={r['id'] for r in rows}=={'A','B'} and all(0<float(r['quantity'])<100 for r in rows)
    return {'checks':[{'id':'R1','status':'PASS' if ok else 'FAIL','evidence':f'Observed {len(rows)} rows; instruction requires A and B with positive quantities.'}],'objective':{'name':'quantity','unit':'kg','direction':'min','value':sum(float(r['quantity']) for r in rows)}}
"""


class Integration(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.ev = Evaluator(Path(self.temp.name))

    def remote(self, s):
        return Remote(s, str(self.ev.scratch))

    async def drive(self, handler, **options):
        response = await self.ev.run(handler, **options)
        self.assertEqual(response["type"], "done", response)
        return response["final_message"]

    async def test_smoke_exact_path_and_no_workdir_pollution(self):
        def script(body, n):
            return [
                calls(
                    (
                        "ledger_update",
                        {
                            "kind": "deliverables",
                            "record": {
                                "id": "output",
                                "path": "/app/hello.txt",
                                "description": "Greeting",
                            },
                        },
                    )
                ),
                calls(("write_file", {"path": "/app/hello.txt", "text": "hello\n"})),
                calls(("read_file_range", {"path": "/app/hello.txt"})),
                {"content": "done"},
            ][n - 1]

        with (
            ModelServer(script) as model,
            patch("harness.controller.Remote", self.remote),
        ):
            final = await self.drive(
                serve.solve, logical=True, instruction="Write hello to /app/hello.txt."
            )
        self.assertEqual(final, "done")
        self.assertEqual([p.name for p in self.ev.work.iterdir()], ["hello.txt"])
        self.assertEqual((self.ev.work / "hello.txt").read_text(), "hello\n")
        self.assertEqual(len(model.requests), 4)
        self.assertEqual(sum(f["type"] == "usage" for f in self.ev.frames), 4)
        self.assertTrue(all(r["tools"] == TOOLS for r in model.requests))

    async def test_large_paginated_mcp(self):
        catalog = [
            {
                "name": f"valve_{i}",
                "description": ("schedule equipment " * 190) + str(i),
                "inputSchema": SCHEMA,
            }
            for i in range(180)
        ]
        catalog[-1]["name"] = "witness_calibration"
        self.assertGreater(len(json.dumps(catalog)), 500000)

        def mcp(req, headers):
            method = req["method"]
            if method == "initialize":
                return rpc_response(req, {"protocolVersion": "2025-06-18"})
            self.assertEqual(headers["Mcp-Session-Id"], "session-one")
            self.assertEqual(headers["MCP-Protocol-Version"], "2025-06-18")
            if method == "tools/list":
                return rpc_response(
                    req,
                    {"tools": catalog[90:]}
                    if req["params"].get("cursor")
                    else {"tools": catalog[:90], "nextCursor": "next"},
                    sse=True,
                )
            if method == "tools/call":
                return rpc_response(
                    req,
                    {
                        "content": [
                            {"type": "text", "text": "returned calibration " * 1000}
                        ]
                    },
                )
            return rpc_response(req, {})

        self.ev.mcp = mcp

        async def handler(s):
            g = Gateway(self.remote(s), self.ev.state)
            await g.initialize(s.mcp_servers)
            item = g.search("calibration")["hits"][0]
            self.assertEqual(item["tool_name"], "witness_calibration")
            self.assertEqual(g.schema("lab", item["tool_name"]), SCHEMA)
            with self.assertRaises(jsonschema.ValidationError):
                await g.call("lab", item["tool_name"], {"id": "invalid"})
            result = await g.call("lab", item["tool_name"], {"id": 9})
            self.assertLess(len(result["preview"]), 5000)
            self.assertIn(
                "calibration", g.read(result["result_handle"], 6500, 500)["text"]
            )
            return "MCP completed"

        await self.drive(
            handler, servers=[{"name": "lab", "url": "http://project-app/mcp"}]
        )
        self.assertEqual(
            [r["method"] for r, h in self.ev.mcp_requests],
            [
                "initialize",
                "notifications/initialized",
                "tools/list",
                "tools/list",
                "tools/call",
            ],
        )
        self.assertEqual(len(TOOLS), 13)
        self.assertGreater((self.ev.state / "mcp_catalog.json").stat().st_size, 500000)

    async def test_parallel_gemini_signature_roundtrip(self):
        first = calls(
            ("evidence_search", {"query": "a"}), ("evidence_search", {"query": "b"})
        )
        first["tool_calls"][0]["extra_content"] = {
            "google": {"thought_signature": "signed-first-only"}
        }

        def script(req, n):
            return first if n == 1 else {"content": "complete"}

        async def handler(s):
            model = Model(s)
            try:
                msgs = [
                    {"role": "system", "content": "fixed"},
                    {"role": "user", "content": "find a,b"},
                ]
                reply = await model.turn(
                    msgs, TOOLS, "solve", "high", time.monotonic() + 20
                )
                msgs.append(reply)
                msgs.extend(
                    {"role": "tool", "tool_call_id": c["id"], "content": "empty"}
                    for c in reply["tool_calls"]
                )
                await model.turn(msgs, TOOLS, "solve", "high", time.monotonic() + 20)
                return "ok"
            finally:
                await model.client.close()

        with ModelServer(script) as m:
            await self.drive(handler)
        replay = m.requests[1]["messages"][2]["tool_calls"]
        self.assertEqual(
            replay[0]["extra_content"], first["tool_calls"][0]["extra_content"]
        )
        self.assertNotIn("signature", json.dumps(replay[1]))
        self.assertNotIn("cache_control", json.dumps(m.requests))
        self.assertEqual(m.requests[0]["tools"], m.requests[1]["tools"])

    async def test_claude_cache_and_forbidden_options(self):
        async def handler(s):
            model = Model(s)
            try:
                msg = [
                    {"role": "system", "content": "fixed"},
                    {"role": "user", "content": "instruction"},
                    {"role": "assistant", "content": "prior"},
                    {"role": "user", "content": "newest"},
                ]
                await model.turn(msg, TOOLS, "audit", "high", time.monotonic() + 20)
                self.assertIsInstance(msg[0]["content"], str)
                return "ok"
            finally:
                await model.client.close()

        with (
            ModelServer(lambda b, n: {"content": "ok"}) as m,
            patch.dict(os.environ, {"MODEL_NAME": "google-cloud/claude-opus-5-5"}),
        ):
            await self.drive(handler)
        req = m.requests[0]
        self.assertTrue(
            {
                "temperature",
                "top_p",
                "top_k",
                "budget_tokens",
                "thinking",
                "tool_choice",
            }.isdisjoint(req)
        )
        self.assertEqual(req["max_tokens"], 32000)
        self.assertEqual(
            [
                i
                for i, x in enumerate(req["messages"])
                if "cache_control" in json.dumps(x)
            ],
            [0, 3],
        )

    async def test_large_stdout_middle_recovery(self):
        async def handler(s):
            r = self.remote(s)
            await r.setup()
            res = await r.command(
                "python3 -c \"print('A'*140000 + 'MARKER' + 'B'*140000)\""
            )
            self.assertEqual(res["byte_count"], 280007)
            self.assertTrue(res["log_path"].startswith(str(self.ev.scratch)))
            self.assertNotIn("MARKER", res["preview"])
            self.assertLess(len(res["preview"]), 4500)
            hits = await r.operation(
                "find", path=res["log_path"], query="MARKER", offset=0, length=12
            )
            self.assertEqual(hits["offset"], 140000)
            self.assertEqual(
                (await r.slice(res["log_path"], hits["offset"], 6))[0], b"MARKER"
            )
            return "ok"

        await self.drive(handler)
        self.assertEqual(list(self.ev.work.iterdir()), [])

    async def test_mutation_rollback_and_vacuous_check(self):
        abs_path = str(self.ev.work / "schedule.csv")

        async def handler(s):
            r = self.remote(s)
            await r.setup()
            e = Evidence(r, self.ev.state, True)
            try:
                await e.initialize()
                await e.update(
                    "requirements",
                    dict(
                        id="R1",
                        locator="instruction",
                        source="instruction",
                        description="A and B with positive quantities",
                        scope="all",
                        severity="hard_candidate",
                    ),
                )
                await e.update(
                    "deliverables", dict(id="S", path=abs_path, description="Schedule")
                )
                a = Acceptance(r, e, True)
                await r.io.write_file(abs_path, "id,quantity\nA,10\nB,12\n")
                await r.io.write_file(r.scratch + "/audit.py", CHECK)
                report = await a.run("promote")
                self.assertEqual(report.get("verdict"), "PASS", report)
                digest = report["manifest"]["files"][abs_path]["sha256"]
                await a.stage()
                await r.io.write_file(a.mapping[abs_path], "id,quantity\nA,10\n")
                self.assertEqual((await a.run("promote"))["verdict"], "FAIL")
                await r.io.write_file(abs_path, "broken")
                await a.restore()
                self.assertEqual(
                    hashlib.sha256(await r.io.read_file(abs_path)).hexdigest(), digest
                )
                await r.io.write_file(
                    r.scratch + "/audit.py", CHECK.replace("if ok else", "if True else")
                )
                result = await a.run()
                self.assertIn("corrupted", result.get("reason", ""))
                self.assertFalse(any((self.ev.scratch / "mut_test").iterdir()))
            finally:
                e.db.close()
            return "ok"

        await self.drive(handler)
        self.assertEqual([p.name for p in self.ev.work.iterdir()], ["schedule.csv"])

    async def test_concurrent_wire_request_cap(self):
        async def handler(s):
            io = self.remote(s).io
            await asyncio.gather(*(io.exec("sleep 0.05") for _ in range(18)))
            return "all done"

        await self.drive(handler)
        self.assertEqual(self.ev.peak, 6)

    async def test_cancel_outstanding_request_returns_checkpoint_immediately(self):
        async def stalled(s):
            s.final_message = "checkpoint"
            await self.remote(s).io.exec("sleep 30")

        when = []

        def cancel(frame):
            when.append(time.monotonic())
            return True

        with patch("harness.controller.run_task", stalled):
            self.assertEqual(
                await self.drive(serve.solve, cancel_when=cancel), "checkpoint"
            )
        self.assertLess(time.monotonic() - when[0], 1.2)
        self.assertFalse(any(f["type"] == "usage" for f in self.ev.frames))

    async def test_incomplete_stream_and_targeted_effort_fallback(self):
        def script(req, n):
            if n == 1:
                return 400
            if n == 2:
                return {"delta": {"content": "partial"}, "finish": None}
            return {"content": "intact"}

        async def handler(s):
            model = Model(s)
            try:
                result = await model.turn(
                    [{"role": "user", "content": "test"}],
                    TOOLS,
                    "solve",
                    "xhigh",
                    time.monotonic() + 20,
                )
                self.assertEqual(result["content"], "intact")
                return "ok"
            finally:
                await model.client.close()

        with ModelServer(script) as m:
            await self.drive(handler)
        self.assertEqual(
            [r["reasoning_effort"] for r in m.requests], ["xhigh", "high", "high"]
        )
        self.assertNotIn("partial", json.dumps(m.requests))
        self.assertEqual(len([f for f in self.ev.frames if f["type"] == "usage"]), 3)

    async def test_pdf_tile_is_an_image_once_per_epoch(self):
        with pymupdf.open() as d:
            d.new_page().insert_text((50, 50), "REFERENCE A")
            d.save(self.ev.work / "drawing.pdf")

        def script(req, n):
            if n <= 2:
                return calls(
                    (
                        "drawing_view",
                        {"id": "D0001", "page": 1, "bbox": [0, 0, 180, 90], "dpi": 300},
                    )
                )
            return {"content": "done"}

        async def handler(s):
            c = Controller(s, self.ev.state)
            try:
                await c.remote.setup()
                await c.e.initialize()
                await c.worker("extract", "inspect sheet", 3)
            finally:
                c.e.db.close()
                await c.model.client.close()
            return "ok"

        with ModelServer(script) as m, patch("harness.controller.Remote", self.remote):
            await self.drive(handler)
        images = [
            b
            for msg in m.requests[-1]["messages"]
            if isinstance(msg.get("content"), list)
            for b in msg["content"]
            if b["type"] == "image_url"
        ]
        self.assertEqual(len(images), 1)
        self.assertTrue(
            images[0]["image_url"]["url"].startswith("data:image/png;base64,")
        )
        self.assertEqual(len(list((self.ev.scratch / "tiles").iterdir())), 1)

    async def test_all_phases_blind_critic_and_final_incumbent(self):
        project = self.ev.work
        (project / "spec.txt").write_text(
            "Issue C, section 1. List exactly A and B with positive quantities below 100 kg. Minimize total kg."
        )
        out = str(project / "schedule.csv")
        scratch = str(self.ev.scratch)
        finished = ("declare_phase_complete", {"summary": "Phase finished."})

        def script(body, n):
            if n == 1:
                return calls(
                    (
                        "ledger_update",
                        {
                            "kind": "sources",
                            "record": {
                                "id": "D0001",
                                "status": "governing",
                                "revision": "C",
                            },
                        },
                    ),
                    (
                        "ledger_update",
                        {
                            "kind": "deliverables",
                            "record": {
                                "id": "out",
                                "path": out,
                                "description": "Quantity schedule in kg",
                            },
                        },
                    ),
                    (
                        "ledger_update",
                        {
                            "kind": "requirements",
                            "record": {
                                "id": "R1",
                                "source": "D0001",
                                "scope": "all",
                                "severity": "hard_candidate",
                                "locator": "section 1, issue C",
                                "description": "Include A and B with quantities in the specified bounds.",
                            },
                        },
                    ),
                    finished,
                )
            if n == 2:
                return calls(
                    ("write_file", {"path": out, "text": "id,quantity\nA,10\n"}),
                    ("write_file", {"path": scratch + "/audit.py", "text": CHECK}),
                    finished,
                )
            if n == 3:
                return calls(
                    ("write_file", {"path": out, "text": "id,quantity\nA,10\nB,12\n"}),
                    finished,
                )
            if n == 4:
                packet = json.loads(body["messages"][-1]["content"])
                self.assertNotIn("checks", packet)
                self.assertNotIn("verdict", json.dumps(packet).lower())
                self.assertEqual(packet["source_index"][0]["revision"], "C")
                self.assertIn("12", json.dumps(packet["exported_outputs"]))
                finding = {
                    "source": "spec.txt issue C section 1",
                    "entity": "A and B",
                    "observed": "10 and 12 kg",
                    "required": "positive and below 100 kg",
                }
                return {
                    "content": json.dumps(
                        {"status": "PASS", "evidence": [finding], "findings": []}
                    )
                }
            if n == 5:
                return calls(
                    ("write_file", {"path": out, "text": "id,quantity\nA,1\n"}),
                    finished,
                )
            raise AssertionError(f"Unexpected extra model call {n}")

        with ModelServer(script) as m, patch("harness.controller.Remote", self.remote):
            final = await self.drive(
                serve.solve,
                instruction="Use the project specification to prepare a quantity schedule, and minimize its total.",
            )
        self.assertEqual(len(m.requests), 5)
        self.assertIn("22.0 kg", final)
        self.assertIn("previous verified candidate", final)
        self.assertGreaterEqual(len(final.split()), 300)
        self.assertLessEqual(len(final.split()), 500)
        self.assertEqual(
            (project / "schedule.csv").read_text(), "id,quantity\nA,10\nB,12\n"
        )
        self.assertEqual(
            sorted(p.name for p in project.iterdir()), ["schedule.csv", "spec.txt"]
        )

    async def test_excel_stale_numerical_cache_is_rejected(self):
        from io import BytesIO
        from zipfile import ZipFile

        import openpyxl

        out = self.ev.work / "quantities.xlsx"
        book = openpyxl.Workbook()
        sheet = book.active
        sheet["A1"] = 2
        sheet["A2"] = "=A1*2"
        book.save(out)
        buf = BytesIO()
        with ZipFile(out) as src, ZipFile(buf, "w") as dest:
            for item in src.infolist():
                data = src.read(item)
                if item.filename == "xl/worksheets/sheet1.xml":
                    data = data.replace(b"<f>A1*2</f><v></v>", b"<f>A1*2</f><v>40</v>")
                    self.assertIn(b"<v>40</v>", data)
                dest.writestr(item, data)
        out.write_bytes(buf.getvalue())

        async def handler(s):
            r = self.remote(s)
            await r.setup()
            checker = "import openpyxl\ndef check(files):\n    key,path=next(iter(files.items()))\n    wb=openpyxl.load_workbook(path,data_only=True)\n    number=wb.active['A1'].value\n    wb.close()\n    return {'checks':[{'id':'R','status':'PASS','evidence':'Expected twice A1'}],'recomputed':{key:{'Sheet!A2':number*2}}}\n"
            await r.io.write_file(r.scratch + "/audit.py", checker)
            result = await r.operation(
                "accept",
                action="check",
                files={str(out): {}},
                required=["R"],
                mutate=True,
                timeout=15,
            )
            self.assertEqual(result["verdict"], "FAIL", result)
            self.assertIn("stale formula cache", result["reason"])
            return "ok"

        await self.drive(handler)

    async def test_cancel_during_live_model_request(self):
        import threading

        signal = asyncio.Event()
        release = threading.Event()
        loop = asyncio.get_running_loop()
        started = []

        def script(body, n):
            started.append(time.monotonic())
            loop.call_soon_threadsafe(signal.set)
            release.wait(3)
            return {"content": "response after cancellation"}

        with ModelServer(script) as m, patch("harness.controller.Remote", self.remote):
            try:
                final = await self.drive(serve.solve, cancel_event=signal)
                elapsed = time.monotonic() - started[0]
            finally:
                release.set()
        self.assertTrue(final)
        self.assertLess(elapsed, 1.2)
        self.assertEqual(len(m.requests), 1)

    async def test_model_families_and_low_budget(self):
        from harness.pricing import BudgetEnd

        async def handler(s):
            for name in (
                "gemini-4-hydrogen",
                "gemini-3.8-flash",
                "openai-compatible/local",
            ):
                with patch.dict(os.environ, {"MODEL_NAME": name}):
                    model = Model(s)
                    try:
                        await model.turn(
                            [{"role": "user", "content": "test"}],
                            TOOLS,
                            "extract",
                            "medium",
                            time.monotonic() + 10,
                        )
                        model.budget.phases["extract"] = model.budget.limit * 0.93
                        with self.assertRaises(BudgetEnd):
                            await model.turn(
                                [{"role": "user", "content": "stop"}],
                                TOOLS,
                                "repair",
                                "high",
                                time.monotonic() + 10,
                            )
                    finally:
                        await model.client.close()
            return "ok"

        with ModelServer(lambda body, n: {"content": "ok"}) as m:
            await self.drive(handler)
        self.assertEqual(len(m.requests), 3)
        self.assertEqual(
            ["reasoning_effort" in r for r in m.requests], [True, True, False]
        )

    async def test_mcp_smoke_uses_returned_value(self):
        secret = os.urandom(8).hex()

        def mcp(req, headers):
            if req["method"] == "tools/list":
                return rpc_response(
                    req,
                    {
                        "tools": [
                            {
                                "name": "project_tag",
                                "description": "Read current project tag",
                                "inputSchema": {
                                    "type": "object",
                                    "additionalProperties": False,
                                },
                            }
                        ]
                    },
                )
            if req["method"] == "tools/call":
                return rpc_response(
                    req, {"content": [{"type": "text", "text": secret}]}
                )
            return rpc_response(req, {"protocolVersion": "2025-06-18"})

        self.ev.mcp = mcp

        def script(body, n):
            path = "/app/project.txt"
            if n == 1:
                return calls(("mcp_search", {"query": "tag"}))
            if n == 2:
                return calls(
                    ("mcp_schema", {"server": "records", "tool_name": "project_tag"})
                )
            if n == 3:
                return calls(
                    (
                        "mcp_call",
                        {
                            "server": "records",
                            "tool_name": "project_tag",
                            "arguments": {},
                        },
                    )
                )
            if n == 4:
                result = json.loads(
                    json.loads(body["messages"][-1]["content"])["preview"]
                )
                tag = result["content"][0]["text"]
                return calls(
                    (
                        "ledger_update",
                        {
                            "kind": "deliverables",
                            "record": {"id": "output", "path": path},
                        },
                    ),
                    ("write_file", {"path": path, "text": tag}),
                )
            return {"content": "done"}

        with ModelServer(script), patch("harness.controller.Remote", self.remote):
            answer = await self.drive(
                serve.solve,
                instruction="Write the live project tag into project.txt and reply done.",
                logical=True,
                servers=[{"name": "records", "url": "http://project-app/mcp"}],
            )
        self.assertEqual(answer, "done")
        self.assertEqual((self.ev.work / "project.txt").read_text(), secret)
        self.assertEqual([p.name for p in self.ev.work.iterdir()], ["project.txt"])

    async def test_unresolved_fresh_review_keeps_previous_output(self):
        (self.ev.work / "instruction.txt").write_text("Provide rows A and B in kg.")
        path = str(self.ev.work / "table.csv")
        close = ("declare_phase_complete", {"summary": "Finished."})

        def script(body, n):
            if n == 1:
                return calls(
                    (
                        "ledger_update",
                        {"kind": "deliverables", "record": {"id": "D", "path": path}},
                    ),
                    (
                        "ledger_update",
                        {
                            "kind": "requirements",
                            "record": {
                                "id": "R1",
                                "description": "Provide A and B",
                                "source": "D0001",
                                "locator": "line 1",
                                "severity": "hard_candidate",
                                "scope": "all",
                            },
                        },
                    ),
                    close,
                )
            if n == 2:
                return calls(
                    ("write_file", {"path": path, "text": "id,quantity\nA,4\nB,6\n"}),
                    (
                        "write_file",
                        {"path": str(self.ev.scratch / "audit.py"), "text": CHECK},
                    ),
                    close,
                )
            if n == 3:
                return {"content": "{}"}
            if n == 4:
                return calls(
                    ("write_file", {"path": path, "text": "id,quantity\nA,2\nB,2\n"}),
                    close,
                )
            raise AssertionError("uncleared review should block optimization")

        with (
            ModelServer(script) as model,
            patch("harness.controller.Remote", self.remote),
        ):
            final = await self.drive(serve.solve)
        self.assertEqual(len(model.requests), 4)
        self.assertIn("acceptance verdict is UNKNOWN", final)
        self.assertIn("Unresolved", final)
        self.assertEqual(Path(path).read_text(), "id,quantity\nA,4\nB,6\n")
