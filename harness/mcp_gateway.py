"""Discover task tools once and retrieve schemas only when selected."""

import hashlib
import json
import uuid

import jsonschema
from referencing import Registry
from referencing.exceptions import Unresolvable

from taskbridge import MCPClient

from .search import BM25


class Gateway:
    def __init__(self, remote, state):
        self.remote, self.state = remote, state
        self.clients = {}
        self.catalog = {}
        self.index = BM25()
        (state / "mcp_results").mkdir(exist_ok=True)

    async def initialize(self, servers):
        for s in servers:
            name = s["name"]
            client = MCPClient(self.remote.io, s["url"])
            await client.initialize()
            self.clients[name] = client
            self.catalog[name] = {}
            for t in await client.list_tools():
                self.catalog[name][t["name"]] = t
                self.index.add(
                    (name, t["name"]), name + " " + t["name"] + " " + t["description"]
                )
        (self.state / "mcp_catalog.json").write_text(json.dumps(self.catalog))

    def search(self, query="", server=None, cursor=0):
        keys = self.index.rank(query) if query else sorted(self.index.length)
        if server:
            keys = [k for k in keys if k[0] == server]
        hits = []
        for s, n in keys[cursor : cursor + 10]:
            t = self.catalog[s][n]
            digest = hashlib.sha256(
                json.dumps(t["inputSchema"], sort_keys=True).encode()
            ).hexdigest()
            hits.append(
                dict(
                    server=s,
                    tool_name=n,
                    description=t["description"][:180],
                    schema_hash=digest,
                )
            )
        return {"hits": hits, "next": cursor + 10 if cursor + 10 < len(keys) else None}

    def schema(self, server: str, tool_name: str) -> dict:
        return self.catalog[server][tool_name]["inputSchema"]

    async def call(self, server: str, tool_name: str, arguments: dict) -> dict:
        schema = self.schema(server, tool_name)
        validator = jsonschema.validators.validator_for(schema)
        try:
            validator(schema, registry=Registry()).validate(arguments)
        except Unresolvable as exc:
            raise ValueError("schema contains an unresolved offline reference") from exc
        # A lost response may follow a successful mutation. Never replay it here.
        result = await self.clients[server].call_tool(tool_name, arguments)
        key = uuid.uuid4().hex
        encoded = json.dumps(result, ensure_ascii=False)
        (self.state / "mcp_results" / (key + ".json")).write_text(encoded)
        return {
            "result_handle": key,
            "preview": encoded[:4800],
            "total_chars": len(encoded),
            "isError": bool(result.get("isError")),
        }

    def read(self, key, offset, length):
        import re

        if not re.fullmatch("[0-9a-f]{32}", key):
            raise ValueError("invalid MCP result handle")
        text = (self.state / "mcp_results" / (key + ".json")).read_text()
        return {"text": text[offset : offset + length], "total_chars": len(text)}
