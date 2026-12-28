"""Bounded evidence traversal over the current task ledger, without model inference."""

from __future__ import annotations
from collections import defaultdict, deque
import re


class EvidenceGraph:
    def __init__(self, rows: dict):
        self.sources = rows["sources"]
        self.links: dict[str, list[tuple[str, str, str]]] = defaultdict(list)
        self.requirements: dict[str, list[dict]] = defaultdict(list)
        self.outputs: dict[str, set[str]] = defaultdict(set)
        for sid, doc in self.sources.items():
            for edge in doc.get("edges", []):
                target = edge.get("target")
                field = edge.get("relation")
                scope = str(edge.get("scope", ""))
                if target not in self.sources or not scope:
                    continue
                if field in ("requires", "depends_on", "references"):
                    self.links[sid].append((target, field, scope))
                elif field in ("supersedes", "amends"):
                    self.links[target].append((sid, field, scope))
        for req in rows.get("requirements", {}).values():
            self.requirements[str(req.get("component", req.get("scope")))].append(req)
        for entity in rows.get("entities", {}).values():
            if entity.get("deliverable"):
                self.outputs[entity["id"]].add(str(entity["deliverable"]))

    def impact(self, component: str) -> dict:
        reqs = self.requirements.get(component, [])
        return {
            "requirements": [r["id"] for r in reqs],
            "sources": sorted({r["source"] for r in reqs}),
            "deliverables": sorted(self.outputs.get(component, set())),
        }

    def conflicts(self) -> list[list[str]]:
        """Only explicit exact constraints on the same property and units are comparable."""
        result = []
        for reqs in self.requirements.values():
            groups: dict[tuple, list[dict]] = defaultdict(list)
            for r in reqs:
                if (
                    r.get("operator") == "eq"
                    and r.get("property")
                    and "threshold" in r
                    and self.sources.get(r["source"], {}).get("status")
                    not in ("superseded", "excluded")
                ):
                    groups[
                        (str(r["property"]), str(r.get("unit")), str(r.get("scope")))
                    ].append(r)
            for group in groups.values():
                if any(r["threshold"] != group[0]["threshold"] for r in group[1:]):
                    result.append([r["id"] for r in group])
        return result

    def expand(
        self, seeds: list[str], query: str, depth: int = 2, limit: int = 12
    ) -> dict[str, list[str]]:
        """Return ordered source IDs and provenance paths. Partial amendments never erase originals."""
        paths: dict[str, list[str]] = {}
        queue = deque((s, [s], 0) for s in seeds)
        seen = set()
        while queue and len(paths) < limit:
            sid, path, hops = queue.popleft()
            if sid in seen or sid not in self.sources:
                continue
            seen.add(sid)
            state = self.sources[sid].get("status")
            if state == "excluded":
                continue
            if state != "superseded":
                paths[sid] = path
            if hops >= depth:
                continue
            for target, relation, scope in self.links.get(sid, []):
                if scope.casefold() not in ("all", "*") and not re.search(
                    r"(?<![\w-])" + re.escape(scope) + r"(?![\w-])", query, re.I
                ):
                    continue
                queue.append((target, [*path, relation, target], hops + 1))
        return paths
