"""Task-side format checks, instrumented audit execution and candidate storage."""

from __future__ import annotations

import csv
from decimal import Decimal, InvalidOperation
import hashlib
import json
import math
import os
import runpy
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path
from zipfile import ZipFile


def digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for buf in iter(lambda: f.read(1048576), b""):
            h.update(buf)
    return h.hexdigest()


def check_table(rows, contract):
    """Enforce optional source-derived bounds independently of the generated audit."""
    fields = contract.get("columns", [])
    if not isinstance(fields, list) or not set(fields) <= set(rows.fieldnames):
        raise ValueError("missing required columns")
    rules = contract.get("row_rules", {})
    objective = contract.get("sum_column")
    total = Decimal(0)

    def number(value):
        try:
            x = Decimal(str(value))
        except InvalidOperation as exc:
            raise ValueError("invalid quantity") from exc
        if not x.is_finite():
            raise ValueError("non-finite quantity")
        return x

    observed = []
    for row in rows:
        if None in row or None in row.values():
            raise ValueError("ragged row")
        if contract.get("id_field"):
            key = row[contract["id_field"]].strip()
            if not key or key in observed:
                raise ValueError("empty or duplicate entity")
            observed.append(key)
            for column, bounds in rules.get(key, {}).items():
                value = row[column].strip()
                if isinstance(bounds, dict):
                    if not bounds or set(bounds) - {"min", "max", "integer"}:
                        raise ValueError("unknown quantity constraint")
                    x = number(value)
                    if bounds.get("integer") and x != x.to_integral_value():
                        raise ValueError(f"{key} {column} requires a whole number")
                    if ("min" in bounds and x < number(bounds["min"])) or (
                        "max" in bounds and x > number(bounds["max"])
                    ):
                        raise ValueError(f"{key} {column} outside allowed range")
                elif value != str(bounds):
                    raise ValueError(f"{key} incorrect {column}")
        if objective:
            total += number(row[objective])
    if set(rules) - set(observed):
        raise ValueError("required rows absent")
    if objective and (
        objective not in rows.fieldnames or not math.isfinite(float(total))
    ):
        raise ValueError("invalid objective column")
    return observed, float(total) if objective else None


