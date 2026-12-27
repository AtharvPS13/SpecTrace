"""Exercise every real dispatch branch through the local evaluator."""

import asyncio
import json
import os
from unittest.mock import patch

import jsonschema
import pymupdf
import pytest
from fixtures import Evaluator, ModelServer, rpc_response, calls
from harness.controller import Controller, run_task
from harness.remote import Remote
from harness.tools import VALIDATORS


def test_all_thirteen_dispatch_paths(tmp_path):
    ev = Evaluator(tmp_path)
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((50, 50), "Pump AX12")
        pdf.save(ev.work / "spec.pdf")

    def mcp(req, headers):
        if req["method"] == "tools/list":
            return rpc_response(
                req,
                {
                    "tools": [
                        dict(
                            name="tag",
                            description="Equipment id",
                            inputSchema={"type": "object", "required": ["key"]},
                        )
                    ]
                },
            )
        if req["method"] == "tools/call":
            return rpc_response(req, {"content": [{"type": "text", "text": "AX12"}]})
        return rpc_response(req, {"protocolVersion": "2025-06-18"})

    ev.mcp = mcp
    seen = set()

    async def handler(session):
        controller = Controller(session, ev.state)

        async def dispatch(name, **args):
            result, image = await controller.dispatch(name, args)
            seen.add(name)
            return image or result

        try:
            await controller.remote.setup()
            await controller.e.initialize()
            await controller.g.initialize(session.mcp_servers)
            doc = (await dispatch("evidence_search", query="AX12"))["hits"][0]
            assert "AX12" in (await dispatch("evidence_read", id=doc["id"]))["text"]
            assert (await dispatch("drawing_view", id="D0001", page=1))[
                "type"
            ] == "image_url"
            assert (await dispatch("mcp_search", query="Equipment"))["hits"][0][
                "server"
            ] == "app"
            assert (await dispatch("mcp_schema", server="app", tool_name="tag"))[
                "required"
            ] == ["key"]
            with pytest.raises(jsonschema.ValidationError):
                await dispatch("mcp_call", server="app", tool_name="tag", arguments={})
            app = await dispatch(
                "mcp_call", server="app", tool_name="tag", arguments={"key": "pump"}
            )
            assert (
                "AX12"
                in (await dispatch("evidence_read", id=app["result_handle"]))["text"]
            )
            assert (await dispatch("exec_cmd", command="printf done"))[
                "preview"
            ] == "done"
            path = str(ev.work / "output.txt")
            await dispatch(
                "ledger_update", kind="deliverables", record={"id": "D", "path": path}
            )
            assert (await dispatch("write_file", path=path, text="old"))["bytes"] == 3
            await dispatch("edit_file", path=path, old="old", new="AX12")
            assert (await dispatch("read_file_range", path=path))["text"] == "AX12"
            assert (await dispatch("run_audit"))["verdict"] == "UNKNOWN"
            assert (await dispatch("declare_phase_complete", summary="done"))[
                "complete"
            ]
            controller.transition("optimize")
            with pytest.raises(ValueError, match="frozen"):
                await dispatch("ledger_update", kind="entities", record={"id": "X"})
            with pytest.raises(ValueError, match="acceptance script"):
                await dispatch(
                    "write_file", path=str(ev.scratch / "audit.py"), text="pass"
                )
            return "done"
        finally:
            controller.e.db.close()
            await controller.model.client.close()

    with (
        ModelServer(lambda *_: None),
        patch("harness.controller.Remote", lambda s: Remote(s, str(ev.scratch))),
    ):
        answer = asyncio.run(
            ev.run(handler, servers=[dict(name="app", url="http://test/mcp")])
        )
    assert answer["type"] == "done", answer
    assert seen == set(VALIDATORS) and len(seen) == 13


def test_invalid_tool_recovers_and_trace_omits_content(tmp_path):
    ev = Evaluator(tmp_path)

    def script(body, i):
        if i == 1:
            return calls(("read_file_range", dict(path="sensitive-note", offset=-1)))
        if i == 2:
            assert "error" in json.loads(body["messages"][-1]["content"])
            return calls(("evidence_search", dict(query="sensitive-note")))
        return {"content": "Insufficient information"}

    with (
        ModelServer(script),
        patch("harness.controller.Remote", lambda s: Remote(s, str(ev.scratch))),
    ):
        answer = asyncio.run(ev.run(run_task))
    assert answer["type"] == "done"
    logs = [f["text"] for f in ev.frames if f["type"] == "log"]
    assert "sensitive-note" not in str(logs)
    events = [e for log in logs for e in json.loads(log).get("trace", [])]
    assert [e["valid_args"] for e in events if e["event"] == "tool"] == [False, True]
    assert events[-1]["status"] == "UNKNOWN"


def test_loop_limit_and_compaction(tmp_path):
    ev = Evaluator(tmp_path)

    def script(body, i):
        return calls(("evidence_search", {"query": "repeated"}))

    with (
        ModelServer(script) as model,
        patch("harness.controller.Remote", lambda s: Remote(s, str(ev.scratch))),
        patch.dict(os.environ, {"COMPACT_THRESHOLD_TOKENS": "1"}),
    ):
        answer = asyncio.run(ev.run(run_task))
    assert answer["type"] == "done" and len(model.requests) == 4
    assert len(model.requests[-1]["messages"]) <= 8
    assert "stopped" in str([f for f in ev.frames if f["type"] == "log"])


def test_tool_timeout_preserves_finalization_reserve(tmp_path):
    ev = Evaluator(tmp_path)

    def script(body, i):
        return calls(("evidence_search", {"query": "deadline"}))

    async def stalled(*args):
        raise TimeoutError("tool deadline")

    with (
        ModelServer(script) as model,
        patch("harness.controller.Remote", lambda s: Remote(s, str(ev.scratch))),
        patch.object(Controller, "dispatch", stalled),
    ):
        answer = asyncio.run(ev.run(run_task))
    assert answer["type"] == "done" and len(model.requests) == 1
    events = [
        e
        for f in ev.frames
        if f["type"] == "log"
        for e in json.loads(f["text"]).get("trace", [])
    ]
    assert [e["status"] for e in events if e["event"] == "tool"] == ["timeout"]
    assert events[-1]["phase"] == "finalize" and events[-1]["status"] == "UNKNOWN"
