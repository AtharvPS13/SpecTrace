"""Phase ownership, append-only context epochs, and deterministic finalization."""

from __future__ import annotations

import asyncio
import json
import math
import os
import tempfile
import time
from collections import Counter
from pathlib import Path

import jsonschema
import openai

from taskbridge import Cancelled, MCPError, Session, TaskError

from .acceptance_runner import Acceptance
from .evidence_service import Evidence
from .formats import chunks
from .llm_client import IncompleteStream, Model
from .mcp_gateway import Gateway
from .pricing import BudgetEnd
from .remote import Remote
from .tools import TOOLS, validate
from .telemetry import Trace, LoopGuard

PROMPTS = Path(__file__).resolve().parents[1] / "prompts"
SYSTEM = (PROMPTS / "engineer.txt").read_text()
AUDITOR = (PROMPTS / "auditor.txt").read_text()


def enabled(name: str) -> bool:
    return os.getenv(name, "true").lower() == "true"


def compact_text(x, n):
    text = json.dumps(x, ensure_ascii=False, default=str)
    return text if len(text) <= n else text[:n] + " … [excerpt]"


class Controller:
    def __init__(self, session: Session, state: Path):
        self.s = session
        self.remote = Remote(session)
        self.e = Evidence(self.remote, state, enabled("ENABLE_AUTHORITY_LEDGER"))
        self.g = Gateway(self.remote, state)
        self.a = Acceptance(self.remote, self.e, enabled("ENABLE_MUTATION_AUDIT"))
        self.model = Model(session)
        self.phase = "initialize"
        self.trace = Trace(
            str(getattr(session, "task", {}).get("session") or session.instruction),
            self.model.name,
        )
        self.model.trace = self.trace
        self.trace.record(self.phase, "phase")
        self.history = []
        self.exchanges = []
        self.tiles = set()
        self.failures = Counter()
        self.last_summary = ""
        self.state = state
        self.deadline = session.deadline or time.monotonic() + 21600
        self.started = time.monotonic()
        self.adaptive = enabled("ADAPTIVE_EFFORT")
        self.primary = os.getenv("PRIMARY_EFFORT", "high")
        self.disputed = False
        self.final_status = None
        self.fast = False

    def reserve(self) -> float:
        samples = sorted(self.model.latencies)
        p95 = samples[math.ceil(len(samples) * 0.95) - 1] if samples else 0
        # Scale the reserve to short smoke tasks and retain 180s on real runs.
        return (
            min(max(180, 3 * p95), max(1, (self.deadline - self.started) * 0.2))
            if self.deadline - self.started < 210
            else max(180, 3 * p95)
        )

    def available(self) -> bool:
        return (
            self.deadline - time.monotonic() > self.reserve()
            and self.model.budget.spent < self.model.budget.limit * 0.92
        )

    async def epoch(self, phase: str) -> None:
        self.transition(phase)
        self.history = [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": self.s.instruction},
        ]
        seed = {
            "phase": phase,
            "workdir": self.s.workdir,
            "scratch": self.remote.scratch,
            "capabilities": self.e.capabilities,
            "mcp_servers": list(self.g.clients),
            "ledger": await self.remote.operation(
                "ledger_snapshot", limit=16000, authority=self.e.authority
            ),
            "candidate_paths": self.a.mapping,
            "audit": compact_text(self.a.last, 2400),
            "auditor_findings": self.a.findings[:5],
        }
        self.history.append(
            {"role": "user", "content": json.dumps(seed, ensure_ascii=False)}
        )
        self.tiles = set()
        for exchange, tile_keys in self.exchanges[-2:]:
            self.history.extend(exchange)
            self.tiles.update(tile_keys)

    def effort(self) -> str:
        if not self.adaptive:
            return "high"
        if self.fast:
            return "medium"
        if self.phase in ("solve", "audit", "optimize"):
            return self.primary if "gemini-4-neon" in self.model.name else "high"
        return "high"

    async def dispatch(self, name: str, args: dict) -> tuple[dict, dict | None]:
        validate(name, args)
        r, e, g = self.remote, self.e, self.g
        if name == "declare_phase_complete":
            return {"complete": True}, None
        if name == "evidence_search":
            return e.search(**args), None
        if name == "evidence_read":
            if isinstance(args["id"], str):
                return g.read(
                    args["id"], args.get("offset", 0), args.get("length", 6000)
                ), None
            return e.read(**args), None
        if name == "drawing_view":
            meta, image = await e.tile(**args)
            return meta, image
        if name == "ledger_update":
            if self.phase == "optimize" and args["kind"] != "decisions":
                raise ValueError(
                    "requirements and output scope frozen during optimization"
                )
            result = await e.update(**args)
            if args["kind"] == "deliverables" and self.a.review_repair:
                import hashlib

                declared = e.rows["deliverables"][args["record"]["id"]]["path"]
                key = hashlib.sha256(declared.encode()).hexdigest()[:16]
                self.a.mapping.setdefault(
                    declared,
                    r.scratch + "/candidate/" + key + "_" + Path(declared).name,
                )
            return result, None
        if name == "mcp_search":
            return g.search(**args), None
        if name == "mcp_schema":
            return g.schema(**args), None
        if name == "mcp_call":
            return await g.call(**args), None
        if name == "run_audit":
            return await self.a.run(), None
        if name == "exec_cmd":
            return await r.command(**args), None
        path = r.path(args["path"], write=name != "read_file_range")
        if (
            self.phase == "optimize"
            and name != "read_file_range"
            and path == r.scratch + "/audit.py"
        ):
            raise ValueError("optimization uses the incumbent acceptance script")
        path = self.a.mapping.get(path, path)
        if name == "read_file_range":
            offset = args.get("offset", 0)
            size = args.get("length", 6000)
            if "query" in args:
                return await r.operation(
                    "find", path=path, offset=offset, length=size, query=args["query"]
                ), None
            data, total = await r.slice(path, offset, size)
            return {
                "text": data.decode(errors="replace"),
                "next": offset + len(data) if offset + len(data) < total else None,
                "bytes": total,
            }, None
        if name == "edit_file":
            return await r.operation(
                "replace", path=path, old=args["old"], new=args["new"]
            ), None
        if name == "write_file":
            if ("copy_from" in args) == ("text" in args):
                raise ValueError("supply exactly one of text or copy_from")
            if "copy_from" in args:
                return await r.operation(
                    "publish", path=path, source=args["copy_from"]
                ), None
            return {"bytes": await r.io.write_file(path, args["text"])}, None
        raise ValueError("unsupported tool")

    def transition(self, phase: str):
        if phase not in {
            "extract",
            "solve",
            "verify",
            "repair",
            "audit",
            "optimize",
            "finalize",
        }:
            raise ValueError("invalid phase")
        self.phase = phase
        self.trace.record(phase, "phase")

    async def verify(self, action, **kwargs):
        self.transition("verify")
        before = time.monotonic()
        report = await self.a.run(action, **kwargs)
        self.trace.record(
            "verify", action, report["verdict"], elapsed=time.monotonic() - before
        )
        return report

    async def worker(self, phase: str, instruction: str, max_turns: int) -> None:
        guard = LoopGuard()
        await self.epoch(phase)
        self.history.append({"role": "user", "content": instruction})
        for _ in range(max_turns):
            if not self.available():
                raise BudgetEnd("finalization reserve reached")
            turn = await self.model.turn(
                self.history,
                TOOLS,
                phase,
                self.effort(),
                self.deadline - self.reserve(),
            )
            calls = turn.get("tool_calls", [])
            if not calls:
                if turn.get("content"):
                    self.last_summary = turn["content"]
                    return
                self.history.append(
                    {
                        "role": "user",
                        "content": "No answer or action received. Continue with the next concrete action.",
                    }
                )
                continue
            if guard.observe(calls):
                self.trace.record(phase, "loop", "stopped")
                self.last_summary = "Repeated action limit reached."
                return
            exchange = [turn]
            images = []
            new_tiles = set()
            done = False
            for c in calls:
                name = c["function"]["name"]
                started = time.monotonic()
                valid = False
                status = "ok"
                try:
                    args = json.loads(c["function"]["arguments"])
                    validate(name, args)
                    valid = True
                    guard.before(name, args)
                    async with asyncio.timeout_at(self.deadline - self.reserve()):
                        result, image = await self.dispatch(name, args)
                    if (
                        result.get("isError")
                        or result.get("timed_out")
                        or result.get("exit_code")
                    ):
                        status = "error"
                    if image and result["tile"] not in self.tiles:
                        images.append(image)
                        self.tiles.add(result["tile"])
                        new_tiles.add(result["tile"])
                    if name == "declare_phase_complete":
                        self.last_summary = args["summary"]
                        done = True
                except TimeoutError:
                    self.trace.record(
                        phase,
                        "tool",
                        "timeout",
                        tool=name,
                        valid=valid,
                        elapsed=time.monotonic() - started,
                    )
                    raise
                except (
                    ValueError,
                    KeyError,
                    TypeError,
                    TaskError,
                    MCPError,
                    jsonschema.ValidationError,
                    OSError,
                ) as err:
                    status = "error"
                    if isinstance(err, jsonschema.ValidationError):
                        valid = False
                    result = {
                        "error": str(err)[:1400],
                        "action": "inspect evidence or correct arguments before retry",
                    }
                self.trace.record(
                    phase,
                    "tool",
                    status,
                    tool=name,
                    valid=valid,
                    elapsed=time.monotonic() - started,
                    docs=tuple(
                        h["doc"]
                        for h in result.get("hits", [])
                        if isinstance(h, dict) and "doc" in h
                    )
                    if name == "evidence_search"
                    else (),
                )
                answer = json.dumps(result, ensure_ascii=False)
                if len(answer) > 16000 and name != "mcp_schema":
                    answer = json.dumps(
                        {
                            "truncated": True,
                            "preview": answer[:14000],
                            "hint": "Request a smaller range or the next page for complete data.",
                        }
                    )
                exchange.append(
                    {"role": "tool", "tool_call_id": c["id"], "content": answer}
                )
            if images:
                exchange.append(
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "text",
                                "text": "Requested drawing views in tool-call order.",
                            },
                            *images,
                        ],
                    }
                )
            self.history.extend(exchange)
            self.exchanges = (self.exchanges + [(exchange, new_tiles)])[-2:]
            if done:
                return
            if self.model.budget.last_input >= int(
                os.getenv("COMPACT_THRESHOLD_TOKENS", "120000")
            ):
                await self.epoch(phase)
                self.history.append({"role": "user", "content": instruction})
        self.last_summary = "Phase turn allowance exhausted."

    async def critic(self) -> list[dict]:
        sources = [
            {
                k: r[k]
                for k in ("id", "path", "mcp_id", "revision", "status", "edges")
                if k in r
            }
            for r in self.e.rows["sources"].values()
        ]
        source_ids = list(self.e.rows["sources"])
        excerpts = []
        for sid in sorted(
            source_ids,
            key=lambda x: self.e.rows["sources"][x].get("status") != "governing",
        )[:16]:
            source = self.e.rows["sources"][sid]
            if source.get("mcp_id") and source.get("result_handle"):
                try:
                    excerpts.append(
                        {"doc": sid, **self.g.read(source["result_handle"], 0, 2500)}
                    )
                except (OSError, ValueError):
                    excerpts.append({"doc": sid, "unread": "app result unavailable"})
            for (n,) in self.e.db.execute(
                "select id from chunks where doc=? and loc!='inventory' order by id limit 2",
                (sid,),
            ):
                excerpts.append(self.e.read(n, 0, 1100))
        outputs = []
        for p in sorted(self.remote.outputs):
            with tempfile.NamedTemporaryFile(
                dir=self.state, suffix=Path(p).suffix
            ) as f:
                try:
                    await self.remote.download(p, Path(f.name))
                    content = []
                    if Path(p).suffix.lower() in {".ifc", ".dxf"}:
                        dest = self.remote.scratch + "/work/review.jsonl"
                        await self.remote.operation("extract", path=p, dest=dest)
                        data, _ = await self.remote.slice(dest, 0, 6000)
                        content.append(data.decode(errors="replace"))
                    else:
                        for loc, body in chunks(Path(f.name)):
                            content.append([loc, body[:2200]])
                            if len(content) >= 4:
                                break
                    outputs.append({"path": p, "excerpts": content})
                except Cancelled:
                    raise
                except Exception as err:  # A damaged document must surface as unread.
                    outputs.append({"path": p, "unread": str(err)[:200]})
        packet = {
            "source_index": sources,
            "source_excerpts": excerpts,
            "exported_outputs": outputs,
        }
        messages = [
            {"role": "system", "content": AUDITOR},
            {"role": "user", "content": self.s.instruction},
            {"role": "user", "content": json.dumps(packet, ensure_ascii=False)},
        ]
        reply = await self.model.turn(
            messages,
            TOOLS,
            "audit",
            self.primary if self.adaptive and "neon" in self.model.name else "high",
            self.deadline - self.reserve(),
        )
        try:
            text = (reply.get("content") or "").strip()
            if text.startswith("\x60\x60\x60json") and text.endswith("\x60\x60\x60"):
                text = text[7:-3].strip()
            obj = json.loads(text)
            if obj["status"] not in {"PASS", "FAIL", "UNKNOWN"} or not isinstance(
                obj["findings"], list
            ):
                raise ValueError("invalid verdict")
            support = obj.get("evidence", [])
            grounded = (
                isinstance(support, list)
                and bool(support)
                and all(
                    isinstance(row, dict)
                    and all(
                        row.get(k) for k in ("source", "entity", "observed", "required")
                    )
                    for row in support
                )
            )
            if (
                obj["status"] == "PASS"
                and grounded
                and not obj["findings"]
                and not reply.get("tool_calls")
                and outputs
                and not any("unread" in o or not o.get("excerpts") for o in outputs)
            ):
                return []
            if any(
                not isinstance(f, dict)
                or not all(
                    f.get(k)
                    for k in ("source", "entity", "observed", "required", "repair")
                )
                for f in obj["findings"]
            ):
                raise ValueError("critic findings lack evidence")
            return obj["findings"] or [
                {
                    "required": "independent coverage review",
                    "observed": "unconfirmed or incomplete audit",
                }
            ]
        except (ValueError, KeyError, TypeError):
            return [
                {
                    "required": "independent coverage review",
                    "observed": "empty or malformed critic response",
                }
            ]

    async def execute(self) -> str:
        await self.remote.setup()
        await asyncio.gather(self.e.initialize(), self.g.initialize(self.s.mcp_servers))
        self.fast = not self.e.docs and len(self.s.instruction) < 1800
        if self.fast:
            await self.worker(
                "solve",
                "Short workflow: inspect any relevant app, declare and write the requested files, reopen them, and finish with a factual answer.",
                10,
            )
            qa = await self.a.run("format") if self.remote.outputs else None
            self.transition("finalize")
            if qa:
                self.trace.record("finalize", "format", qa["verdict"])
                self.final_status = (
                    "FORMAT_ONLY" if qa["verdict"] == "PASS" else qa["verdict"]
                )
            if qa and qa["verdict"] == "PASS" and self.last_summary:
                self.s.final_message = self.last_summary
                return self.last_summary
            return self.a.summary(self.last_summary, qa)
        await self.worker(
            "extract",
            "Resolve governing revisions and amendments. Enumerate exact outputs, source-linked atomic requirements, entities and decisions. Search beyond the first hits.",
            22,
        )
        await self.worker(
            "solve",
            "Write early valid deliverables and an independent scratch/audit.py. Test it on the serialized outputs; close the phase with computed results.",
            48,
        )
        for attempt in range(6):
            if not self.available():
                break
            report = await self.verify("promote")
            if report["verdict"] == "PASS":
                self.s.final_message = self.a.summary("Accepted checkpoint.")
                break
            sig = compact_text(report, 3000)
            self.failures[sig] += 1
            if self.failures[sig] > 2 or attempt == 5:
                break
            strategy = (
                "Use a different extraction or calculation method."
                if self.failures[sig] == 2
                else "Repair the reported defect."
            )
            await self.worker("repair", strategy + " " + sig, 10)
        if enabled("ENABLE_FRESH_AUDIT") and self.available() and self.remote.outputs:
            self.transition("audit")
            self.a.findings = await self.critic()
            self.trace.record(
                "audit", "review", "disputed" if self.a.findings else "PASS"
            )
            self.disputed = bool(self.a.findings)
            self.a.review_status = "UNKNOWN" if self.disputed else "PASS"
            if self.disputed:
                self.s.final_message = self.a.summary(
                    "Independent review identified items awaiting resolution."
                )
            if self.disputed and self.available():
                if self.a.incumbent:
                    await self.a.stage(review_repair=True)
                await self.worker(
                    "repair",
                    "Confirm each independent finding from original sources. Correct confirmed failures. For each finding number N starting at 1, add a sourced decision review-N with locator and an independently computed check review-N showing its resolution. One repair cycle.",
                    12,
                )
                keys = tuple(f"review-{n}" for n in range(1, len(self.a.findings) + 1))
                documented = all(
                    self.e.rows["decisions"].get(k, {}).get("locator") for k in keys
                )
                report = await self.verify(
                    "promote" if documented else "check", extra_required=keys
                )
                # A passing rerun of the identical script cannot resolve a new finding.
                confirmed = []
                decisions = self.e.rows["decisions"]
                for idx, finding in enumerate(self.a.findings, 1):
                    key = f"review-{idx}"
                    decision = decisions.get(key, {})
                    if (
                        decision.get("locator")
                        and decision.get("source")
                        and key
                        in {
                            c["id"]
                            for c in report.get("checks", [])
                            if c["status"] == "PASS"
                        }
                    ):
                        confirmed.append(
                            {**finding, "resolution": decision["description"]}
                        )
                    else:
                        confirmed.append(
                            {
                                **finding,
                                "resolution": "Unresolved after independent review.",
                            }
                        )
                self.a.findings = confirmed
                self.disputed = report["verdict"] != "PASS" or any(
                    f["resolution"].startswith("Unresolved") for f in confirmed
                )
                if not self.disputed:
                    self.a.review_status = "PASS"
                    await self.a.restore()
                    self.s.final_message = self.a.summary(
                        "Rechecked after independent review."
                    )
        if (
            self.a.incumbent
            and self.a.incumbent.get("objective")
            and self.available()
            and not self.disputed
        ):
            await self.a.stage()
            await self.worker(
                "optimize",
                "Optimize only the staged candidate using the mapped paths. Keep all project final files intact. Stop after one verified proposal.",
                14,
            )
            improved = await self.verify("promote")
            if "manifest" not in improved:
                self.trace.record("optimize", "proposal", "rejected")
            self.last_summary = (
                "The staged proposal was accepted."
                if "manifest" in improved
                else "The previous verified candidate was retained."
            )
            if "manifest" in improved:
                self.s.final_message = self.a.summary(self.last_summary)
        return await self.finalize()

    async def finalize(self) -> str:
        self.transition("finalize")
        if self.a.incumbent:
            rejected = bool(self.a.mapping) and "manifest" not in self.a.last
            await self.a.restore()
            self.trace.record(
                "finalize", "rollback" if rejected else "restore", "verified"
            )
        qa = await self.a.run("format") if self.remote.outputs else None
        self.final_status = (
            "UNKNOWN" if self.disputed else self.a.last.get("verdict", "UNKNOWN")
        )
        if qa and qa["verdict"] != "PASS":
            self.final_status = qa["verdict"]
        self.s.final_message = self.a.summary(
            self.last_summary or "Completed the available checks.", qa
        )
        return self.s.final_message


