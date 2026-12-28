"""Documents, analysis, comparison and case intelligence."""
import hashlib, re
from pathlib import Path
from typing import Literal
from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import and_, delete, or_, select
from sqlalchemy.orm import Session
from ..config import settings
from ..db import get_db
from ..models import Analysis, Case, Document, Fact, Finding, Firm, User, now
from ..security import audit, current_user, firm_document_rule, get_document, owned, readable_documents
from ..services import analysis, brief, embed, export, ingest, nlp, research, vectors
from ..services.citations import extract_provisions, verify
from ..services.llm import permitted
from ..services.text import ExtractionError, sentences, sniff, squash
from .practice import doc_out

router = APIRouter(prefix="/api", tags=["Documents"])
MIME = {"pdf": "application/pdf", "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "txt": "text/plain; charset=utf-8"}
Access = Literal["firm", "case_team", "private"]


def attachment(data, mime, name):
    from urllib.parse import quote
    return Response(data, media_type=mime, headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})


@router.get("/documents")
def documents(q: str = "", kind: str = "", case_id: str = "", scope: Literal["firm", "library", "all"] = "firm", user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = select(Document).where({"firm": firm_document_rule(user), "library": Document.firm_id.is_(None), "all": readable_documents(user)}[scope])
    if q: s = s.where(or_(*[c.icontains(q, autoescape=True) for c in (Document.name, Document.title, Document.citation)]))
    if kind: s = s.where(Document.kind == kind)
    if case_id: s = s.where(Document.case_id == case_id)
    return [doc_out(d) for d in db.scalars(s.order_by(Document.created_at.desc()).limit(300))]


@router.post("/documents", status_code=201)
def upload(request: Request, tasks: BackgroundTasks, files: list[UploadFile] = File(...), case_id: str = Form(""), access_level: Access = Form("firm"), kind: Literal["document", "judgment"] = Form("document"),
           user: User = Depends(current_user), db: Session = Depends(get_db)):
    if len(files) > 20:
        raise HTTPException(400, "Upload at most 20 files at a time")
    if case_id: owned(db, Case, case_id, user)
    if access_level == "case_team" and not case_id:
        raise HTTPException(400, "Choose a case before limiting a document to its team")
    done, rejected = [], []
    limit = settings.max_upload_mb * 1024 * 1024
    for f in files:
        name = re.sub(r"[\x00-\x1f/\\]", "_", (f.filename or "document"))[-280:]
        data = f.file.read(limit + 1)
        try:
            if not data: raise ExtractionError("The file is empty.")
            if len(data) > limit: raise ExtractionError(f"The file is larger than {settings.max_upload_mb} MB.")
            ext = sniff(data, name)
        except ExtractionError as e:
            rejected.append({"name": name, "reason": str(e)}); continue
        sha = hashlib.sha256(data).hexdigest()
        dup = db.scalar(select(Document).where(Document.sha256 == sha, firm_document_rule(user), Document.case_id == (case_id or None)))
        if dup:
            rejected.append({"name": name, "reason": f"Already uploaded as “{dup.name}”.", "document_id": dup.id}); continue
        d = Document(firm_id=user.firm_id, case_id=case_id or None, uploaded_by=user.id, name=name, kind=kind, mime=MIME[ext], size=len(data), sha256=sha, access_level=access_level, storage_path=ingest.store(data, user.firm_id, ext))
        db.add(d); db.flush()
        audit(db, user, "document.uploaded", "document", d.id, request, name=name, access=access_level)
        done.append(d)
    db.commit()
    for d in done: tasks.add_task(ingest.process, d.id)
    return {"documents": [doc_out(d) for d in done], "rejected": rejected}


@router.get("/documents/{id_}")
def document(id_: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    d = get_document(db, id_, user)
    audit(db, user, "document.viewed", "document", d.id, request, name=d.title or d.name); db.commit()
    return {**doc_out(d), "pages": [{"page": p.number, "text": p.text, "ocr": p.ocr} for p in ingest.load_pages(db, d.id)]}


@router.get("/documents/{id_}/status")
def document_status(id_: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return doc_out(get_document(db, id_, user))


@router.get("/documents/{id_}/file")
def download(id_: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    d = get_document(db, id_, user)
    path = Path(d.storage_path)
    if not path.is_file(): raise HTTPException(404, "The original file is missing from storage")
    audit(db, user, "document.downloaded", "document", d.id, request, name=d.name); db.commit()
    return attachment(path.read_bytes(), d.mime, d.name)


class DocEdit(BaseModel):
    access_level: Access


def may_manage(d, user):
    if user.role not in ("admin", "partner") and d.uploaded_by != user.id:
        raise HTTPException(403, "Only the uploader, a partner or an admin can do this")


@router.patch("/documents/{id_}")
def edit_document(id_: str, body: DocEdit, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    d = get_document(db, id_, user, own_only=True)
    may_manage(d, user)
    if body.access_level == "case_team" and not d.case_id: raise HTTPException(400, "This document is not linked to a case")
    before, d.access_level = d.access_level, body.access_level
    audit(db, user, "document.permissions_changed", "document", d.id, request, name=d.name, before=before, after=d.access_level); db.commit()
    return doc_out(d)


@router.post("/documents/{id_}/retry")
def retry(id_: str, tasks: BackgroundTasks, user: User = Depends(current_user), db: Session = Depends(get_db)):
    d = get_document(db, id_, user, own_only=True)
    if d.status == "failed":
        d.status = "queued"; db.commit(); tasks.add_task(ingest.process, d.id)
    return doc_out(d)


@router.delete("/documents/{id_}", status_code=204)
def delete_document(id_: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    d = get_document(db, id_, user, own_only=True)
    may_manage(d, user)
    vectors.delete_document(user.firm_id, d.id)
    path = Path(d.storage_path)
    audit(db, user, "document.deleted", "document", d.id, request, name=d.name)
    db.delete(d); db.commit()
    path.unlink(missing_ok=True)


def ready(d):
    if d.status != "ready": raise HTTPException(409, d.error or "This document is still being processed")
    return d


def _analysis(db, d, user, request, fresh=False):
    row = db.scalar(select(Analysis).where(Analysis.document_id == d.id, Analysis.firm_id == user.firm_id))
    if row and not fresh: return row.result
    result = analysis.analyse(db, d, ingest.load_pages(db, d.id), user)
    # The citation check depends on the reader's access, so only the reader-neutral part is stored.
    if row: row.result = result
    else: db.add(Analysis(firm_id=user.firm_id, document_id=d.id, result=result))
    audit(db, user, "ai.document_analysed", "document", d.id, request, name=d.title or d.name); db.commit()
    return result


@router.post("/documents/{id_}/analysis")
def analyse(id_: str, request: Request, fresh: bool = False, user: User = Depends(current_user), db: Session = Depends(get_db)):
    d = ready(get_document(db, id_, user))
    r = dict(_analysis(db, d, user, request, fresh))
    r["citations"] = verify(db, "\n".join(p.text for p in ingest.load_pages(db, d.id))[:150_000], user)[:60]
    return r


@router.get("/documents/{id_}/report")
def report(id_: str, request: Request, format: Literal["docx", "pdf"] = "pdf", user: User = Depends(current_user), db: Session = Depends(get_db)):
    r, d = analyse(id_, request, False, user, db), get_document(db, id_, user)
    text = export.report_text(r, d.title or d.name)
    return attachment(getattr(export, "to_" + format)("Analysis report", text), MIME[format], f"Analysis of {Path(d.name).stem}.{format}")


@router.post("/documents/{id_}/brief")
def make_brief(id_: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    d = ready(get_document(db, id_, user))
    out = brief.build(d, ingest.load_pages(db, d.id), permitted(db.get(Firm, user.firm_id), d.firm_id is not None))
    audit(db, user, "ai.brief_generated", "document", d.id, request, name=d.title or d.name, mode=out["mode"]); db.commit()
    return out


@router.get("/documents/{id_}/similar")
def similar_judgments(id_: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    d = ready(get_document(db, id_, user))
    pages = ingest.load_pages(db, d.id)
    probes = [p["text"] for sec in ("issues", "background", "facts") for p in brief.pick(pages, 3).get(sec, [])] or [s["text"] for s in brief.extractive_summary(pages, 5)]
    return research.similar(db, user, probes, "\n".join(p.text for p in pages), exclude=[d.id])


class Compare(BaseModel):
    before_id: str
    after_id: str


@router.post("/compare")
def compare(body: Compare, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if body.before_id == body.after_id: raise HTTPException(400, "Choose two different documents")
    a, b = ready(get_document(db, body.before_id, user)), ready(get_document(db, body.after_id, user))
    r = analysis.compare(ingest.load_pages(db, a.id), ingest.load_pages(db, b.id))
    audit(db, user, "ai.documents_compared", "document", b.id, request, before=a.name, after=b.name); db.commit()
    return {**r, "before": doc_out(a), "after": doc_out(b)}


class Many(BaseModel):
    document_ids: list[str] = Field(min_length=2, max_length=20)


@router.post("/inconsistencies")
def inconsistencies(body: Many, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    docs = {i: ready(get_document(db, i, user)) for i in dict.fromkeys(body.document_ids)}
    found = analysis.contradictions([s for i in docs for s in analysis.statements(i, ingest.load_pages(db, i))])
    audit(db, user, "ai.inconsistencies_checked", "document", "", request, documents=len(docs)); db.commit()
    return [{**f, "name_a": docs[f["doc_a"]].name, "name_b": docs[f["doc_b"]].name} for f in found]


# --- Case intelligence ----------------------------------------------------------------------------
CHECKLISTS = {
    "Cheque dishonour": [("Dishonoured cheque", r"\bcheque\b"), ("Bank return memo", r"return memo|returned unpaid|cheque return"), ("Statutory demand notice", r"(demand|legal|statutory) notice"), ("Proof that the notice was served", r"postal receipt|acknowledg|track(ing)? report|proof of (service|delivery)|courier receipt"), ("Proof of the underlying debt", r"invoice|loan agreement|ledger|agreement")],
    "Contract": [("Signed contract", r"agreement|contract"), ("Invoices or statement of account", r"invoice|ledger|statement of account"), ("Proof of performance", r"delivery (challan|receipt|note)|completion certificate|acknowledg"), ("Breach or demand notice", r"legal notice|demand notice"), ("Proof of loss", r"loss statement|quotation|valuation|damages")],
    "Property": [("Title documents", r"title deed|sale deed|conveyance"), ("Agreement", r"agreement"), ("Payment proof", r"receipt|bank statement|demand draft"), ("Encumbrance certificate", r"encumbrance certificate")],
    "Employment": [("Appointment letter or contract", r"appointment letter|employment agreement"), ("Salary records", r"salary slip|pay ?slip|bank statement"), ("Termination or resignation letter", r"terminat|resign")],
}
EXHIBIT = re.compile(r"\b(Annexure|Exhibit|Ex\.|Schedule|Appendix)[\s-]*([A-Z]{1,2}[-/]?\d{0,3}|\d{1,3})\b(?!\w)")


def _case_docs(db, case, user):
    return list(db.scalars(select(Document).where(Document.case_id == case.id, Document.status == "ready", firm_document_rule(user)).order_by(Document.created_at)))


@router.post("/cases/{id_}/intelligence")
def run_intelligence(id_: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Re-read the documents this user may open. Facts from documents they cannot open are left untouched."""
    case = owned(db, Case, id_, user)
    docs = _case_docs(db, case, user)
    if not docs: raise HTTPException(409, "Add at least one processed document to this case first")
    ids, sts = [d.id for d in docs], []
    db.execute(delete(Fact).where(Fact.case_id == case.id, Fact.document_id.in_(ids)))
    for d in docs:
        pages = ingest.load_pages(db, d.id)
        text = "\n".join(p.text for p in pages)
        rows = analysis.statements(d.id, pages)
        sts += rows
        def add(kind, value, page, quote, iso=""):
            db.add(Fact(firm_id=user.firm_id, case_id=case.id, document_id=d.id, kind=kind, value=value[:300], date_iso=iso, page=page, quote=quote[:1500]))
        def where(term):
            for p in pages:
                for s in sentences(squash(p.text)):
                    if term in s: return p.number, s
            return pages[0].number, term
        for s in rows:
            for x in {x["iso"]: x for x in s["dates"]}.values(): add("event", x["text"], s["page"], s["text"], x["iso"])
            for x in s["amounts"]: add("amount", x["text"], s["page"], s["text"])
        for x in nlp.parties(text): add("party", f"{x['name']} ({x['role']})", *where(x["name"]))
        for x in nlp.witnesses(text): add("witness", x["name"], *where(x["name"]))
        for x in nlp.people(text)[:20]: add(x["kind"], x["name"], *where(x["name"]))
    found = analysis.contradictions(sts)
    keep = set()
    for f in found:
        key = hashlib.sha256("|".join([f["kind"], *sorted([f["doc_a"] + f["quote_a"], f["doc_b"] + f["quote_b"]])]).encode()).hexdigest()
        keep.add(key)
        if not db.scalar(select(Finding.id).where(Finding.case_id == case.id, Finding.key == key)):
            db.add(Finding(firm_id=user.firm_id, case_id=case.id, key=key, **f))
    # Drop stale machine findings, but never one a lawyer has reviewed.
    db.execute(delete(Finding).where(Finding.case_id == case.id, Finding.status == "open", Finding.key.notin_(keep or {""}), Finding.doc_a.in_(ids), Finding.doc_b.in_(ids)))
    audit(db, user, "ai.case_analysed", "case", case.id, request, title=case.title, documents=len(docs), findings=len(found)); db.commit()
    return intelligence(id_, user, db)


@router.get("/cases/{id_}/intelligence")
def intelligence(id_: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    case = owned(db, Case, id_, user)
    docs = {d.id: d for d in _case_docs(db, case, user)}
    facts = list(db.scalars(select(Fact).where(Fact.case_id == case.id, Fact.firm_id == user.firm_id, Fact.document_id.in_(docs))))
    findings = list(db.scalars(select(Finding).where(Finding.case_id == case.id, Finding.firm_id == user.firm_id, Finding.doc_a.in_(docs), Finding.doc_b.in_(docs)).order_by(Finding.status.desc(), Finding.similarity.desc())))
    out = lambda f: {"id": f.id, "value": f.value, "date": f.date_iso, "page": f.page, "quote": f.quote, "document_id": f.document_id, "document": docs[f.document_id].name}
    def group(kind):
        g = {}
        for f in facts:
            if f.kind == kind: g.setdefault(f.value, []).append(out(f))
        return [{"value": k, "mentions": v} for k, v in sorted(g.items(), key=lambda x: -len(x[1]))]
    flagged = {(x, q) for f in findings if f.status != "dismissed" and f.kind == "date" for x, q in ((f.doc_a, f.quote_a), (f.doc_b, f.quote_b))}
    timeline = sorted(({**out(f), "conflict": (f.document_id, f.quote) in flagged} for f in facts if f.kind == "event"), key=lambda e: (e["date"].startswith("----"), e["date"]))
    text, gaps = {d: "\n".join(p.text for p in ingest.load_pages(db, d)) for d in docs}, []
    names = " ".join(d.name.lower() for d in docs.values())
    for d, t in text.items():
        for m in {re.sub(r"\s+", " ", m[0]): m for m in EXHIBIT.finditer(t)}.items():
            label, rx = m[0], re.escape(m[0]).replace(r"\ ", r"[\s_-]*")
            headed = any(re.search(rf"^\s*{rx}\s*$", o, re.I | re.M) for o in text.values())
            if not headed and not re.search(rx, names, re.I):
                gaps.append({"item": label, "detail": f"Referred to in {docs[d].name}, but no matching file or attachment was found.", "basis": "Reference in a document", "document_id": d})
    if docs:
        titles = lambda rx: any(re.search(rx, d.name + " " + d.doc_type + " " + text[i][:400], re.I) for i, d in docs.items())
        for item, rx in CHECKLISTS.get(case.category, []):
            if not titles(rx):
                gaps.append({"item": item, "detail": "No uploaded document looks like this.", "basis": f"{case.category} checklist", "document_id": None})
    summary = [{**s, "document_id": i, "document": d.name} for i, d in docs.items() for s in brief.extractive_summary(ingest.load_pages(db, i), 2)]
    return {"documents": [doc_out(d) for d in docs.values()], "timeline": timeline, "parties": group("party"), "people": group("person"), "witnesses": group("witness"), "locations": group("location"), "amounts": group("amount"),
            "findings": [finding_out(f, docs) for f in findings], "gaps": gaps, "summary": summary, "analysed": bool(facts), "provisions": extract_provisions("\n".join(text.values()))[:20]}


def finding_out(f, docs):
    return {**{k: getattr(f, k) for k in ("id", "kind", "doc_a", "doc_b", "page_a", "page_b", "quote_a", "quote_b", "value_a", "value_b", "explanation", "similarity", "status", "note", "reviewed_at")}, "name_a": docs[f.doc_a].name, "name_b": docs[f.doc_b].name}


class Review(BaseModel):
    status: Literal["open", "confirmed", "dismissed"]
    note: str = Field("", max_length=4000)


@router.patch("/findings/{id_}")
def review(id_: str, body: Review, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    f = owned(db, Finding, id_, user)
    docs = {i: get_document(db, i, user) for i in (f.doc_a, f.doc_b)}
    if user.role == "paralegal": raise HTTPException(403, "An advocate must review contradictions")
    f.status, f.note, f.reviewed_by, f.reviewed_at = body.status, body.note, user.id, now()
    audit(db, user, "finding.reviewed", "case", f.case_id, request, status=f.status); db.commit()
    return finding_out(f, docs)


@router.get("/cases/{id_}/similar")
def similar_for_case(id_: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    case = owned(db, Case, id_, user)
    probes, text = sentences(case.summary)[:3], case.summary + " " + case.category
    for d in _case_docs(db, case, user):
        pages = ingest.load_pages(db, d.id)
        text += "\n" + "\n".join(p.text for p in pages)
        probes += [s["text"] for s in brief.extractive_summary(pages, 2)]
    if not probes: raise HTTPException(409, "Add a case summary or documents first")
    return research.similar(db, user, probes, text)
