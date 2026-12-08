"""Local PLE evaluator protocol peer and streaming OpenAI-compatible fixture."""

from __future__ import annotations

import asyncio
import base64
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from websockets.asyncio.client import connect
from websockets.asyncio.server import serve

import taskbridge


def calls(*items):
    return {
        "tool_calls": [
            {
                "index": i,
                "type": "function",
                "id": f"call_{i}",
                "function": {"name": name, "arguments": json.dumps(args)},
            }
            for i, (name, args) in enumerate(items)
        ]
    }


class ModelServer:
    def __init__(self, script):
        self.requests = []
        self.errors = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                return

            def do_POST(self):
                try:
                    if self.path != "/v1/chat/completions":
                        raise AssertionError(self.path)
                    body = json.loads(
                        self.rfile.read(int(self.headers["Content-Length"]))
                    )
                    if body["stream"] is not True:
                        raise AssertionError("request must stream")
                    outer.requests.append(body)
                    result = script(body, len(outer.requests))
                    if isinstance(result, int):
                        self.send_response(result)
                        self.send_header("Content-Type", "application/json")
                        self.end_headers()
                        self.wfile.write(
                            b'{"error":{"message":"unsupported reasoning_effort","type":"invalid_request_error"}}'
                        )
                        return
                    delta = result.get("delta", result)
                    end = result.get(
                        "finish", "tool_calls" if "tool_calls" in delta else "stop"
                    )
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.end_headers()
                    chunk = {
                        "object": "chat.completion.chunk",
                        "id": "offline",
                        "created": 100,
                        "model": body["model"],
                    }

                    def send(choices, **kw):
                        line = json.dumps({**chunk, "choices": choices, **kw})
                        self.wfile.write(("data: " + line + "\n\n").encode())

                    send(
                        [
                            {
                                "index": 0,
                                "delta": {"role": "assistant", **delta},
                                "finish_reason": None,
                            }
                        ]
                    )
                    if end:
                        send([{"index": 0, "delta": {}, "finish_reason": end}])
                    send(
                        [],
                        usage={
                            "prompt_tokens": 128,
                            "completion_tokens": 25,
                            "total_tokens": 153,
                            "prompt_tokens_details": {"cached_tokens": 32},
                        },
                    )
                    self.wfile.write(b"data: [DONE]\n\n")
                except (BrokenPipeError, ConnectionResetError):
                    return
                except Exception as exc:
                    outer.errors.append(exc)
                    self.send_error(500)

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)

    def __enter__(self):
        self.thread = threading.Thread(
            target=self.http.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
        )
        self.thread.start()
        self.env = patch.dict(
            os.environ,
            {
                "OPENAI_BASE_URL": f"http://127.0.0.1:{self.http.server_port}/v1",
                "OPENAI_API_KEY": "offline",
                "MODEL_NAME": "gemini-4-neon",
                "NO_PROXY": "127.0.0.1,localhost",
                "no_proxy": "127.0.0.1,localhost",
            },
        )
        self.env.start()
        for key in list(os.environ):
            if key.lower() in {"all_proxy", "http_proxy", "https_proxy"}:
                del os.environ[key]
        return self

    def __exit__(self, *args):
        self.env.stop()
        self.http.shutdown()
        self.http.server_close()
        self.thread.join()
        if self.errors:
            raise AssertionError(self.errors)