def format_check(path, expected_ids=(), id_field=None, contract=None):
    p = Path(path)
    if not p.is_file() or p.is_symlink() or not p.stat().st_size:
        raise ValueError("missing, symlinked or empty output")
    ext = p.suffix.lower()
    observed = []
    formula_cache = {}
    table_sum = None
    if ext in {".xlsx", ".xlsm"}:
        import openpyxl

        with ZipFile(p) as z:
            if z.testzip():
                raise ValueError("damaged workbook archive")
        f = openpyxl.load_workbook(p, read_only=True, data_only=False)
        v = openpyxl.load_workbook(p, read_only=True, data_only=True)
        try:
            for sheet in f:
                column = None
                for i, (row, caches) in enumerate(
                    zip(sheet.iter_rows(), v[sheet.title].iter_rows())
                ):
                    if i == 0 and id_field:
                        column = next(
                            (j for j, c in enumerate(row) if c.value == id_field), None
                        )
                    elif (
                        column is not None
                        and column < len(caches)
                        and caches[column].value is not None
                    ):
                        observed.append(str(caches[column].value))
                    for cell, cached in zip(row, caches):
                        if (
                            cell.data_type == "e"
                            or cached.data_type == "e"
                            or (cell.data_type == "f" and cached.value is None)
                        ):
                            raise ValueError(
                                "error or missing formula cache in "
                                + sheet.title
                                + "!"
                                + cell.coordinate
                            )
                        if cell.data_type == "f":
                            value = cached.value
                            formula_cache[sheet.title + "!" + cell.coordinate] = (
                                value.isoformat()
                                if hasattr(value, "isoformat")
                                else value
                            )
        finally:
            f.close()
            v.close()
    elif ext == ".docx":
        from xml.etree import ElementTree

        with ZipFile(p) as z:
            root = ElementTree.fromstring(z.read("word/document.xml"))
            if not list(root.iter()) or z.testzip():
                raise ValueError("invalid Word document")
            text = " ".join(root.itertext())
            if not text.strip() and not any(
                k.startswith("word/media/") for k in z.namelist()
            ):
                raise ValueError("Word document has no content")
    elif ext in {".csv", ".tsv"}:
        with p.open(encoding="utf-8-sig", newline="") as f:
            rows = csv.DictReader(f, delimiter="\t" if ext == ".tsv" else ",")
            if not rows.fieldnames or len(set(rows.fieldnames)) != len(rows.fieldnames):
                raise ValueError("missing or duplicate headers")
            if (id_field and id_field not in rows.fieldnames) or not all(
                h.strip() for h in rows.fieldnames
            ):
                raise ValueError("missing identifier or blank header")
            observed, table_sum = check_table(rows, contract or {"id_field": id_field})
    elif ext == ".json":
        with p.open() as f:

            def invalid(s):
                raise ValueError("non-finite JSON " + s)

            json.load(f, parse_constant=invalid)
    elif ext == ".ifc":
        import ifcopenshell
        import ifcopenshell.geom

        d = ifcopenshell.open(str(p))
        roots = list(d.by_type("IfcRoot"))
        ids = [x.GlobalId for x in roots]
        if not d.by_type("IfcProject") or len(ids) != len(set(ids)):
            raise ValueError("invalid IFC project or duplicate GlobalId")
        shapes = [e for e in d.by_type("IfcProduct") if e.Representation]
        if not shapes:
            raise ValueError("no geometric representations")
        for e in shapes:
            ifcopenshell.geom.create_shape(ifcopenshell.geom.settings(), e)
        observed = ids
    elif ext == ".dxf":
        import ezdxf

        d = ezdxf.readfile(p)
        if d.audit().has_errors or len(d.modelspace()) == 0:
            raise ValueError("DXF failed structural audit or has empty modelspace")
        observed = [str(e.dxf.handle) for e in d.modelspace()]
    elif ext == ".pdf":
        try:
            import pymupdf
        except ImportError:
            import fitz as pymupdf
        with pymupdf.open(p) as d:
            if not d.page_count or d.needs_pass:
                raise ValueError("invalid or encrypted PDF")
            for page in d:
                page.get_text()
    if expected_ids and (
        len(observed) != len(set(observed))
        or set(observed) != set(map(str, expected_ids))
    ):
        raise ValueError("serialized IDs disagree with required entity set")
    return {
        "bytes": p.stat().st_size,
        "sha256": digest(p),
        "_formula_cache": formula_cache,
        "_table_sum": table_sum,
    }


def child():
    from write_policy import restrict_writes

    restrict_writes(Path(os.environ["TMPDIR"]))
    mapping = json.loads(os.environ["PLE_FILES"])
    opened = set()
    paths = {os.path.realpath(v): k for k, v in mapping.items()}

    def track(event, args):
        if event == "open" and isinstance(args[0], (str, bytes)):
            key = paths.get(os.path.realpath(os.fsdecode(args[0])))
            if key and not args[2] & (os.O_WRONLY | os.O_RDWR):
                opened.add(key)

    sys.addaudithook(track)
    # Generated check exposes check(files) -> dict. Its inputs are canonical
    # deliverable paths mapped to actual serialized candidates, including mutants.
    result = runpy.run_path(sys.argv[2])["check"](mapping)
    Path(sys.argv[3]).write_text(
        json.dumps({"report": result, "opened": sorted(opened)}, allow_nan=False)
    )


