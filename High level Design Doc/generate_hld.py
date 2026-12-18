"""Generate Personal_AI_Coding_Agent_HLD.docx and .pdf from the HLD markdown."""

from __future__ import annotations

import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
MD = HERE / "Personal_AI_Coding_Agent.md"
DOCX = HERE / "Personal_AI_Coding_Agent.docx"
PDF = HERE / "Personal_AI_Coding_Agent.pdf"

HEADING = re.compile(r"^(#{1,4})\s+(.*)$")
TABLE_ROW = re.compile(r"^\|.+\|$")
CODE_FENCE = re.compile(r"^```")


def parse(md: str) -> list[tuple[str, object]]:
    lines = md.replace("\r\n", "\n").split("\n")
    out: list[tuple[str, object]] = []
    i = 0
    para: list[str] = []

    def flush_para() -> None:
        nonlocal para
        text = " ".join(x.strip() for x in para if x.strip())
        if text:
            out.append(("p", text))
        para = []

    while i < len(lines):
        line = lines[i]
        if CODE_FENCE.match(line):
            flush_para()
            i += 1
            buf: list[str] = []
            while i < len(lines) and not CODE_FENCE.match(lines[i]):
                buf.append(lines[i])
                i += 1
            out.append(("code", "\n".join(buf)))
            i += 1
            continue
        if TABLE_ROW.match(line.strip()):
            flush_para()
            rows: list[list[str]] = []
            while i < len(lines) and TABLE_ROW.match(lines[i].strip()):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(set(c) <= set("-: ") and c for c in cells):
                    rows.append(cells)
                i += 1
            if rows:
                out.append(("table", rows))
            continue
        m = HEADING.match(line)
        if m:
            flush_para()
            out.append((f"h{len(m.group(1))}", m.group(2).strip()))
            i += 1
            continue
        if line.strip().startswith("---"):
            flush_para()
            i += 1
            continue
        if re.match(r"^(\d+\.|-|\*)\s+", line.strip()):
            flush_para()
            items: list[str] = []
            while i < len(lines) and re.match(r"^(\d+\.|-|\*)\s+", lines[i].strip()):
                items.append(re.sub(r"^(\d+\.|-|\*)\s+", "", lines[i].strip()))
                i += 1
            out.append(("ul", items))
            continue
        if not line.strip():
            flush_para()
            i += 1
            continue
        para.append(line)
        i += 1
    flush_para()
    return out


def clean_inline(s: str) -> str:
    s = s.replace("**", "")
    s = re.sub(r"`([^`]+)`", r"\1", s)
    s = s.replace("→", "->")
    return s


def toc_entries(blocks: list[tuple[str, object]]) -> list[str]:
    entries = []
    for kind, data in blocks:
        if kind in {"h1", "h2"}:
            entries.append(clean_inline(str(data)))
    return entries


