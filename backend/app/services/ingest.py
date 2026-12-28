"""Ingestion: extract, OCR, clean, segment, embed, index."""
import hashlib, logging, re
from datetime import date
from pathlib import Path
from sqlalchemy import delete, select
from ..config import settings
from ..db import SessionLocal
from ..models import Chunk, Document, DocumentPage, User, uid
from ..security import readable_documents
from . import embed, nlp, vectors
from .text import ExtractionError, Page, chunk, extract, locate_pages, segments, sniff, squash

log = logging.getLogger("lexicore.ingest")


def store(data: bytes, firm_id: str | None, kind: str) -> str:
    folder = Path(settings.storage_dir) / (firm_id or "library")
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{uid()}.{kind}"
    path.write_bytes(data)
    path.chmod(0o600)
    return str(path)


def load_pages(db, doc_id) -> list[Page]:
    return [Page(p.page, p.text, p.ocr) for p in db.scalars(select(DocumentPage).where(DocumentPage.document_id == doc_id).order_by(DocumentPage.page))]


def judgment_metadata(pages: list[Page]) -> dict:
    """Read the citation, parties and date from the judgment itself."""
    first = pages[0].text + "\n" + (pages[1].text if len(pages) > 1 else "")
    out = {}
    m = re.search(r"\b(\d{4})\s+INSC\s+(\d+)", first)
    if m:
        out["citation"] = f"{m[1]} INSC {m[2]}"
    if re.search(r"SUPREME COURT OF INDIA", first):
        out["court"] = "Supreme Court of India"
    lines = [squash(x) for x in first.splitlines() if squash(x)]
    vs = next((i for i, l in enumerate(lines) if re.fullmatch(r"(versus|vs?\.?)", l, re.I)), None)
    if vs:
        role = re.compile(r"[….\s]*\b(APPELLANT|PETITIONER|RESPONDENT)S?\b.*|[….]{2,}.*", re.I)
        def name(seq):
            for l in seq:
                n = role.sub("", l).strip(" .…-")
                if len(n) > 3 and not re.search(r"\b(NO|NOS|APPEAL|JURISDICTION|SLP|ARISING|PETITION|DIARY)\b|\d{4}|^\(", n):
                    return n
        a, b = name(reversed(lines[max(0, vs - 5):vs])), name(lines[vs + 1:vs + 5])
        if a and b:
            def word(w):
                if w.upper() in ("AND", "OF", "THE", "SINCE"):
                    return w.lower()
                # Initials and short all-capital company names stay as printed.
                if not w.isupper() or re.fullmatch(r"([A-Z]\.)+[A-Z]?\.?|[^AEIOU\W]{2,4}|HEG|ABT", w) and w not in ("LTD", "ORS", "ANR", "MRS"):
                    return w
                return w.replace("(", "").capitalize() if "(" not in w else "(" + w[1:].capitalize()
            tidy = lambda n: " ".join(word(w) for w in n.split())
            out["title"] = f"{tidy(a)} v. {tidy(b)}"
    tail = "\n".join(p.text for p in pages[-2:])
    sign = re.search(r"Date:\s*(\d{4})\.(\d\d)\.(\d\d)", first)
    found = [d for d in nlp.dates(tail) if "-----" not in d["iso"] and d["iso"][0] == "2"]
    if found:
        out["judgment_date"] = date.fromisoformat(found[-1]["iso"])
    if sign:
        signed = date(int(sign[1]), int(sign[2]), int(sign[3]))
        if "judgment_date" not in out or abs((out["judgment_date"] - signed).days) > 31:
            out["judgment_date"] = signed
    return out


def process(document_id: str) -> None:
    with SessionLocal() as db:
        doc = db.get(Document, document_id)
        if not doc:
            return
        doc.status, doc.error = "processing", ""
        db.commit()
        try:
            _process(db, doc)
            doc.status = "ready"
        except ExtractionError as e:
            db.rollback()
            doc.status, doc.error = "failed", str(e)
        except Exception as e:
            log.exception("Ingestion failed for %s", document_id)
            db.rollback()
            doc.status, doc.error = "failed", f"Processing stopped unexpectedly ({type(e).__name__}). Try again."
        db.commit()


def _process(db, doc):
    path = Path(doc.storage_path)
    pages = extract(path.read_bytes(), path.suffix[1:])
    text = "\n".join(p.text for p in pages).replace("\x00", "")
    if len(text.strip()) < 20:
        raise ExtractionError("No readable text was found, even after OCR.")
    db.execute(delete(DocumentPage).where(DocumentPage.document_id == doc.id))
    db.execute(delete(Chunk).where(Chunk.document_id == doc.id))
    vectors.delete_document(doc.firm_id, doc.id)
    db.add_all(DocumentPage(document_id=doc.id, page=p.number, text=p.text.replace("\x00", ""), ocr=p.ocr) for p in pages)
    doc.page_count, doc.ocr_pages = len(pages), sum(p.ocr for p in pages)
    doc.text_hash = hashlib.sha256(re.sub(r"\W+", "", text.lower()).encode()).hexdigest()
    same = select(Document.id).where(Document.text_hash == doc.text_hash, Document.id != doc.id, Document.created_at < doc.created_at)
    owner = db.get(User, doc.uploaded_by) if doc.uploaded_by else None
    # Only compare with documents the uploader can already open, so a match reveals nothing new.
    same = same.where(Document.firm_id == doc.firm_id, readable_documents(owner)) if owner else same.where(Document.firm_id.is_(None))
    doc.duplicate_of = db.scalar(same.limit(1))
    if doc.kind == "judgment":
        for k, v in judgment_metadata(pages).items():
            if not getattr(doc, k):
                setattr(doc, k, v)
        doc.doc_type = "Judgment"
    elif doc.kind == "statute":
        doc.doc_type = "Statute"
    else:
        doc.doc_type = nlp.document_type(text)["type"]
    doc.title = doc.title or doc.name
    parts = chunk(segments(pages, doc.kind), doc.kind)
    locate_pages(parts, pages)
    rows = [Chunk(id=uid(), document_id=doc.id, seq=i, page=c.page, para=c.num[:20], heading=c.heading[:300], text=c.text.replace("\x00", "")) for i, c in enumerate(parts)]
    db.add_all(rows)
    db.flush()
    if rows:
        vectors.add(doc, rows, embed.passages([f"{doc.title}. {r.heading}. {r.text}" if doc.kind == "statute" else r.text for r in rows]))
