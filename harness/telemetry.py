"""Deliberately narrow telemetry. Model text, arguments, filenames and provider fields stay out."""

from __future__ import annotations
import hashlib
import json
import re
import time
import uuid
from collections import deque

from .tools import VALIDATORS


class Trace:
    def __init__(self, task: str, model: str):
        self.run_id = uuid.uuid4().hex
        self.task_id = hashlib.sha256(task.encode()).hexdigest()[:16]
        self.model = model if re.fullmatch(r"[\w./-]{1,100}", model) else "custom"
        self.events: deque[dict] = deque(maxlen=2048)
        self.start = time.monotonic()
        self.seq = 0

    def record(
        self,
        phase: str,
        event: str,
        status: str = "ok",
        *,
        tool: str | None = None,
        docs: tuple = (),
        elapsed: float = 0,
        usage: dict | None = None,
        valid: bool | None = None,
    ) -> None:
        self.seq += 1
        row = dict(
            seq=self.seq,
            run_id=self.run_id,
            task_id=self.task_id,
            model=self.model,
            phase=phase,
            event=event,
            status=status,
            at_ms=round(1000 * (time.monotonic() - self.start), 3),
            latency_ms=round(elapsed * 1000, 3),
        )
        if tool is not None:
            row.update(tool=tool if tool in VALIDATORS else "unknown", valid_args=valid)
        if docs:
            row["docs"] = [
                d
                for d in docs
                if isinstance(d, str) and re.fullmatch(r"D[0-9]{4,8}", d)
            ][:8]
        if usage:
            row["usage"] = {
                k: usage[k]
                for k in (
                    "input",
                    "output",
                    "cached",
                    "cache_write",
                    "estimated",
                    "usd",
                    "source",
                )
                if k in usage
            }
        self.events.append(row)

    def frames(self):
        """Batch small events under the bridge's 20k-character log limit."""
        batch: list[dict] = []
        for event in self.events:
            if batch and len(json.dumps(batch)) + len(json.dumps(event)) > 18000:
                yield json.dumps({"trace": batch})
                batch = []
            batch.append(event)
        if batch:
            yield json.dumps({"trace": batch})


class LoopGuard:
    """Block consecutive duplicate writes and repeated identical action batches."""

    def __init__(self):
        self.previous = None
        self.repeats = 0
        self.last_write = None

    def observe(self, calls: list) -> bool:
        key = hashlib.sha256(
            json.dumps([c.get("function") for c in calls], sort_keys=True).encode()
        ).digest()
        self.repeats = self.repeats + 1 if key == self.previous else 1
        self.previous = key
        return self.repeats >= 4

    def before(self, name: str, args: dict) -> None:
        key = hashlib.sha256(json.dumps([name, args], sort_keys=True).encode()).digest()
        if name in ("mcp_call", "write_file", "edit_file", "exec_cmd", "ledger_update"):
            if self.last_write == key:
                raise ValueError(
                    "duplicate action suppressed; inspect its prior result"
                )
            self.last_write = key
        else:
            self.last_write = None
