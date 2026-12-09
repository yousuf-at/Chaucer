"""Markdown post → Word (.docx). Also used as the upload format for Google Docs."""
from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

from . import mdast


def _hyperlink(paragraph, url: str, text: str, bold=False, italic=False):
    r_id = paragraph.part.relate_to(url, RT.HYPERLINK, is_external=True)
    link = OxmlElement("w:hyperlink")
    link.set(qn("r:id"), r_id)
    run = OxmlElement("w:r")
    rpr = OxmlElement("w:rPr")
    style = OxmlElement("w:rStyle")
    style.set(qn("w:val"), "Hyperlink")
    rpr.append(style)
    color = OxmlElement("w:color")
    color.set(qn("w:val"), "1155CC")
    rpr.append(color)
    u = OxmlElement("w:u")
    u.set(qn("w:val"), "single")
    rpr.append(u)
    if bold:
        rpr.append(OxmlElement("w:b"))
    if italic:
        rpr.append(OxmlElement("w:i"))
    run.append(rpr)
    t = OxmlElement("w:t")
    t.text = text
    t.set(qn("xml:space"), "preserve")
    run.append(t)
    link.append(run)
    paragraph._p.append(link)


def _runs(paragraph, inlines):
    for i in inlines:
        if i.get("t") != "text":
            continue
        if i.get("link"):
            _hyperlink(paragraph, i["link"], i["text"], i["bold"], i["italic"])
            continue
        r = paragraph.add_run(i["text"])
        r.bold, r.italic = i["bold"], i["italic"]
        if i.get("strike"):
            r.font.strike = True
        if i.get("code"):
            r.font.name = "Consolas"
            r.font.size = Pt(10)


def build_docx(markdown: str, base_dir: Path, out: Path, meta: dict | None = None) -> Path:
    doc = Document()
    st = doc.styles["Normal"]
    st.font.name = "Calibri"
    st.font.size = Pt(11)
    meta = meta or {}
    doc.core_properties.title = meta.get("title", "")
    doc.core_properties.subject = meta.get("meta_description", "")

    def add_blocks(blocks, list_level=0):
        for b in blocks:
            t = b["type"]
            if t == "heading":
                # H1 → Title, H2 → Heading 1, H3 → Heading 2 … (maps cleanly into Google Docs)
                style = "Title" if b["level"] == 1 else f"Heading {min(b['level'] - 1, 3)}"
                p = doc.add_paragraph(style=style)
                _runs(p, b["inlines"])
            elif t == "paragraph":
                p = doc.add_paragraph()
                _runs(p, b["inlines"])
            elif t == "image":
                path = (base_dir / b["src"]).resolve()
                if path.exists() and base_dir.resolve() in path.parents:
                    doc.add_picture(str(path), width=Inches(6))
                    doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
                else:
                    doc.add_paragraph(f"[image: {b['alt']}]")
            elif t == "list":
                base = "List Number" if b["ordered"] else "List Bullet"
                style = base if list_level == 0 else f"{base} {min(list_level + 1, 3)}"
                for item in b["items"]:
                    first = True
                    for sub in item:
                        if sub["type"] == "paragraph" and first:
                            p = doc.add_paragraph(style=style)
                            _runs(p, sub["inlines"])
                            first = False
                        elif sub["type"] == "list":
                            add_blocks([sub], list_level + 1)
                        else:
                            add_blocks([sub], list_level)
            elif t == "quote":
                for sub in b["blocks"]:
                    if sub["type"] == "paragraph":
                        p = doc.add_paragraph(style="Quote")
                        _runs(p, sub["inlines"])
                    else:
                        add_blocks([sub], list_level)
            elif t == "code":
                p = doc.add_paragraph()
                r = p.add_run(b["text"])
                r.font.name = "Consolas"
                r.font.size = Pt(9.5)
                r.font.color.rgb = RGBColor(0x33, 0x33, 0x33)
            elif t == "table" and b["rows"]:
                cols = max(len(r) for r in b["rows"])
                table = doc.add_table(rows=len(b["rows"]), cols=cols)
                table.style = "Table Grid"
                for ri, row in enumerate(b["rows"]):
                    for ci, cell in enumerate(row):
                        para = table.cell(ri, ci).paragraphs[0]
                        _runs(para, cell)
                        if ri == 0:
                            for r in para.runs:
                                r.bold = True
                doc.add_paragraph()
            elif t == "hr":
                doc.add_paragraph("―" * 20).alignment = WD_ALIGN_PARAGRAPH.CENTER

    add_blocks(mdast.parse(markdown))
    doc.save(str(out))
    return out