class Evaluator:
    def __init__(self, root: Path):
        self.work = root / "app"
        self.work.mkdir()
        self.scratch = root / "ple_scratch"
        self.state = root / "harness_state"
        self.state.mkdir()
        self.frames = []
        self.active = 0
        self.peak = 0
        self.mcp_requests = []
        self.mcp = None

    def physical(self, value):
        return (
            value.replace("/app/", str(self.work) + "/")
            if value.startswith("/app/")
            else value
        )

    async def respond(self, ws, frame):
        kind = frame["type"]
        self.active += 1
        self.peak = max(self.peak, self.active)
        try:
            if kind == "exec":
                command = frame["command"]
                if self.logical:
                    command = command.replace("/app", str(self.work))
                proc = await asyncio.create_subprocess_exec(
                    "bash",
                    "-c",
                    command,
                    cwd=self.work,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.STDOUT,
                )
                try:
                    stdout, _ = await asyncio.wait_for(
                        proc.communicate(), frame["timeout_sec"]
                    )
                except (TimeoutError, asyncio.CancelledError):
                    if proc.returncode is None:
                        proc.kill()
                    await proc.wait()
                    raise
                truncated = len(stdout) > 100000
                if truncated:
                    stdout = stdout[:50000] + stdout[-50000:]
                output = stdout.decode(errors="replace")
                if self.logical:
                    output = output.replace(str(self.work), "/app")
                res = {
                    "exit_code": proc.returncode,
                    "output": output,
                    "truncated": truncated,
                    "timed_out": False,
                }
            elif kind == "write_file":
                path = Path(self.physical(frame["path"]))
                path.parent.mkdir(exist_ok=True, parents=True)
                data = base64.b64decode(frame["content_b64"], validate=True)
                if len(data) > 10 * 1024**2:
                    raise ValueError("oversize")
                with path.open("ab" if frame["append"] else "wb") as f:
                    f.write(data)
                res = {"size": path.stat().st_size}
            elif kind == "read_file":
                data = Path(self.physical(frame["path"])).read_bytes()
                res = {
                    "content_b64": base64.b64encode(data[: 10 * 1024**2]).decode(),
                    "truncated": len(data) > 10 * 1024**2,
                    "size": len(data),
                }
            elif kind == "http":
                obj = json.loads(base64.b64decode(frame["body_b64"]))
                self.mcp_requests.append((obj, frame["headers"]))
                res = self.mcp(obj, frame["headers"])
            else:
                raise AssertionError(kind)
            reply = {"ok": True, **res}
        except (OSError, ValueError) as exc:
            reply = {"ok": False, "error": str(exc)}
        finally:
            self.active -= 1
        await ws.send(json.dumps({"type": "result", "id": frame["id"], **reply}))

    async def run(
        self,
        handler,
        instruction="Test the engineering workflow.",
        servers=(),
        logical=False,
        cancel_when=None,
        cancel_event=None,
    ):
        self.logical = logical

        async def on_connect(ws):
            await taskbridge._session(ws, handler)

        async with serve(
            on_connect, "127.0.0.1", 0, max_size=16 * 2**20, ping_interval=None
        ) as server:
            port = server.sockets[0].getsockname()[1]
            pending = []
            async with connect(
                f"ws://127.0.0.1:{port}", max_size=16 * 2**20, ping_interval=None
            ) as ws:
                await ws.send(
                    json.dumps(
                        {
                            "type": "task",
                            "instruction": instruction,
                            "workdir": "/app" if logical else str(self.work),
                            "limits": {"agent_timeout_sec": 300},
                            "mcp_servers": list(servers),
                        }
                    )
                )
                try:
                    if cancel_event is not None:

                        async def signal():
                            await cancel_event.wait()
                            await ws.send(
                                json.dumps({"type": "cancel", "reason": "timeout"})
                            )

                        pending.append(asyncio.create_task(signal()))
                    async with asyncio.timeout(90):
                        async for raw in ws:
                            item = json.loads(raw)
                            self.frames.append(item)
                            if item["type"] in ("done", "error"):
                                return item
                            if item["type"] in ("usage", "log"):
                                continue
                            if cancel_when and cancel_when(item):
                                await ws.send(
                                    json.dumps({"type": "cancel", "reason": "timeout"})
                                )
                                continue
                            pending.append(asyncio.create_task(self.respond(ws, item)))
                finally:
                    for job in pending:
                        if not job.done():
                            job.cancel()
                    await asyncio.gather(*pending, return_exceptions=True)
        raise AssertionError("no done frame")


def rpc_response(req, result, sse=False):
    wire = json.dumps({"jsonrpc": "2.0", "id": req.get("id"), "result": result})
    if sse:
        wire = "event: message\ndata: " + wire + "\n\n"
    return {
        "status": 202 if "id" not in req else 200,
        "headers": {
            "Mcp-Session-Id": "session-one",
            "Content-Type": "text/event-stream" if sse else "application/json",
        },
        "body_b64": base64.b64encode(wire.encode()).decode(),
        "truncated": False,
    }
