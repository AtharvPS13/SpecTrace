"""Call task helpers directly to exercise serialization boundaries under coverage."""

import asyncio
import hashlib
import json
import sys
from types import SimpleNamespace
from zipfile import ZipFile

import openpyxl
import pymupdf
import pytest
from docx import Document

from harness import formats, task_runtime
from harness.remote import Remote
from harness.task_audit import format_check, operate
from harness.evidence_service import Evidence


def test_document_locators_and_binary_reopening(tmp_path):
    word = tmp_path / "memo.docx"
    doc = Document()
    doc.add_paragraph("Revision C applies to AHU-12")
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Tag"
    table.cell(0, 1).text = "Rating"
    table.cell(1, 0).text = "AHU-12"
    table.cell(1, 1).text = "34 kW"
    doc.save(word)
    parts = dict(formats.extract(word))
    assert parts["table 1 row 2"] == "Tag | Rating\nAHU-12 | 34 kW"
    assert format_check(word)["bytes"] == word.stat().st_size
    drawing = tmp_path / "sheet.pdf"
    tile = tmp_path / "crop.png"
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((15, 20), "AHU-12")
        pdf.new_page()
        pdf.save(drawing)
    pages = dict(formats.extract(drawing))
    assert "AHU-12" in pages["p1"] and "no text" in pages["p2"]
    assert (
        format_check(drawing)["sha256"]
        == hashlib.sha256(drawing.read_bytes()).hexdigest()
    )
    metadata = formats.render(drawing, 1, [0, 0, 100, 50], 72, tile)
    assert metadata["width"] == 100 and tile.read_bytes().startswith(b"\x89PNG")
    with pytest.raises(ValueError):
        formats.render(drawing, 0, None, 72, tile)


def test_native_workbook_cache_and_type_comparison(tmp_path, monkeypatch):
    from harness import task_audit

    path = tmp_path / "cost.xlsx"
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.append(["tag", "count", "total"])
    sheet.append(["V", 1, "=B2*1"])
    book.save(path)
    book.close()
    with pytest.raises(ValueError, match="formula cache"):
        format_check(path)
    with ZipFile(path) as z:
        data = {name: z.read(name) for name in z.namelist()}
    with ZipFile(path, "w") as z:
        for name, body in data.items():
            if name == "xl/worksheets/sheet1.xml":
                body = body.replace(b"<f>B2*1</f><v></v>", b"<f>B2*1</f><v>1</v>")
            z.writestr(name, body)
    assert "cached=1" in dict(formats.extract(path))["Sheet!2"]
    assert format_check(path, ["V"], "tag")["_formula_cache"] == {"Sheet!C2": 1}
    (tmp_path / "audit.py").touch()
    args = dict(
        action="check", files={str(path): {}}, required=["R"], timeout=5, mutate=False
    )
    for rebuilt, expected in [(True, "FAIL"), (None, "UNKNOWN"), (1.0, "PASS")]:

        def result(*args):
            return dict(verdict="PASS", recomputed={str(path): {"Sheet!C2": rebuilt}})

        monkeypatch.setattr(task_audit, "evaluate", result)
        assert operate(tmp_path, args)["verdict"] == expected


