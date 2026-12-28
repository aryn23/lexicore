"""Hybrid retrieval: vectors from ChromaDB and full-text search from PostgreSQL, fused by reciprocal rank."""
import re
from dataclasses import dataclass
from sqlalchemy import func, or_, select, text as sql
from sqlalchemy.orm import Session, joinedload
from ..models import Chunk, Document
from ..security import readable_documents
from . import embed, vectors
from .citations import extract_provisions, find_section, resolve_act

STOP = set("""a an and are as at be been but by can case cases did do does find for from give had has have how i if in into involving is it its judgment judgments
law laws legal may me not of on or our regarding related relating search section show tell than that the their there these they this to under was we were what when
where whether which who whom why will with would you your please about any person court indian india explain act very""".split())


@dataclass
class Hit:
    chunk: Chunk
    similarity: float
    keyword: float
    score: float


def terms(q: str) -> list[str]:
    return [w for w in dict.fromkeys(re.findall(r"[^\W_]{2,}", q.lower())) if w not in STOP]


def stem(w):
    for s in ("ations", "ation", "ments", "ment", "ings", "ing", "ies", "ied", "ed", "es", "s", "y", "e"):
        if w.endswith(s) and len(w) - len(s) >= 4:
            return w[:-len(s)]
    return w


def term_coverage(q: str, texts: list[str]) -> tuple[float, list[str]]:
    """Share of the question's meaningful words that occur in the passages, and which are absent."""
    ts = terms(q)
    body = " ".join(texts).lower()
    missing = [t for t in ts if not re.search(r"\b" + re.escape(stem(t)), body)]
    return (1 - len(missing) / len(ts) if ts else 0.0), missing


def search(db: Session, user, q: str, k=8, *, kinds=None, case_id=None, document_ids=None, court=None, category=None,
           date_from=None, date_to=None, scope="all", exclude=None, per_document=3) -> list[Hit]:
    rule = [readable_documents(user), Document.status == "ready"]
    if kinds: rule.append(Document.kind.in_(kinds))
    if case_id: rule.append(Document.case_id == case_id)
    if document_ids is not None: rule.append(Document.id.in_(document_ids))
    if court: rule.append(Document.court.ilike(f"%{court}%"))
    if category: rule.append(Document.legal_category == category)
    if date_from: rule.append(Document.judgment_date >= date_from)
    if date_to: rule.append(Document.judgment_date <= date_to)
    if scope == "library": rule.append(Document.firm_id.is_(None))
    if scope == "firm": rule.append(Document.firm_id == user.firm_id)
    if exclude: rule.append(Document.id.notin_(exclude))
    allowed = db.execute(select(Document.id, Document.firm_id).where(*rule)).all()
    if not allowed:
        return []
    public = [i for i, f in allowed if f is None]
    private = [i for i, f in allowed if f is not None]
    vec = embed.query(q)
    sims = {**vectors.search(None, vec, public, 40), **vectors.search(user.firm_id, vec, private, 40)}

    ids = [i for i, _ in allowed]
    words = [re.sub(r"\W", "", t) for t in terms(q)]
    kw = {}
    if words:
        tsq = func.to_tsquery("english", " | ".join(words))
        rows = db.execute(select(Chunk.id, func.ts_rank_cd(Chunk.tsv, tsq, 1).label("r")).where(Chunk.document_id.in_(ids), Chunk.tsv.op("@@")(tsq))
                          .order_by(sql("r DESC")).limit(40)).all()
        kw = {i: float(r) for i, r in rows}
    pinned = set()
    for p in extract_provisions(q):
        act = resolve_act(p["act"])
        c = find_section(db, act, p["section"]) if act else None
        if c and c.document_id in public:
            pinned.add(c.id)

    score = {}
    for ranking in (sims, kw):
        for rank, i in enumerate(sorted(ranking, key=ranking.get, reverse=True)):
            score[i] = score.get(i, 0) + 1 / (60 + rank)
    for i in pinned:
        score[i] = score.get(i, 0) + 1 / 20
    order = sorted(score, key=score.get, reverse=True)[:k * 6]
    # Second gate: rows are re-read under the same access rule, whatever the vector store returned.
    rows = {c.id: c for c in db.scalars(select(Chunk).join(Document).options(joinedload(Chunk.document)).where(Chunk.id.in_(order), *rule))}
    out, seen = [], {}
    for i in order:
        c = rows.get(i)
        if not c or seen.get(c.document_id, 0) >= per_document:
            continue
        seen[c.document_id] = seen.get(c.document_id, 0) + 1
        out.append(Hit(c, sims.get(i) or 0.0, kw.get(i, 0.0), score[i]))
        if len(out) == k:
            break
    return out


def find_documents(db: Session, user, q: str, kinds=("judgment", "statute"), limit=8) -> list[Document]:
    """Direct look-up by case name, neutral citation or Act title."""
    ws = [w for w in re.findall(r"[\w.]+", q) if w.lower() not in STOP | {"v", "vs", "versus", "v."}]
    rule = [readable_documents(user), Document.status == "ready", Document.kind.in_(kinds)]
    cite = re.search(r"\b(\d{4})\s*INSC\s*(\d+)", q, re.I)
    if cite:
        return list(db.scalars(select(Document).where(*rule, func.upper(Document.citation) == f"{cite[1]} INSC {cite[2]}")))
    if not ws or len(ws) > 8:
        return []
    return list(db.scalars(select(Document).where(*rule, *[Document.title.ilike(f"%{w}%") for w in ws]).limit(limit)))


def absent_terms(db: Session, user, q: str) -> list[str]:
    """Key terms that occur in no document this user can read. They show that a subject is outside the collection."""
    out = []
    for t in terms(q):
        tsq = func.plainto_tsquery("english", t)
        if not db.scalar(select(Chunk.id).join(Document).where(readable_documents(user), Document.status == "ready", Chunk.tsv.op("@@")(tsq)).limit(1)):
            out.append(t)
    return out
