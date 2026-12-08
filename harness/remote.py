"""Validated access to the verbatim transport and task-side scratch."""

from __future__ import annotations

import asyncio
import base64
import json
import posixpath
import shlex
import uuid
from pathlib import Path, PurePosixPath

import taskbridge


class Limited:
    """Gate the four protocol request paths, including paginated MCP."""

    def __init__(self, session):
        self.session = session
        self.slots = asyncio.Semaphore(6)

    async def exec(self, *a, **kw):
        async with self.slots:
            return await self.session.exec(*a, **kw)

    async def read_file(self, *a, **kw):
        async with self.slots:
            return await self.session.read_file(*a, **kw)

    async def write_file(self, *a, **kw):
        async with self.slots:
            return await self.session.write_file(*a, **kw)

    async def http(self, *a, **kw):
        async with self.slots:
            return await self.session.http(*a, **kw)


class Remote:
    def __init__(self, session: taskbridge.Session, scratch: str = "/tmp/ple_scratch"):
        self.io = Limited(session)
        self.root = session.workdir
        self.scratch = scratch
        self.outputs = set()

    def path(self, p: str, write: bool = False) -> str:
        from .task_runtime import excluded

        if not p or "\0" in p or ".." in PurePosixPath(p).parts:
            raise ValueError("invalid path")
        p = posixpath.normpath(posixpath.join(self.root, p))
        if excluded(PurePosixPath(p)):
            raise ValueError("outside project inputs")
        if p.startswith(self.scratch + "/"):
            if (
                write
                and p != self.scratch + "/audit.py"
                and not p.startswith(self.scratch + "/work/")
            ):
                raise ValueError("use work/ for generated scripts or use ledger_update")
        elif write and p not in self.outputs:
            raise ValueError("declare the requested deliverable in ledger_update first")
        elif not (p.startswith(self.root.rstrip("/") + "/") or p in self.outputs):
            raise ValueError("outside supplied workdir")
        return p

    async def setup(self) -> None:
        base = Path(__file__).parent
        for name in (
            "task_runtime.py",
            "task_audit.py",
            "formats.py",
            "write_policy.py",
        ):
            await self.io.write_file(
                self.scratch + "/" + name, (base / name).read_bytes()
            )
        dirs = ["work", "ledger", "logs", "tiles"]
        cmd = shlex.join(["mkdir", "-p", *[self.scratch + "/" + d for d in dirs]])
        await self.checked(cmd)

    async def checked(self, cmd, timeout=120):
        r = await self.io.exec(cmd, timeout_sec=timeout)
        if r.get("exit_code") != 0 or r.get("truncated") or r.get("timed_out"):
            raise taskbridge.TaskError(
                str(r.get("output", ""))[-1500:] or "command failed or truncated"
            )
        return r.get("output", "")

    async def operation(self, op, **args):
        encoded = json.dumps(args, allow_nan=False)
        argfile = None
        spill = None
        try:
            if len(encoded.encode()) > 20000:
                argfile = self.scratch + "/args_" + uuid.uuid4().hex + ".json"
                await self.io.write_file(argfile, encoded)
                encoded = "@" + argfile
            cmd = shlex.join(
                [
                    "python3",
                    "-B",
                    self.scratch + "/task_runtime.py",
                    self.scratch,
                    op,
                    encoded,
                ]
            )
            result = json.loads(await self.checked(cmd, 600))
            if isinstance(result, dict) and result.get("_ple_result"):
                spill = result["_ple_result"]
                if (
                    not spill.startswith(self.scratch + "/result_")
                    or "/" in spill[len(self.scratch) + 1 :]
                ):
                    raise ValueError("unexpected task result path")
                import tempfile

                with tempfile.NamedTemporaryFile(dir="/tmp/harness_state") as f:
                    await self.download(spill, Path(f.name))
                    result = json.loads(Path(f.name).read_bytes())
            return result
        finally:
            remove = [path for path in (argfile, spill) if path]
            if remove and not self.io.session.cancelled.is_set():
                await self.checked(shlex.join(["rm", "-f", "--", *remove]))

    async def slice(self, path: str, offset: int, length: int) -> tuple[bytes, int]:
        if offset < 0 or not 1 <= length <= 48000:
            raise ValueError("range must be positive and at most 48000 bytes")
        r = await self.operation("slice", path=path, offset=offset, length=length)
        return base64.b64decode(r["data"], validate=True), r["size"]

    async def download(self, path: str, local: Path) -> None:
        # Use the file protocol for single transfers; split larger files into
        # task-side slices (no undocumented offset field on read_file).
        size = int(await self.checked(shlex.join(["stat", "-c", "%s", "--", path])))
        if size <= 9_000_000:
            local.write_bytes(await self.io.read_file(path))
        else:
            part = self.scratch + "/work/chunk_" + uuid.uuid4().hex
            try:
                with local.open("wb") as f:
                    for start in range(0, size, 4_000_000):
                        script = "import sys; f=open(sys.argv[1],'rb'); f.seek(int(sys.argv[2])); open(sys.argv[3],'wb').write(f.read(4000000))"
                        await self.checked(
                            shlex.join(
                                ["python3", "-c", script, path, str(start), part]
                            )
                        )
                        f.write(await self.io.read_file(part))
            finally:
                await self.checked(shlex.join(["rm", "-f", part]))
        if local.stat().st_size != size:
            raise ValueError("incomplete file transfer")

    async def command(self, command, timeout_sec=120):
        log = self.scratch + "/logs/cmd_" + uuid.uuid4().hex + ".log"
        cmd = (
            "cd "
            + shlex.quote(self.scratch + "/work")
            + " && PYTHONDONTWRITEBYTECODE=1 TMPDIR="
            + shlex.quote(self.scratch + "/work")
            + " "
            + shlex.join(
                [
                    "python3",
                    "-B",
                    self.scratch + "/write_policy.py",
                    self.scratch + "/work",
                    command,
                ]
            )
            + " >"
            + shlex.quote(log)
            + " 2>&1"
        )
        r = await self.io.exec(cmd, timeout_sec=timeout_sec)
        result = await self.operation("log_info", path=log)
        result.update(exit_code=r["exit_code"], timed_out=r.get("timed_out", False))
        return result
