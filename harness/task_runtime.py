"""Stdlib commands run inside the isolated task container. No provider access."""

from __future__ import annotations

import base64
import hashlib
import importlib.util
import json
import os
import shutil
import sys
from pathlib import Path

SKIP = {
    ".git",
    "__pycache__",
    "artifacts",
    "artifact",
    "dev_artifacts",
    "dev-artifacts",
    "verifier",
    "graders",
}


def excluded(path):
    return any(part.lower() in SKIP for part in path.parts)


def inventory(root, scratch):
    packages = "numpy scipy pandas openpyxl ifcopenshell ezdxf shapely pymupdf pdfplumber docx PIL pint".split()
    capabilities = {p: importlib.util.find_spec(p) is not None for p in packages}
    capabilities.update(
        {p: bool(shutil.which(p)) for p in ("libreoffice", "tesseract", "pdftotext")}
    )
    import subprocess

    capabilities["scratch_write_policy"] = (
        subprocess.run(
            [
                sys.executable,
                "-B",
                str(scratch / "write_policy.py"),
                str(scratch / "work"),
                "--probe",
            ]
        ).returncode
        == 0
    )
    files = []
    for directory, dirs, names in os.walk(root):
        dirs[:] = sorted(
            d
            for d in dirs
            if not excluded(Path(d)) and not (Path(directory) / d).is_symlink()
        )
        for name in sorted(names):
            path = Path(directory) / name
            if (
                excluded(path.relative_to(root))
                or path.is_symlink()
                or not path.is_file()
            ):
                continue
            with path.open("rb") as f:
                digest = (
                    hashlib.file_digest(f, "sha256").hexdigest()
                    if hasattr(hashlib, "file_digest")
                    else hash_stream(f)
                )
            files.append(
                dict(
                    id=f"D{len(files) + 1:04}",
                    path=str(path),
                    size=path.stat().st_size,
                    ext=path.suffix.lower(),
                    sha256=digest,
                )
            )
    (scratch / "inventory.json").write_text(
        json.dumps(dict(files=files, capabilities=capabilities))
    )
    return {"files": len(files)}


def hash_stream(f):
    h = hashlib.sha256()
    for buf in iter(lambda: f.read(1048576), b""):
        h.update(buf)
    return h.hexdigest()


def main():
    scratch = Path(sys.argv[1])
    op = sys.argv[2]
    raw = sys.argv[3]
    a = json.loads(Path(raw[1:]).read_bytes() if raw.startswith("@") else raw)
    if op == "inventory":
        result = inventory(Path(a["root"]), scratch)
    elif op == "ledger_snapshot":
        ledgers = {}
        for kind in (
            "sources",
            "requirements",
            "entities",
            "decisions",
            "deliverables",
        ):
            rows = {}
            for line in (
                (scratch / "ledger" / (kind + ".jsonl")).read_text().splitlines()
            ):
                row = json.loads(line)
                rows[row["id"]] = row
            ledgers[kind] = rows
        for row in (
            list(ledgers["requirements"].values())
            + list(ledgers["entities"].values())
            + list(ledgers["decisions"].values())
        ):
            if (
                row["source"] != "instruction"
                and row["source"] not in ledgers["sources"]
            ):
                raise ValueError("ledger references missing source")
        result = {}
        for kind, rows in ledgers.items():
            keep = []
            remaining = a["limit"] // len(ledgers)
            for value in reversed(list(rows.values())):
                if not a["authority"] and kind == "sources":
                    value = {
                        k: v for k, v in value.items() if k in {"id", "path", "mcp_id"}
                    }
                used = len(json.dumps(value))
                if used <= remaining:
                    keep.append(value)
                    remaining -= used
            result[kind] = {
                "records": list(reversed(keep)),
                "total": len(rows),
                "omitted": len(rows) - len(keep),
            }
    elif op == "slice":
        p = Path(a["path"])
        with p.open("rb") as f:
            f.seek(a["offset"])
            data = f.read(a["length"])
        result = dict(data=base64.b64encode(data).decode(), size=p.stat().st_size)
    elif op == "find":
        import mmap

        path = Path(a["path"])
        length = min(a["length"], 12000)
        hit = -1
        text = ""
        with path.open("rb") as file:
            if path.stat().st_size:
                with mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ) as view:
                    hit = view.find(a["query"].encode(), a["offset"])
                    if hit >= 0:
                        text = view[hit : hit + length].decode(errors="replace")
        result = {
            "offset": hit,
            "text": text,
            "next": hit + len(a["query"].encode()) if hit >= 0 else None,
        }
    elif op == "extract":
        from formats import chunks

        with open(a["dest"], "w", encoding="utf-8") as f:
            for loc, text in chunks(Path(a["path"])):
                f.write(json.dumps([loc, text], ensure_ascii=False) + "\n")
        result = {"bytes": Path(a["dest"]).stat().st_size}
    elif op == "render":
        from formats import render

        result = render(a["path"], a["page"], a.get("bbox"), a["dpi"], a["dest"])
    elif op == "publish":
        src = Path(a["source"])
        if (
            src.is_symlink()
            or not src.resolve().is_relative_to((scratch / "work").resolve())
            or not src.is_file()
        ):
            raise ValueError("copy_from must name a regular file inside scratch/work")
        dest = Path(a["path"])
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dest)
        result = {"bytes": dest.stat().st_size}
    elif op == "replace":
        p = Path(a["path"])
        old = a["old"]
        text = p.read_text()
        if not old or text.count(old) != 1:
            raise ValueError("edit requires one unambiguous occurrence")
        target = scratch / "edit.tmp"
        target.write_text(text.replace(old, a["new"], 1))
        shutil.copyfile(target, p)
        result = {"size": p.stat().st_size}
    elif op == "log_info":
        p = Path(a["path"])
        with p.open("rb") as f:
            preview = f.read(4000).decode(errors="replace")
        result = dict(byte_count=p.stat().st_size, preview=preview, log_path=str(p))
    elif op == "accept":
        from task_audit import operate

        result = operate(scratch, a)
    else:
        raise ValueError("unknown operation")
    encoded = json.dumps(result, ensure_ascii=True)
    if len(encoded) > 70000:
        import uuid

        spill = scratch / ("result_" + uuid.uuid4().hex + ".json")
        spill.write_text(encoded)
        print(json.dumps({"_ple_result": str(spill)}))
    else:
        print(encoded)


if __name__ == "__main__":
    main()