def write_docx(
    blocks: list[tuple[str, object]],
    dest: Path | None = None,
    header_line: str = "Personal AI Coding Agent  |  Design and sequence",
    subtitle: str = "High-level design and project sequence — 16 December 2026",
    skip: set[str] | None = None,
) -> None:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Inches, Pt, RGBColor

    doc = Document()
    section = doc.sections[0]
    section.top_margin = Inches(0.85)
    section.bottom_margin = Inches(0.8)
    section.left_margin = Inches(0.9)
    section.right_margin = Inches(0.9)
    section.header_distance = Inches(0.4)
    section.footer_distance = Inches(0.4)

    hp = section.header.paragraphs[0]
    out = dest or DOCX
    hp.text = header_line
    hp.runs[0].font.size = Pt(9)
    hp.runs[0].font.color.rgb = RGBColor(0x55, 0x55, 0x55)

    fp = section.footer.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    run = fp.add_run("Thunderr007  ·  Page ")
    run.font.size = Pt(9)
    run.font.color.rgb = RGBColor(0x55, 0x55, 0x55)
    r2 = fp.add_run()
    r2.font.size = Pt(9)
    fld1 = OxmlElement("w:fldChar")
    fld1.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = " PAGE "
    fld2 = OxmlElement("w:fldChar")
    fld2.set(qn("w:fldCharType"), "end")
    r2._r.append(fld1)
    r2._r.append(instr)
    r2._r.append(fld2)

    style = doc.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(11)
    style.font.color.rgb = RGBColor(0x22, 0x22, 0x22)
    style._element.rPr.rFonts.set(qn("w:eastAsia"), "Calibri")

    title = doc.add_heading("Personal AI Coding Agent", level=0)
    title.alignment = WD_ALIGN_PARAGRAPH.LEFT
    sub = doc.add_paragraph(subtitle)
    sub.runs[0].italic = True

    toc_line = "  ·  ".join(
        e
        for e in toc_entries(blocks)
        if e.startswith(tuple(f"{n}." for n in range(1, 20)))
    )
    if toc_line:
        p = doc.add_paragraph(toc_line)
        for run in p.runs:
            run.font.size = Pt(9)

    skip_titles = skip if skip is not None else {"Personal AI Coding Agent", "High-Level Design"}
    for kind, data in blocks:
        title = clean_inline(str(data)) if kind.startswith("h") else ""
        if kind.startswith("h") and title in skip_titles:
            continue
        if kind == "h1":
            doc.add_heading(title, level=1)
        elif kind == "h2":
            doc.add_heading(title, level=2)
        elif kind == "h3":
            doc.add_heading(clean_inline(str(data)), level=3)
        elif kind == "h4":
            doc.add_heading(clean_inline(str(data)), level=4)
        elif kind == "p":
            doc.add_paragraph(clean_inline(str(data)))
        elif kind == "ul":
            for item in data:
                doc.add_paragraph(clean_inline(str(item)), style="List Bullet")
        elif kind == "code":
            p = doc.add_paragraph()
            run = p.add_run(str(data))
            run.font.name = "Consolas"
            run.font.size = Pt(8.5)
        elif kind == "table":
            rows: list[list[str]] = data  # type: ignore
            cols = max(len(r) for r in rows)
            table = doc.add_table(rows=len(rows), cols=cols)
            table.style = "Table Grid"
            for ri, row in enumerate(rows):
                for ci in range(cols):
                    cell = table.rows[ri].cells[ci]
                    cell.text = clean_inline(row[ci] if ci < len(row) else "")
                    for para in cell.paragraphs:
                        for run in para.runs:
                            run.font.size = Pt(9)
                            if ri == 0:
                                run.bold = True
            doc.add_paragraph()

    doc.save(out)