async def run_task(session: Session) -> str:
    base = Path("/tmp/harness_state")
    base.mkdir(mode=0o700, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=base) as tmp:
        c = Controller(session, Path(tmp))
        try:
            async with asyncio.timeout_at(c.deadline - c.reserve()):
                return await c.execute()
        except (
            BudgetEnd,
            TimeoutError,
            IncompleteStream,
            openai.APIError,
            TaskError,
        ) as exc:
            c.last_summary = (
                "Model request ended with " + type(exc).__name__
                if isinstance(exc, openai.APIError)
                else str(exc)[:800]
            )
            try:
                async with asyncio.timeout_at(c.deadline - 0.25):
                    return await c.finalize()
            except (TimeoutError, TaskError):
                return session.final_message or c.a.summary(
                    "Final file verification could not finish before the deadline."
                )
        finally:
            try:
                if not session.cancelled.is_set():
                    verdict = c.final_status or "UNKNOWN"
                    c.trace.record(
                        c.phase, "final", verdict, elapsed=time.monotonic() - c.started
                    )
                    for frame in c.trace.frames():
                        await session.log(frame)
                    await session.log(
                        json.dumps(
                            {
                                "phase_cost_usd": dict(c.model.budget.phases),
                                "calls": len(c.model.budget.records),
                                "unknown_usage_calls": sum(
                                    x["estimated"] for x in c.model.budget.records
                                ),
                            }
                        )
                    )
            finally:
                c.e.db.close()
                await c.model.client.close()