def test_remote_slice_publish_edit_and_ledger(tmp_path, monkeypatch, capsys):
    work = tmp_path / "work"
    work.mkdir()
    file = work / "source"
    file.write_text("one β two\n")
    dest = tmp_path / "result.txt"

    def run(op, **kw):
        monkeypatch.setattr(
            sys, "argv", ["task_runtime", str(tmp_path), op, json.dumps(kw)]
        )
        task_runtime.main()
        return json.loads(capsys.readouterr().out)

    assert run("publish", source=str(file), path=str(dest))["bytes"] == 11
    assert run("find", path=str(dest), query="β", offset=0, length=2) == dict(
        offset=4, text="β", next=6
    )
    assert run("slice", path=str(dest), offset=0, length=3)["data"] == "b25l"
    assert run("replace", path=str(dest), old="one", new="two")["size"] == 11
    with pytest.raises(ValueError, match="unambiguous"):
        run("replace", path=str(dest), old="two", new="three")
    with pytest.raises(ValueError, match="scratch/work"):
        run("publish", source=str(dest), path=str(file))
    link = work / "linked"
    link.symlink_to(dest)
    with pytest.raises(ValueError):
        run("publish", source=str(link), path=str(file))
    assert run("log_info", path=str(dest))["preview"] == "two β two\n"
    ledger = tmp_path / "ledger"
    ledger.mkdir()
    for kind in ("entities", "requirements", "deliverables", "sources", "decisions"):
        (ledger / (kind + ".jsonl")).touch()
    (ledger / "sources.jsonl").write_text(
        '{"id":"D1","status":"old"}\n{"id":"D1","status":"new"}\n'
    )
    snapshot = run("ledger_snapshot", limit=2000, authority=True)
    assert snapshot["sources"]["records"] == [dict(id="D1", status="new")]
    assert run("ledger_snapshot", limit=1, authority=False)["sources"]["omitted"] == 1
    (ledger / "requirements.jsonl").write_text('{"id":"R","source":"D2"}\n')
    with pytest.raises(ValueError, match="missing source"):
        run("ledger_snapshot", limit=500, authority=True)


def test_inventory_ignores_symlinks_and_internal_folders(tmp_path, monkeypatch):
    import subprocess

    project = tmp_path / "inputs"
    project.mkdir()
    original = project / "sheet.csv"
    original.write_text("tag,quantity\nV-1,4\n")
    (project / "copy").symlink_to(original)
    (project / "artifacts").mkdir()
    (project / "artifacts" / "old.csv").write_text("none")
    monkeypatch.setattr(
        subprocess, "run", lambda *_a, **_k: SimpleNamespace(returncode=1)
    )
    assert task_runtime.inventory(project, tmp_path) == {"files": 1}
    inv = json.loads((tmp_path / "inventory.json").read_text())
    assert not inv["capabilities"]["scratch_write_policy"]
    assert inv["files"][0]["path"] == str(original)
    with original.open("rb") as stream:
        assert task_runtime.hash_stream(stream) == inv["files"][0]["sha256"]
    assert "V-1" in dict(formats.extract(original))["row 2"]


def test_ledger_validation_and_write_boundaries(tmp_path):
    root = str(tmp_path / "app")
    remote = Remote(SimpleNamespace(workdir=root), str(tmp_path / "scratch"))
    for path in (
        "../../escape",
        "/outside/file",
        "graders/hidden",
        "artifacts/result",
        "untitled",
    ):
        with pytest.raises(ValueError):
            remote.path(path, write=True)
    with pytest.raises(ValueError):
        remote.path(remote.scratch + "/incumbent/current.json", write=True)
    saved = []

    async def store(*args, **kwargs):
        saved.append(args[0])

    remote.io.write_file = store
    e = Evidence(remote, tmp_path, True)
    try:
        for kind, record in [
            ("entities", {"id": "E", "source": "missing", "description": "pump"}),
            (
                "requirements",
                {"id": "R", "source": "instruction", "description": "pump"},
            ),
            ("sources", {"id": "new", "status": "governing"}),
        ]:
            with pytest.raises(ValueError):
                asyncio.run(e.update(kind, record))
        assert not saved
        asyncio.run(e.update("deliverables", {"id": "D", "path": "schedule.csv"}))
        assert remote.path("schedule.csv", write=True) == root + "/schedule.csv"
        with pytest.raises(ValueError):
            asyncio.run(
                e.update("deliverables", {"id": "D", "path": "replacement.csv"})
            )
        assert remote.outputs == {root + "/schedule.csv"}
    finally:
        e.db.close()
