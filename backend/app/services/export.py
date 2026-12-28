"""DOCX and PDF export. Every page carries the review notice."""
import io, re
from xml.sax.saxutils import escape
import docx
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt, RGBColor
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate
from .drafting import NOTICE

HEAD = re.compile(r"^[A-Z][A-Z0-9 ,:.'’()/\-]{3,100}$")


def to_docx(title: str, content: str) -> bytes:
    d = docx.Document()
    st = d.styles["Normal"]
    st.font.name, st.font.size = "Times New Roman", Pt(12)
    for part in (d.sections[0].header, d.sections[0].footer):
        p = part.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run(NOTICE)
        r.font.size, r.font.color.rgb = Pt(8.5), RGBColor(0x7A, 0x1F, 0x2B)
    for block in content.split("\n\n"):
        p = d.add_paragraph()
        p.paragraph_format.space_after = Pt(9)
        r = p.add_run(block.strip("\n"))
        if HEAD.match(block.strip()):
            r.bold, p.alignment = True, WD_ALIGN_PARAGRAPH.CENTER
    d.core_properties.title, d.core_properties.comments = title, NOTICE
    out = io.BytesIO()
    d.save(out)
    return out.getvalue()


def to_pdf(title: str, content: str) -> bytes:
    body = ParagraphStyle("b", fontName="Times-Roman", fontSize=11.5, leading=16.5, spaceAfter=9, alignment=TA_JUSTIFY)
    left = ParagraphStyle("l", parent=body, alignment=0)
    head = ParagraphStyle("h", parent=body, fontName="Times-Bold", alignment=TA_CENTER, spaceBefore=6)
    # The built-in PDF fonts have no rupee glyph.
    content = content.replace("₹", "Rs. ")
    flow = [Paragraph(escape(b.strip("\n")).replace("\n", "<br/>"), head if HEAD.match(b.strip()) else left if "\n" in b.strip() else body) for b in content.split("\n\n") if b.strip()]

    def mark(c, doc):
        c.saveState()
        c.setFont("Times-Italic", 8.5)
        c.setFillColorRGB(.48, .12, .17)
        c.drawCentredString(A4[0] / 2, A4[1] - 12 * mm, NOTICE)
        c.drawCentredString(A4[0] / 2, 11 * mm, f"{NOTICE}  Page {doc.page}")
        c.restoreState()
    out = io.BytesIO()
    SimpleDocTemplate(out, pagesize=A4, title=title, leftMargin=25 * mm, rightMargin=25 * mm, topMargin=22 * mm, bottomMargin=22 * mm).build(flow, onFirstPage=mark, onLaterPages=mark)
    return out.getvalue()


def report_text(r: dict, name: str) -> str:
    out = ["DOCUMENT ANALYSIS REPORT", f"Document: {name}\nType: {r['document_type']['type']}. {r['document_type']['basis']}", "SOURCE EXTRACTS"]
    out += [f"“{s['text']}” (page {s['page']})" for s in r["summary"]]
    sec = lambda t, rows: out.extend([t] + rows) if rows else None
    sec("PARTIES", [f"{p['role']}: {p['name']}" for p in r["parties"]])
    sec("DATES", [f"{d['text']} (page {d['page']}): {d['quote']}" for d in r["dates"][:25]])
    sec("AMOUNTS", [f"{d['text']} (page {d['page']}): {d['quote']}" for d in r["amounts"][:25]])
    if r["risk"]:
        out += ["RISK REVIEW", f"Score {r['risk']['score']} of 100 ({r['risk']['band']}). {r['risk']['method']}"]
        out += [f"{f['title']} ({f['level']}), clause {f['clause'] or 'unnumbered'}, page {f['page']}\nReason: {f['reason']}\nQuestion: {f['question']}\nText: “{f['quote'][:500]}”" + (f"\nSee: {f['provision']['text']}" if f["provision"] else "") for f in r["risk"]["flags"]]
    sec("MISSING OR INCOMPLETE", [f"{m['item']}: {m['detail']}" for m in r["missing"]])
    sec("CITATION CHECK", [f"{c['text']}: {c['status']}. {c['reason']}" for c in r["citations"]])
    return "\n\n".join(out)
