#!/usr/bin/env python3
"""Export the Book 1 companion (book1_companion/*.md) to one A4 DOCX.

    python tools/export_companion_docx.py                 # write exports/Ides_Book1_Companion_A4.docx
    python tools/export_companion_docx.py --out PATH.docx # write elsewhere

Handles the small Markdown subset the companion uses: # to #### headings,
paragraphs, "- " bullets, pipe tables, "---" rules, **bold**, *italic* and
`code`. Each file starts on a new page, in file-name order (README first).
"""

from __future__ import annotations

import argparse
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "book1_companion"
DEFAULT_OUT = ROOT / "exports" / "Ides_Book1_Companion_A4.docx"
FONT = "Georgia"
BODY_PT = 10.5
HEADING_PT = {1: 18, 2: 14, 3: 12, 4: 11}

INLINE = re.compile(r"(\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`)")


def git_stamp() -> str:
    try:
        sha = subprocess.run(
            ["git", "-C", str(ROOT), "log", "-1", "--format=%h", "--", "book1_companion"],
            capture_output=True, text=True, check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        sha = ""
    return sha or "uncommitted"


def set_font(run, size=None, bold=None, italic=None, mono=False):
    run.font.name = "Consolas" if mono else FONT
    rpr = run._element.get_or_add_rPr()
    fonts = rpr.find(qn("w:rFonts"))
    if fonts is None:
        fonts = OxmlElement("w:rFonts")
        rpr.append(fonts)
    for attr in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        fonts.set(qn(attr), run.font.name)
    if size:
        run.font.size = Pt(size)
    if bold is not None:
        run.bold = bold
    if italic is not None:
        run.italic = italic


def add_inline(par, text, size=BODY_PT, bold=False):
    for piece in INLINE.split(text):
        if not piece:
            continue
        if piece.startswith("**") and piece.endswith("**"):
            set_font(par.add_run(piece[2:-2]), size, bold=True)
        elif piece.startswith("`") and piece.endswith("`"):
            set_font(par.add_run(piece[1:-1]), size - 1, bold=bold, mono=True)
        elif piece.startswith("*") and piece.endswith("*") and len(piece) > 2:
            set_font(par.add_run(piece[1:-1]), size, bold=bold, italic=True)
        else:
            set_font(par.add_run(piece), size, bold=bold)


def shade(cell, hex_fill):
    tcpr = cell._element.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_fill)
    tcpr.append(shd)


def add_table(doc, rows):
    cells = [[c.strip() for c in r.strip().strip("|").split("|")] for r in rows]
    cells = [r for r in cells if not all(re.fullmatch(r":?-{3,}:?", c) for c in r)]
    width = max(len(r) for r in cells)
    table = doc.add_table(rows=len(cells), cols=width)
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    for i, row in enumerate(cells):
        for j in range(width):
            cell = table.cell(i, j)
            par = cell.paragraphs[0]
            par.paragraph_format.space_after = Pt(0)
            add_inline(par, row[j] if j < len(row) else "", size=9, bold=(i == 0))
            if i == 0:
                shade(cell, "E7E2D8")
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


def render_file(doc, path: Path, first: bool):
    lines = path.read_text(encoding="utf-8").splitlines()
    table_buf: list[str] = []
    started = False

    def flush():
        if table_buf:
            add_table(doc, table_buf)
            table_buf.clear()

    for line in lines:
        if line.startswith("|"):
            table_buf.append(line)
            continue
        flush()
        stripped = line.strip()
        if not stripped:
            continue
        if stripped == "---":
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            set_font(p.add_run("· · ·"), BODY_PT, italic=False)
            continue
        m = re.match(r"(#{1,4}) (.*)", stripped)
        if m:
            level = len(m.group(1))
            p = doc.add_paragraph()
            if level == 1 and not first and not started:
                p.paragraph_format.page_break_before = True
            p.paragraph_format.space_before = Pt(18 if level <= 2 else 10)
            p.paragraph_format.space_after = Pt(6 if level <= 2 else 3)
            p.paragraph_format.keep_with_next = True
            add_inline(p, m.group(2), size=HEADING_PT[level], bold=True)
            if level == 1:
                for r in p.runs:
                    r.font.color.rgb = RGBColor(0x5A, 0x2E, 0x1E)
            started = True
            continue
        if stripped.startswith("- "):
            p = doc.add_paragraph(style="List Bullet")
            p.paragraph_format.space_after = Pt(1)
            add_inline(p, stripped[2:])
            continue
        m = re.match(r"(\d+)\. (.*)", stripped)
        if m:
            p = doc.add_paragraph(style="List Number")
            p.paragraph_format.space_after = Pt(1)
            add_inline(p, stripped[len(m.group(1)) + 2:])
            continue
        p = doc.add_paragraph()
        p.paragraph_format.space_after = Pt(4)
        if stripped.startswith("**"):
            # scene and entry labels such as "**16.3 At the Base** (Brutus)."
            p.paragraph_format.space_before = Pt(6)
            p.paragraph_format.keep_with_next = True
        add_inline(p, stripped)
    flush()


def build(out: Path):
    files = sorted(SRC.glob("*.md"), key=lambda p: (p.name != "README.md", p.name))
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Cm(21), Cm(29.7)
    sec.top_margin = sec.bottom_margin = Cm(2.2)
    sec.left_margin = sec.right_margin = Cm(2.2)
    normal = doc.styles["Normal"]
    normal.font.name = FONT
    normal.font.size = Pt(BODY_PT)

    title = doc.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title.paragraph_format.space_before = Pt(160)
    set_font(title.add_run("Ides"), 30, bold=True)
    sub = doc.add_paragraph()
    sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    set_font(sub.add_run("Book 1 Companion"), 18)
    note = doc.add_paragraph()
    note.alignment = WD_ALIGN_PARAGRAPH.CENTER
    note.paragraph_format.space_before = Pt(24)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    set_font(
        note.add_run(
            "Acts, chapters and scenes; character sheets; themes, motifs and images; "
            f"timeline; places; continuity.\nBuilt {stamp} from book1_companion/ at {git_stamp()}."
        ),
        10, italic=True,
    )
    note.runs[-1].add_break(WD_BREAK.PAGE)

    for i, path in enumerate(files):
        render_file(doc, path, first=(i == 0))
    out.parent.mkdir(parents=True, exist_ok=True)
    doc.save(out)
    print(f"wrote {out} ({len(files)} files)")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    build(ap.parse_args().out)


if __name__ == "__main__":
    main()
