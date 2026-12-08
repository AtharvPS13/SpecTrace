"""Bounded, source-located extraction, also installed as a task-side helper."""

from __future__ import annotations

import csv
import json
import re
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile


def extract(path: Path):
    ext = path.suffix.lower()
    if ext == ".pdf":
        import pymupdf

        with pymupdf.open(path) as doc:
            yield (
                "PDF metadata",
                json.dumps(
                    {
                        "pages": len(doc),
                        "title": doc.metadata.get("title"),
                        "subject": doc.metadata.get("subject"),
                    },
                    ensure_ascii=False,
                ),
            )
            for i, page in enumerate(doc, 1):
                text = page.get_text("blocks", sort=True)
                yield (
                    f"p{i}",
                    "\n".join(
                        f"{tuple(round(c) for c in b[:4])} {b[4]}"
                        for b in text
                        if b[6] == 0
                    )
                    or "[no text layer; inspect image]",
                )
    elif ext in {".xlsx", ".xlsm"}:
        import openpyxl

        formulas = openpyxl.load_workbook(path, read_only=True, data_only=False)
        values = openpyxl.load_workbook(path, read_only=True, data_only=True)
        try:
            for sheet in formulas:
                header = ""
                for i, (row, cache) in enumerate(
                    zip(sheet.values, values[sheet.title].values), 1
                ):
                    cols = [
                        f"{openpyxl.utils.get_column_letter(j)}={v}"
                        + (
                            f" [cached={c}]"
                            if isinstance(v, str) and v.startswith("=")
                            else ""
                        )
                        for j, (v, c) in enumerate(zip(row, cache), 1)
                        if v is not None
                    ]
                    if cols:
                        if not header:
                            header = " | ".join(cols)
                        yield (
                            f"{sheet.title}!{i}",
                            f"Header: {header[:1500]}\n" + " | ".join(cols),
                        )
        finally:
            formulas.close()
            values.close()
    elif ext == ".docx":
        from docx import Document

        doc = Document(path)
        for i, p in enumerate(doc.paragraphs, 1):
            if p.text:
                yield f"paragraph {i} {p.style.name if p.style else ''}", p.text
        for i, tab in enumerate(doc.tables, 1):
            head = " | ".join(c.text for c in tab.rows[0].cells) if tab.rows else ""
            for j, row in enumerate(tab.rows, 1):
                yield (
                    f"table {i} row {j}",
                    head + "\n" + " | ".join(c.text for c in row.cells),
                )
        with ZipFile(path) as z:
            for name in z.namelist():
                if re.match(
                    r"word/(comments|footnotes|endnotes|header\d+|footer\d+)\.xml$",
                    name,
                ):
                    xml = ElementTree.fromstring(z.read(name))
                    yield name, " ".join(xml.itertext())
    elif ext == ".dxf":
        import ezdxf

        d = ezdxf.readfile(path)
        yield (
            "DXF header",
            f"units={d.units}; layers="
            + ", ".join(layer.dxf.name for layer in d.layers),
        )
        for block in d.blocks:
            yield "block " + block.name, f"entities={len(block)}"
    elif ext == ".ifc":
        import ifcopenshell

        d = ifcopenshell.open(str(path))
        for relation in d.by_type("IfcRelAggregates"):
            parent = relation.RelatingObject
            yield (
                "spatial hierarchy",
                f"{parent.GlobalId} {parent.Name} -> "
                + ", ".join(f"{e.GlobalId} {e.Name}" for e in relation.RelatedObjects),
            )
        for t in (
            "IfcUnitAssignment",
            "IfcSite",
            "IfcBuilding",
            "IfcBuildingStorey",
            "IfcSpace",
        ):
            for e in d.by_type(t):
                yield t, str(e)
    elif ext in {".csv", ".tsv"}:
        with path.open(encoding="utf-8-sig", errors="replace", newline="") as f:
            rows = csv.reader(f, delimiter="\t" if ext == ".tsv" else ",")
            header = next(rows, [])
            yield "header", json.dumps(header, ensure_ascii=False)
            for i, row in enumerate(rows, 2):
                yield f"row {i}", json.dumps(list(zip(header, row)), ensure_ascii=False)
    elif ext in {
        ".txt",
        ".md",
        ".xml",
        ".eml",
        ".html",
        ".json",
        ".yaml",
        ".yml",
        ".log",
    }:
        with path.open(encoding="utf-8", errors="replace") as f:
            for i, line in enumerate(f, 1):
                yield f"line {i}", line.rstrip()
    else:
        yield "inventory", "[binary or unrecognized format; use targeted extraction]"


def chunks(path):
    parts, size, first, last = [], 0, "", ""
    for loc, text in extract(path):
        for pos in range(0, max(1, len(text)), 3600):
            part = text[pos : pos + 3600]
            if parts and size + len(part) + len(loc) > 3800:
                yield first + " .. " + last, "\n".join(parts)
                parts, size = [], 0
            if not parts:
                first = loc
            last = loc
            line = loc + " " + part
            parts.append(line)
            size += len(line)
    if parts:
        yield first + " .. " + last, "\n".join(parts)


def render(path, page, bbox, dpi, output):
    import pymupdf

    with pymupdf.open(path) as doc:
        if not 1 <= page <= len(doc):
            raise ValueError("page outside document")
        p = doc[page - 1]
        rect = p.rect if bbox is None else p.rect & pymupdf.Rect(bbox)
        if rect.is_empty or rect.is_infinite or dpi < 36 or dpi > 450:
            raise ValueError("invalid clip or dpi")
        # Bound peak memory for oversized engineering sheets.
        scale = min(dpi / 72, (6_000_000 / (rect.width * rect.height)) ** 0.5)
        effective = max(1, int(scale * 72))
        pix = p.get_pixmap(dpi=effective, clip=rect, alpha=False)
        pix.save(str(output))
        while Path(output).stat().st_size > 8_000_000 and effective > 1:
            effective = max(1, effective * 3 // 4)
            pix = p.get_pixmap(dpi=effective, clip=rect, alpha=False)
            pix.save(str(output))
        return dict(
            page=page,
            bbox=list(rect),
            rotation=p.rotation,
            effective_dpi=effective,
            width=pix.width,
            height=pix.height,
        )


if __name__ == "__main__":
    import sys

    for location, body in chunks(Path(sys.argv[1])):
        print(json.dumps([location, body], ensure_ascii=False))