def evaluate(scratch, mapping, required, timeout):
    env = {
        **os.environ,
        "PLE_FILES": json.dumps(mapping),
        "PYTHONDONTWRITEBYTECODE": "1",
        "TMPDIR": str(scratch / "work"),
    }
    with (
        tempfile.NamedTemporaryFile(dir=scratch / "work") as result_file,
        tempfile.TemporaryFile(dir=scratch) as log,
    ):
        proc = subprocess.run(
            [
                sys.executable,
                "-B",
                __file__,
                "child",
                str(scratch / "audit.py"),
                result_file.name,
            ],
            cwd=scratch / "work",
            env=env,
            stdout=log,
            stderr=log,
            timeout=timeout,
            check=False,
        )
        if proc.returncode or not Path(result_file.name).stat().st_size:
            log.seek(0, 2)
            log.seek(max(0, log.tell() - 1000))
            return {
                "verdict": "UNKNOWN",
                "reason": "audit exception or empty output: "
                + log.read().decode(errors="replace"),
            }
        obj = json.load(result_file)
    r = obj["report"]
    if not isinstance(r, dict):
        return {
            "verdict": "UNKNOWN",
            "reason": "checker must return an evidence object",
        }
    objective = r.get("objective")
    if objective is not None and not (
        isinstance(objective, dict)
        and objective.get("direction") in {"min", "max", "integer"}
        and isinstance(objective.get("name"), str)
        and objective["name"].strip()
        and isinstance(objective.get("unit"), str)
        and objective["unit"].strip()
        and type(objective.get("value")) in (float, int)
        and math.isfinite(objective["value"])
    ):
        return {
            "verdict": "UNKNOWN",
            "reason": "invalid objective name, unit, direction or value",
        }
    checks = r.get("checks", [])
    if (
        not isinstance(checks, list)
        or not checks
        or not all(
            isinstance(c, dict)
            and c.get("status") in ("PASS", "FAIL", "UNKNOWN")
            and isinstance(c.get("id"), str)
            and c["id"].strip()
            and c.get("evidence")
            for c in checks
        )
    ):
        return {"verdict": "UNKNOWN", "reason": "missing or malformed check evidence"}
    if len({c["id"] for c in checks}) != len(checks):
        return {"verdict": "UNKNOWN", "reason": "duplicate check identifiers"}
    result = dict(
        checks=checks, objective=r.get("objective"), recomputed=r.get("recomputed", {})
    )
    if any(c["status"] == "FAIL" for c in checks):
        return {**result, "verdict": "FAIL"}
    if (
        set(obj["opened"]) != set(mapping)
        or not set(required) <= set(c["id"] for c in checks)
        or any(c["status"] != "PASS" for c in checks)
    ):
        return {
            **result,
            "verdict": "UNKNOWN",
            "reason": "unread files, uncovered requirements or unresolved checks",
        }
    return {**result, "verdict": "PASS"}


def mutation(scratch, mapping, required, timeout):
    base = scratch / "mut_test"
    with tempfile.TemporaryDirectory(dir=base) as tmp:
        copies = {}
        for i, (key, path) in enumerate(mapping.items()):
            copy = Path(tmp) / (str(i) + "_" + Path(path).name)
            shutil.copy2(path, copy)
            copies[key] = str(copy)
        control = evaluate(scratch, copies, required, timeout)
        if control["verdict"] != "PASS":
            raise ValueError("intact mutation control did not pass on the copied paths")
        probes = []
        for key, victim in copies.items():
            p = Path(victim)
            if p.suffix.lower() in (".csv", ".tsv"):
                sep = "\t" if p.suffix.lower() == ".tsv" else ","
                with p.open(newline="", encoding="utf-8-sig") as f:
                    rows = list(csv.reader(f, delimiter=sep))
                if len(rows) > 1:
                    probes.append((key, "missing row", rows[:-1], sep))
                    for col, title in enumerate(rows[0]):
                        if title.casefold() in {"quantity", "qty", "count"} and all(
                            v[col].strip().isdigit() and int(v[col]) > 0
                            for v in rows[1:]
                        ):
                            changed = [r.copy() for r in rows]
                            changed[1][col] = "-1"
                            probes.append((key, "negative count", changed, sep))
                            break
                    continue
            probes.append((key, "missing file", None, None))
        # Bound subprocess cost. Every probe starts from an intact copy.
        tested = []
        for key, label, rows, sep in probes[:3]:
            p = Path(copies[key])
            if rows is None:
                p.unlink()
            else:
                with p.open("w", newline="") as f:
                    csv.writer(f, delimiter=sep).writerows(rows)
            outcome = evaluate(scratch, copies, required, timeout)
            tested.append({"fault": label, "verdict": outcome["verdict"]})
            if outcome["verdict"] != "FAIL":
                return {**outcome, "mutations": tested}
            shutil.copy2(mapping[key], p)
        return {"verdict": "FAIL", "mutations": tested}