def write_pdf(
    blocks: list[tuple[str, object]],
    dest: Path | None = None,
    banner: str = "Personal AI Coding Agent — Design and sequence",
    cover: str = "High-level design and project sequence — 16 December 2026",
    footer: str = "Confirmed vs Target labelled  |  Not a public web app",
    skip: set[str] | None = None,
) -> None:
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import inch
    from reportlab.platypus import (
        ListFlowable,
        ListItem,
        PageBreak,
        Paragraph,
        Preformatted,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )

    styles = getSampleStyleSheet()
    extras = {
        "H1x": dict(parent=styles["Heading1"], fontName="Times-Bold", fontSize=13, spaceAfter=6, spaceBefore=10, textColor=colors.HexColor("#111111")),
        "H2x": dict(parent=styles["Heading2"], fontName="Times-Bold", fontSize=11, spaceBefore=8, spaceAfter=4, textColor=colors.HexColor("#1a1a1a")),
        "H3x": dict(parent=styles["Heading3"], fontName="Times-Bold", fontSize=10.5, spaceBefore=5, spaceAfter=3),
        "H4x": dict(parent=styles["Heading3"], fontName="Times-Bold", fontSize=10, spaceBefore=4, spaceAfter=2),
        "Bodyx": dict(parent=styles["Normal"], fontName="Times-Roman", fontSize=10, leading=13, spaceAfter=5, alignment=TA_LEFT),
        "Cellx": dict(parent=styles["Normal"], fontName="Times-Roman", fontSize=8, leading=10.5),
        "Codex": dict(parent=styles["Code"], fontName="Courier", fontSize=7.5, leading=9.5, backColor=colors.HexColor("#f4f4f4"), leftIndent=3, rightIndent=3),
        "TOCx": dict(parent=styles["Normal"], fontName="Times-Roman", fontSize=8.5, leading=11, leftIndent=0, spaceAfter=1),
        "Cover": dict(parent=styles["Normal"], fontName="Times-Italic", fontSize=9, spaceAfter=4, textColor=colors.HexColor("#333333")),
    }
    for name, kw in extras.items():
        styles.add(ParagraphStyle(name, **kw))

    def esc(s: str) -> str:
        s = clean_inline(s)
        return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    def on_page(canvas, doc):
        canvas.saveState()
        canvas.setStrokeColor(colors.HexColor("#888888"))
        canvas.setFillColor(colors.HexColor("#555555"))
        canvas.setFont("Times-Roman", 8)
        y_top = A4[1] - 0.42 * inch
        canvas.drawString(doc.leftMargin, y_top, banner)
        canvas.drawRightString(A4[0] - doc.rightMargin, y_top, "Thunderr007")
        canvas.line(doc.leftMargin, y_top - 6, A4[0] - doc.rightMargin, y_top - 6)
        canvas.drawString(doc.leftMargin, 0.38 * inch, footer)
        canvas.drawRightString(A4[0] - doc.rightMargin, 0.38 * inch, f"Page {doc.page}")
        canvas.line(doc.leftMargin, 0.5 * inch, A4[0] - doc.rightMargin, 0.5 * inch)
        canvas.restoreState()

    toc = "  ·  ".join(
        clean_inline(str(data))
        for kind, data in blocks
        if kind == "h1" and clean_inline(str(data)) not in (skip or {"Personal AI Coding Agent", "High-Level Design"})
    )
    story = [
        Paragraph("Personal AI Coding Agent", styles["H1x"]),
        Paragraph(cover, styles["Cover"]),
        Paragraph(esc(toc), styles["TOCx"]),
        Spacer(1, 4),
    ]

    skip_titles = skip if skip is not None else {"Personal AI Coding Agent", "High-Level Design"}
    for kind, data in blocks:
        title = clean_inline(str(data)) if kind.startswith("h") else ""
        if kind.startswith("h") and title in skip_titles:
            continue
        if kind == "h1":
            story.append(Paragraph(esc(str(data)), styles["H1x"]))
        elif kind == "h2":
            story.append(Paragraph(esc(str(data)), styles["H2x"]))
        elif kind == "h3":
            story.append(Paragraph(esc(str(data)), styles["H3x"]))
        elif kind == "h4":
            story.append(Paragraph(esc(str(data)), styles["H4x"]))
        elif kind == "p":
            story.append(Paragraph(esc(str(data)), styles["Bodyx"]))
        elif kind == "ul":
            items = [ListItem(Paragraph(esc(str(item)), styles["Bodyx"])) for item in data]
            story.append(ListFlowable(items, bulletType="bullet", leftIndent=16))
            story.append(Spacer(1, 2))
        elif kind == "code":
            story.append(Preformatted(str(data), styles["Codex"]))
            story.append(Spacer(1, 4))
        elif kind == "table":
            rows: list[list[str]] = data  # type: ignore
            cols = max(len(r) for r in rows)
            grid = [
                [Paragraph(esc(row[ci] if ci < len(row) else ""), styles["Cellx"]) for ci in range(cols)]
                for row in rows
            ]
            t = Table(grid, hAlign="LEFT")
            t.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8e8e8")),
                        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#888888")),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("LEFTPADDING", (0, 0), (-1, -1), 3),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 3),
                        ("TOPPADDING", (0, 0), (-1, -1), 3),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                    ]
                )
            )
            story.append(t)
            story.append(Spacer(1, 6))

    out = dest or PDF
    doc = SimpleDocTemplate(
        str(out),
        pagesize=A4,
        title=banner,
        author="Thunderr007",
        leftMargin=0.7 * inch,
        rightMargin=0.7 * inch,
        topMargin=0.7 * inch,
        bottomMargin=0.6 * inch,
    )
    doc.build(story, onFirstPage=on_page, onLaterPages=on_page)


def main() -> None:
    if not MD.is_file():
        raise SystemExit(f"Missing {MD}")
    blocks = parse(MD.read_text(encoding="utf-8"))
    write_docx(blocks)
    write_pdf(blocks)
    print("Wrote", DOCX)
    print("Wrote", PDF)
    print("docx bytes", DOCX.stat().st_size)
    print("pdf bytes", PDF.stat().st_size)


if __name__ == "__main__":
    main()
