"""Task-local document index, append-only ledgers, and visual crops."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import sqlite3
import sys
import tempfile
from pathlib import Path

from taskbridge import Cancelled

from . import formats
from .graph import EvidenceGraph
from .search import BM25, terms


class Evidence:
    def __init__(self, remote, state: Path, authority: bool):
        self.remote, self.state, self.authority = remote, state, authority
        self.docs = {}
        self.cache = {}
        self.rows = {
            k: {}
            for k in (
                "sources",
                "requirements",
                "entities",
                "decisions",
                "deliverables",
            )
        }
        self.db = sqlite3.connect(state / "evidence.db")
        self.db.execute(
            "create table chunks(id integer primary key,doc text,loc text,body text)"
        )
        self.fallback = None
        try:
            self.db.execute("create virtual table search using fts5(doc,loc,body)")
        except sqlite3.OperationalError:
            self.fallback = BM25()

    def add(self, doc, loc, body):
        key = self.db.execute(
            "insert into chunks(doc,loc,body) values(?,?,?)", (doc, loc, body)
        ).lastrowid
        if self.fallback is not None:
            self.fallback.add(key, " ".join((doc, loc, body)))
        else:
            self.db.execute(
                "insert into search(rowid,doc,loc,body) values(?,?,?,?)",
                (key, doc, loc, body),
            )

    async def initialize(self):
        r = self.remote
        await r.operation("inventory", root=r.root)
        inventory = self.state / "inventory.json"
        await r.download(r.scratch + "/inventory.json", inventory)
        inv = json.loads(inventory.read_text())
        self.capabilities = inv["capabilities"]
        self.docs = {d["id"]: d for d in inv["files"]}
        for kind in self.rows:
            await r.io.write_file(r.scratch + "/ledger/" + kind + ".jsonl", "")
        for key, d in self.docs.items():
            initial = dict(
                id=key,
                path=d["path"],
                sha256=d["sha256"],
                status="unread",
                revision=None,
                edges=[],
            )
            self.rows["sources"][key] = initial
            self.add(key, "inventory", d["path"])
        await r.io.write_file(
            r.scratch + "/ledger/sources.jsonl",
            "".join(json.dumps(s) + "\n" for s in self.rows["sources"].values()),
        )
        for key, d in self.docs.items():
            try:
                await self.index_file(key, d)
            except Cancelled:
                raise
            except (
                Exception
            ) as e:  # Third-party format parsers have distinct failure types.
                self.add(key, "extraction failure", str(e)[:1000])
        self.db.commit()

    async def index_file(self, key, d):
        if d["ext"] in {".ifc", ".dxf"}:
            dest = self.remote.scratch + "/work/" + key + ".jsonl"
            await self.remote.operation("extract", path=d["path"], dest=dest)
            with tempfile.NamedTemporaryFile(dir=self.state) as f:
                local = Path(f.name)
                await self.remote.download(dest, local)
                with local.open() as inp:
                    for line in inp:
                        loc, body = json.loads(line)
                        self.add(key, loc, body)
            return
        if d["size"] > 320_000_000:
            self.add(key, "oversize", "inspect in task container with exec_cmd")
            return
        with tempfile.NamedTemporaryFile(suffix=d["ext"], dir=self.state) as f:
            p = Path(f.name)
            await self.remote.download(d["path"], p)
            with p.open("rb") as src:
                if hashlib.file_digest(src, "sha256").hexdigest() != d["sha256"]:
                    raise ValueError("document changed during extraction")
            # A slow native parser must not block the session's cancellation reader.
            worker = await asyncio.create_subprocess_exec(
                sys.executable,
                "-B",
                str(Path(formats.__file__)),
                str(p),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )

            async def errors():
                tail = b""
                while piece := await worker.stderr.read(8192):
                    tail = (tail + piece)[-1000:]
                return tail.decode(errors="replace")

            err = asyncio.create_task(errors())
            try:
                async with asyncio.timeout(90):
                    async for line in worker.stdout:
                        loc, body = json.loads(line)
                        self.add(key, loc, body)
                    if await worker.wait():
                        raise ValueError("document parse failed: " + await err)
            finally:
                if worker.returncode is None:
                    worker.kill()
                    await worker.stdout.read()
                await worker.wait()
                await err

    def search(self, query="", cursor=0, mode="graph"):
        if mode == "lexical" or not query.strip() or cursor or not self.authority:
            return self.lexical(query, cursor)
        raw = self.lexical(query)
        sources = self.rows["sources"]
        if not any(
            r.get("edges") or r.get("status") in ("excluded", "superseded")
            for r in sources.values()
        ):
            return raw
        hits = raw["hits"]
        current = [
            h
            for h in hits
            if sources.get(h["doc"], {}).get("status") not in ("excluded", "superseded")
        ]
        if mode == "current":
            return {"hits": current, "next": raw["next"]}
        graph = EvidenceGraph(self.rows)
        seeds = list(dict.fromkeys(h["doc"] for h in hits))
        paths = graph.expand(seeds, query)
        found = []
        for doc, path in paths.items():
            hit = next(
                (h for h in current if h["doc"] == doc and h["locator"] != "inventory"),
                None,
            )
            if hit is None:
                row = self.db.execute(
                    "select id from chunks where doc=? order by (loc='inventory'),id limit 1",
                    (doc,),
                ).fetchone()
                if row is None:
                    continue
                hit = self.read(row[0], 0, 360)
            found.append({**hit, "via": path, "revision": sources[doc].get("revision")})
        used = {h["id"] for h in found}
        found.extend(h for h in current if h["id"] not in used)
        return {
            "hits": found[:8],
            "next": raw["next"],
            "conflicts": graph.conflicts()[:5],
        }

    def lexical(self, query="", cursor=0):
        if not query.strip():
            ids = [
                r[0]
                for r in self.db.execute(
                    "select id from chunks order by id limit 9 offset ?", (cursor,)
                )
            ]
        elif self.fallback is not None:
            ids = self.fallback.rank(query)[cursor : cursor + 9]
        else:
            phrases = sorted(set(terms(query)))[:32]
            if not phrases:
                return {"hits": [], "next": None}
            expr = " OR ".join('"' + x.replace('"', '""') + '"' for x in phrases)
            ids = [
                r[0]
                for r in self.db.execute(
                    "select rowid from search where search match ? order by rank limit 9 offset ?",
                    (expr, cursor),
                )
            ]
        hits = [self.read(i, 0, 360) for i in ids[:8]]
        return {"hits": hits, "next": cursor + 8 if len(ids) > 8 else None}

    def read(self, id, offset=0, length=6000):
        row = self.db.execute(
            "select doc,loc,body from chunks where id=?", (id,)
        ).fetchone()
        if row is None:
            raise ValueError("unknown evidence chunk")
        doc, loc, body = row
        return dict(
            id=id,
            doc=doc,
            locator=loc,
            text=body[offset : offset + length],
            total=len(body),
        )

    async def tile(self, id, page, bbox=None, dpi=140):
        d = self.docs[id]
        if d["ext"] != ".pdf":
            raise ValueError("drawing_view expects a PDF document")
        key = hashlib.sha256(
            json.dumps([d["sha256"], page, bbox, dpi]).encode()
        ).hexdigest()
        if key not in self.cache:
            r = self.remote
            dest = r.scratch + "/tiles/" + key + ".png"
            args = dict(path=d["path"], page=page, bbox=bbox, dpi=dpi, dest=dest)
            if self.capabilities.get("pymupdf"):
                meta = await r.operation("render", **args)
            else:
                with tempfile.NamedTemporaryFile(dir=self.state, suffix=".pdf") as f:
                    src = Path(f.name)
                    await r.download(d["path"], src)
                    out = self.state / (key + ".png")
                    meta = formats.render(src, page, bbox, dpi, out)
                    await r.io.write_file(dest, out.read_bytes())
                    out.unlink()
            self.cache[key] = (meta, dest)
        meta, dest = self.cache[key]
        data = await self.remote.io.read_file(dest)
        return {**meta, "tile": key, "document": id}, {
            "type": "image_url",
            "image_url": {
                "url": "data:image/png;base64," + base64.b64encode(data).decode()
            },
        }

    async def update(self, kind, record):
        if (
            kind not in self.rows
            or not isinstance(record.get("id"), str)
            or not record["id"].strip()
        ):
            raise ValueError("ledger requires a valid kind and nonempty id")
        if kind == "sources" and not self.authority:
            if record["id"] not in self.docs and record.get("mcp_id"):
                basic = {
                    "id": record["id"],
                    "mcp_id": record["mcp_id"],
                    "status": "unread",
                }
                await self.remote.io.write_file(
                    self.remote.scratch + "/ledger/sources.jsonl",
                    json.dumps(basic) + "\n",
                    append=True,
                )
                self.rows["sources"][record["id"]] = basic
            return {"ignored": "authority ledger disabled"}
        if kind == "sources":
            if record["id"] not in self.docs and not record.get("mcp_id"):
                raise ValueError("unknown document; use mcp_id for an app object")
            if not isinstance(record.get("edges", []), list):
                raise ValueError("edges must be a list")
            for edge in record.get("edges", []):
                if (
                    not isinstance(edge, dict)
                    or edge.get("target") not in self.rows["sources"]
                    or not edge.get("scope")
                ):
                    raise ValueError(
                        "authority edge needs a known target id and explicit scope"
                    )
            if record.get("status") not in {
                "governing",
                "superseded",
                "amends",
                "unread",
                "excluded",
            }:
                raise ValueError("invalid source status")
        if kind in {"requirements", "entities", "decisions"}:
            if not record.get("source") or not record.get("description"):
                raise ValueError("provide source and description")
            sid = record["source"]
            if sid != "instruction" and sid not in self.rows["sources"]:
                raise ValueError("unknown source id")
        if kind == "requirements":
            if record.get("severity") not in {"hard_candidate", "soft"} or record.get(
                "status", "UNKNOWN"
            ) not in {"PASS", "FAIL", "UNKNOWN"}:
                raise ValueError("require severity and valid tri-state status")
            if not record.get("scope") or not record.get("locator"):
                raise ValueError("atomic requirement needs scope and source locator")
        if kind == "deliverables":
            import posixpath

            path = posixpath.normpath(posixpath.join(self.remote.root, record["path"]))
            self.remote.path(path)
            if path.startswith(self.remote.scratch + "/"):
                raise ValueError("deliverable must be a requested project output")
            record = {**record, "path": path}
            previous = self.rows[kind].get(record["id"], {})
            if previous.get("path", path) != path or any(
                r["path"] == path and k != record["id"]
                for k, r in self.rows[kind].items()
            ):
                raise ValueError(
                    "output id and path must have a stable one-to-one mapping"
                )
            self.remote.outputs.add(path)
        prior = self.rows[kind].get(record["id"], {})
        new = {**prior, **record}
        await self.remote.io.write_file(
            self.remote.scratch + "/ledger/" + kind + ".jsonl",
            json.dumps(new) + "\n",
            append=True,
        )
        self.rows[kind][record["id"]] = new
        return {"stored": record["id"]}