def publish(source, target, checksum):
    """Replace one file atomically on the destination filesystem."""
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as tmp:
        staged = Path(tmp.name)
    try:
        shutil.copy2(source, staged)
        if digest(staged) != checksum:
            raise ValueError("staged checksum mismatch")
        staged.replace(target)
    finally:
        staged.unlink(missing_ok=True)


def operate(scratch, a):
    for name in ("mut_test", "incumbent", "candidate"):
        (scratch / name).mkdir(exist_ok=True)
    pointer = scratch / "incumbent" / "current.json"
    prior = json.loads(pointer.read_text()) if pointer.exists() else None
    files = a["files"]
    action = a["action"]
    if action == "restore":
        if prior:
            for key, meta in prior["files"].items():
                source = Path(prior["folder"]) / meta["slot"]
                if digest(source) != meta["sha256"]:
                    raise ValueError("incumbent checksum mismatch")
            for key, meta in prior["files"].items():
                if (
                    Path(key).is_symlink()
                    or not Path(key).is_file()
                    or digest(key) != meta["sha256"]
                ):
                    publish(Path(prior["folder"]) / meta["slot"], key, meta["sha256"])
        return {"incumbent": prior}
    if action == "stage":
        if not prior:
            raise ValueError("no incumbent")
        mapping = {}
        for k, m in prior["files"].items():
            dest = scratch / "candidate" / m["slot"]
            shutil.copy2(Path(prior["folder"]) / m["slot"], dest)
            mapping[k] = str(dest)
        return mapping
    mapping = a.get("mapping") or {p: p for p in files}
    if not mapping:
        return {"verdict": "UNKNOWN", "reason": "no declared deliverables"}
    if set(files) != set(mapping):
        return {"verdict": "UNKNOWN", "reason": "candidate scope changed"}
    if (
        prior
        and action == "promote"
        and not set(prior["required"]) <= set(a["required"])
    ):
        return {
            "verdict": "FAIL",
            "reason": "candidate removed an accepted requirement",
        }
    if prior and action == "promote":
        if not a.get("mapping"):
            return {
                "verdict": "FAIL",
                "reason": "replacement requires a staged candidate",
            }
        for kind in ("contracts", "requirements"):
            previous = prior.get(kind, {})
            current = files if kind == "contracts" else a.get(kind, {})
            if any(current.get(k) != v for k, v in previous.items()):
                return {"verdict": "FAIL", "reason": "changed accepted " + kind}
    metadata = {}
    totals = {}
    for key, path in mapping.items():
        try:
            metadata[key] = format_check(
                path,
                files[key].get("expected_ids", []),
                files[key].get("id_field"),
                files[key],
            )
            amount = metadata[key].pop("_table_sum")
            if amount is not None:
                totals[key] = amount
        except (
            Exception
        ) as exc:  # Format-specific parsers may reject malformed documents.
            return {
                "verdict": "UNKNOWN" if isinstance(exc, ImportError) else "FAIL",
                "reason": str(exc),
                "path": key,
            }
    caches = {key: value.pop("_formula_cache", {}) for key, value in metadata.items()}
    if action == "format":
        return {"verdict": "PASS", "files": metadata}
    if not a["required"] or not (scratch / "audit.py").is_file():
        return {"verdict": "UNKNOWN", "reason": "requirements or audit.py missing"}
    try:
        report = evaluate(scratch, mapping, a["required"], a["timeout"])
        expected = report.pop("recomputed", {})
        if totals and report["verdict"] == "PASS":
            objective = report.get("objective")
            if not objective or not math.isclose(
                math.fsum(totals.values()),
                objective["value"],
                rel_tol=1e-10,
                abs_tol=1e-10,
            ):
                return {
                    "verdict": "FAIL",
                    "reason": "reported objective disagrees with serialized total",
                }
        if report["verdict"] == "PASS":
            for key, values in caches.items():
                for cell, cached in values.items():
                    rebuilt = (
                        expected.get(key, {}).get(cell)
                        if isinstance(expected, dict)
                        and isinstance(expected.get(key), dict)
                        else None
                    )
                    if rebuilt is None:
                        report = {
                            "verdict": "UNKNOWN",
                            "reason": f"formula needs independent recomputation: {key} {cell}",
                        }
                        break
                    matches = (
                        math.isclose(rebuilt, cached, rel_tol=1e-8, abs_tol=1e-10)
                        if type(rebuilt) in (int, float)
                        and type(cached) in (int, float)
                        else type(rebuilt) is type(cached) and rebuilt == cached
                    )
                    if not matches:
                        report = {
                            "verdict": "FAIL",
                            "reason": f"stale formula cache: {key} {cell}",
                        }
                        break
                if report["verdict"] != "PASS":
                    break
        if report["verdict"] == "PASS" and any(
            digest(path) != metadata[key]["sha256"] for key, path in mapping.items()
        ):
            report = {
                "verdict": "FAIL",
                "reason": "generated audit modified a candidate",
            }
        if report["verdict"] == "PASS" and a["mutate"]:
            mutant = mutation(scratch, mapping, a["required"], a["timeout"])
            if mutant["verdict"] == "UNKNOWN":
                report = {
                    "verdict": "UNKNOWN",
                    "reason": "mutated-file evaluation was inconclusive",
                }
            elif mutant["verdict"] == "PASS":
                report = {
                    "verdict": "FAIL",
                    "reason": "generated audit accepted an intentionally corrupted deliverable",
                }
            report["mutations"] = mutant["mutations"]
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        ArithmeticError,
        subprocess.TimeoutExpired,
    ) as exc:
        report = {"verdict": "UNKNOWN", "reason": str(exc)}
    (scratch / "checks.json").write_text(json.dumps(report))
    if report["verdict"] != "PASS" or action != "promote":
        return report
    if prior and a.get("mapping") and not a.get("review_repair"):
        if digest(scratch / "audit.py") != prior.get("audit_sha256"):
            return {
                "verdict": "FAIL",
                "reason": "optimization changed the accepted verifier",
            }
        old = prior.get("objective")
        new = report.get("objective")
        if (
            not isinstance(old, dict)
            or not isinstance(new, dict)
            or not old.get("name")
            or old.get("name") != new.get("name")
            or old.get("direction") != new.get("direction")
            or old.get("unit") != new.get("unit")
        ):
            return {"verdict": "UNKNOWN", "reason": "objective incomparable"}
        direction = new["direction"]
        if direction not in {"min", "max", "integer"} or not all(
            isinstance(v, (int, float)) and math.isfinite(v)
            for v in (old.get("value"), new.get("value"))
        ):
            return {"verdict": "UNKNOWN", "reason": "invalid objective"}
        improved = (
            new["value"] < old["value"]
            if direction == "min"
            else new["value"] > old["value"]
        )
        if not improved or not set(prior["required"]) <= set(a["required"]):
            return {
                "verdict": "FAIL",
                "reason": "no feasible objective improvement or coverage regression",
            }
    folder = scratch / "incumbent" / uuid.uuid4().hex
    folder.mkdir()
    for i, (key, path) in enumerate(mapping.items()):
        slot = str(i) + "_" + Path(key).name
        shutil.copy2(path, folder / slot)
        if digest(folder / slot) != metadata[key]["sha256"]:
            return {"verdict": "FAIL", "reason": "snapshot changed after audit"}
        metadata[key]["slot"] = slot
    manifest = dict(
        audit_sha256=digest(scratch / "audit.py"),
        files=metadata,
        required=a["required"],
        contracts=files,
        requirements=a.get("requirements", {}),
        checks=report["checks"],
        objective=report.get("objective"),
        folder=str(folder),
    )
    (folder / "candidate_manifest.json").write_text(json.dumps(manifest))
    if a.get("mapping"):
        try:
            for key, meta in metadata.items():
                publish(folder / meta["slot"], key, meta["sha256"])
        except (OSError, ValueError):
            if prior:
                operate(scratch, {"action": "restore", "files": {}})
            raise
    temp = pointer.with_suffix(".tmp")
    temp.write_text(json.dumps(manifest))
    temp.replace(pointer)
    (scratch / "candidate_manifest.json").write_text(json.dumps(manifest))
    if prior:
        shutil.rmtree(prior["folder"])
    return {**report, "manifest": manifest}


if __name__ == "__main__" and sys.argv[1] == "child":
    child()
