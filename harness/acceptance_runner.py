"""Track and publish verifiable deliverables independently of model assertions."""

from __future__ import annotations

from copy import deepcopy

from .remote import Remote
from .graph import EvidenceGraph


class Acceptance:
    def __init__(self, remote: Remote, evidence, mutate):
        self.remote, self.evidence, self.mutate = remote, evidence, mutate
        self.incumbent = None
        self.mapping = {}
        self.last = {"verdict": "UNKNOWN", "reason": "No audit has completed."}
        self.findings = []
        self.review_status = None
        self.review_repair = False

    async def run(
        self,
        action: str = "check",
        timeout: int = 45,
        extra_required: tuple[str, ...] = (),
    ) -> dict:
        rows = self.evidence.rows
        files = {r["path"]: deepcopy(r) for r in rows["deliverables"].values()}
        for entity in rows["entities"].values():
            path = entity.get("deliverable")
            if path in files and files[path].get("id_field"):
                files[path].setdefault("expected_ids", []).append(entity["id"])
                if entity.get("fields"):
                    files[path].setdefault("row_rules", {})[entity["id"]] = entity[
                        "fields"
                    ]
        requirements = {
            k: {field: v for field, v in row.items() if field != "status"}
            for k, row in rows["requirements"].items()
        }
        if action != "format":
            if EvidenceGraph(rows).conflicts():
                self.last = {
                    "verdict": "UNKNOWN",
                    "reason": "conflicting exact requirements",
                }
                return self.last
            for row in requirements.values():
                source = rows["sources"].get(row.get("source"), {})
                if source.get("status") in {"superseded", "excluded"} or row.get(
                    "conflict"
                ):
                    self.last = {
                        "verdict": "UNKNOWN",
                        "reason": "resolve conflicting or non-governing requirement "
                        + row["id"],
                    }
                    return self.last
        prior_ids = (self.incumbent or {}).get("required", [])
        report = await self.remote.operation(
            "accept",
            action=action,
            files=files,
            requirements=requirements,
            mapping=self.mapping,
            required=list(
                dict.fromkeys([*rows["requirements"], *prior_ids, *extra_required])
            ),
            review_repair=self.review_repair,
            mutate=self.mutate,
            timeout=max(1, min(timeout, 100)),
        )
        if action == "format":
            return report
        self.last = report
        if "manifest" in self.last:
            self.incumbent = self.last["manifest"]
        return self.last

    async def stage(self, review_repair: bool = False) -> None:
        self.review_repair = review_repair
        self.mapping = await self.remote.operation("accept", action="stage", files={})

    async def restore(self) -> None:
        await self.remote.operation("accept", action="restore", files={})
        self.mapping = {}
        self.review_repair = False
        if self.incumbent:
            self.last = {
                "verdict": "PASS",
                "checks": self.incumbent["checks"],
                "objective": self.incumbent["objective"],
            }

    def summary(self, phase: str, qa: dict | None = None) -> str:
        """Assemble a checkpoint report using serialized evidence and its provenance."""
        rows = self.evidence.rows
        snapshot = self.incumbent or {}
        files = snapshot.get("files", {})
        checks = self.last.get("checks", [])
        passed = {c["id"] for c in checks if c["status"] == "PASS"}
        pending = sorted(set(rows["requirements"]) - passed)
        parts = [phase, "Deliverables"]
        for item in rows["deliverables"].values():
            path = item["path"]
            details = files.get(path)
            parts.append(f"{path} — {item.get('description', 'Requested output')}.")
            if details:
                parts.append(
                    f"The retained copy contains {details['bytes']} bytes. Its SHA-256 digest is {details['sha256']}."
                )
        objective = snapshot.get("objective")
        if objective:
            parts.append(
                f"The accepted {objective['name']} is {objective['value']} {objective['unit']}. The requested objective direction was {objective['direction']}."
            )
        verdict = (
            "UNKNOWN"
            if self.review_status == "UNKNOWN"
            else self.last.get("verdict", "UNKNOWN")
        )
        if qa and qa["verdict"] != "PASS":
            verdict = qa["verdict"]
        parts.append(
            f"The recorded acceptance verdict is {verdict}. The requirement register contains {len(rows['requirements'])} entries. Reopened-file evidence supports {len(set(rows['requirements']) & passed)} of these entries."
        )
        if qa:
            parts.append(
                f"The final path and file-format check returned {qa['verdict']}. {qa.get('reason', '')}"
            )
        if pending:
            parts.append(
                "Requirements still awaiting a successful check include "
                + ", ".join(pending[:15])
                + "."
            )
        if self.last.get("reason"):
            parts.append(self.last["reason"])
        for finding in self.findings[:4]:
            parts.append("Independent review observation: " + str(finding)[:380])
        for decision in list(rows["decisions"].values())[-6:]:
            source = rows["sources"].get(decision.get("source"), {})
            parts.append(
                f"{decision['description']} Recorded against {decision['source']}, revision {source.get('revision') or 'unspecified'}, {decision.get('locator', 'location unspecified')}."
            )
        for item in list(rows["sources"].values())[:10]:
            if item.get("status") in {"governing", "superseded", "amends"}:
                parts.append(
                    f"{item['id']} identifies {item.get('path', item.get('mcp_id', ''))}, revision {item.get('revision') or 'unspecified'}, recorded as {item['status']}."
                )
        for check in checks:
            req = rows["requirements"].get(check["id"], {})
            parts.append(
                f"{check['id']} returned {check['status']}. {req.get('description', '')} The recorded observation was {check['evidence']}. Source {req.get('source', 'unspecified')}, {req.get('locator', 'location unspecified')}."
            )
        if snapshot:
            parts.extend(
                [
                    f"The checkpoint manifest associates {len(files)} serialized file(s) with the requirements in force when the candidate was accepted. File sizes and digests above refer to those exact copies. Subsequent proposals are assessed separately before replacement.",
                    "During acceptance the checker opened the exported deliverables using the paths provided by the verification runner. The runner compared the opened file set with the list of declared outputs and compared the reported check identifiers with the requirement register.",
                    (
                        "The checker was also run against an intact copy and a deliberately damaged copy. Acceptance required the intact copy to pass and the modified copy to produce a different verdict. This tests whether the checker responds to at least one concrete defect in the saved data."
                        if self.mutate
                        else "Mutation checking was disabled for this run. The retained files were assessed using the serialized-file and requirement checks."
                    ),
                    "The verification scope is the set of requirements recovered from the instruction and the supplied project evidence. A requirement omitted from that register has no corresponding acceptance result. Any engineering decision that depends on an unresolved interpretation should be read together with its stated assumption and source location.",
                    "The principal numerical results, where present, are reported in the units attached to their evidence. The accepted file digest can be used to determine whether a later copy is the same version reviewed here. Changing the exported data or a governing revision requires the associated checks to be repeated.",
                    "For review, start with the requested deliverable and follow the cited location to the underlying project evidence. The check identifier connects the recorded observation with the relevant requirement and the accepted file version.",
                ]
            )
        words = 0
        report = []
        for part in parts:
            if not part:
                continue
            n = len(part.split())
            if words + n > 500:
                if not report or words < 300:
                    report.append(" ".join(part.split()[: 500 - words]))
                    words = 500
                continue
            report.append(part)
            words += n
        return "\n\n".join(report)
