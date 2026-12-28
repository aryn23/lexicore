"""Find legal citations in text and check them against the indexed collection."""
import re
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session
from ..models import Chunk, Document
from ..security import readable_documents

ACT_ALIASES = {
    "The Indian Contract Act, 1872": [r"(?:Indian\s+)?Contract\s+Act(?:,?\s*1872)?", r"(?:the\s+)?1872\s+Act"],
    "The Negotiable Instruments Act, 1881": [r"Negotiable\s+Instruments?\s+Act(?:,?\s*1881)?", r"N\.?\s?I\.?\s+Act"],
    "The Specific Relief Act, 1963": [r"Specific\s+Relief\s+Act(?:,?\s*1963)?", r"\bSRA\b"],
    "The Limitation Act, 1963": [r"Limitation\s+Act(?:,?\s*1963)?"],
}
REPORTERS = [
    ("neutral", re.compile(r"\b(?:19|20)\d{2}\s+INSC\s+\d{1,5}\b")),
    ("SCC", re.compile(r"\((?:19|20)\d{2}\)\s*(?:Supp\.?\s*)?(?:\(?\d{1,2}\)?\s+)?SCC\s+(?:\(\w+\)\s*)?\d{1,5}\b")),
    ("SCC OnLine", re.compile(r"\b(?:19|20)\d{2}\s+SCC\s+On\s?Line\s+\w+\s+\d{1,6}\b", re.I)),
    ("AIR", re.compile(r"\bAIR\s+(?:19|20)\d{2}\s+[A-Z][A-Za-z&]{1,8}\s+\d{1,5}\b")),
    ("SCR", re.compile(r"[\[(](?:19|20)\d{2}[\])]\s*(?:Supp\.?\s*)?(?:\(?\d{1,2}\)?\s+)?S\.?C\.?R\.?\s+\d{1,5}\b")),
]
_act = r"(?P<act>(?:[A-Z][\w&().,'’-]*\s+(?:of\s+|and\s+|the\s+|for\s+)*){1,8}(?:Act|Code|Sanhita|Adhiniyam|Rules|Constitution)(?:,?\s*(?:of\s+)?\d{4})?|N\.?\s?I\.?\s+Act|Constitution of India|CPC|CrPC|IPC|BNSS?|IBC)"
PROVISION = re.compile(r"\b(?:[Ss]ections?|[Ss]ecs?\.|[Ss]s?\.|[Aa]rticles?|[Oo]rder)\s+(?P<num>\d{1,3}[A-Z]{0,2})(?P<sub>(?:\(\w{1,4}\))*)(?P<more>(?:\s*(?:,|and|&|or|to|read with|r/w)\s*(?:[Ss]ection\s+)?\d{1,3}[A-Z]{0,2}(?:\(\w{1,4}\))*)*)(?:\s*,?\s*(?:of|under)\s+(?:the\s+)?" + _act + r"|,?\s+(?:the\s+)?(?P<act2>N\.?\s?I\.?\s+Act|CPC|CrPC|IPC|BNSS|BNS|IBC))?")
CASE_NAME = re.compile(r"\b((?:M/s\.?\s+)?[A-Z][\w.&'’-]*(?:\s+(?:[A-Z][\w.&'’-]*|\([A-Z][\w ]*\)|(?:by|through|thr\.?)(?=\s+(?:his\s+|her\s+|its\s+)?(?:Legal|L\.?\s?Rs?\b))|of|and|&|the)){0,8})\s+(?:v\.|vs\.?|versus|V\.|Vs\.?)\s+([A-Z][\w.&'’-]*(?:\s+(?:[A-Z][\w.&'’-]*|\([A-Z][\w ]*\)|(?:by|through|thr\.?)(?=\s+(?:his\s+|her\s+|its\s+)?(?:Legal|L\.?\s?Rs?\b))|of|and|&)){0,8})")


def flat(s):
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def resolve_act(name: str | None) -> str | None:
    if not name:
        return None
    for title, patterns in ACT_ALIASES.items():
        if any(re.search(p + r"$", name.strip(), re.I) for p in patterns):
            return title
    return None


def extract_provisions(text: str, default_act: str | None = None) -> list[dict]:
    seen, out = set(), []
    for m in PROVISION.finditer(text):
        name = m["act"] or m["act2"]
        act = resolve_act(name) or (name and re.sub(r"\s+", " ", name).strip()) or default_act
        if not act:
            continue
        for num in [m["num"]] + re.findall(r"\d{1,3}[A-Z]{0,2}(?![\w)])", re.sub(r"\(\w+\)", "", m["more"] or "")):
            if (num, act) not in seen:
                seen.add((num, act))
                out.append({"section": num, "act": act, "text": f"Section {num}, {act}" if not re.match(r"art|ord", m[0], re.I) else f"{m[0].split()[0].title()} {num}, {act}"})
    return out


def extract_citations(text: str) -> list[dict]:
    seen, out = set(), []
    for reporter, rx in REPORTERS:
        for m in rx.finditer(text):
            c = re.sub(r"\s+", " ", m[0])
            if flat(c) not in seen:
                seen.add(flat(c))
                before = list(CASE_NAME.finditer(text[max(0, m.start() - 220):m.start()]))
                name = re.sub(r"\s+", " ", before[-1][0]) if before else ""
                out.append({"citation": c, "reporter": reporter, "case_name": re.sub(r"^(In|The|See|Also|Case Of)\s+", "", name)})
    return out


def _where(chunk: Chunk):
    d = chunk.document
    return {"document_id": d.id, "document": d.title or d.name, "page": chunk.page, "para": chunk.para, "chunk_id": chunk.id, "source_url": d.source_url}


def find_section(db: Session, act: str, section: str) -> Chunk | None:
    return db.scalar(select(Chunk).join(Document).where(Document.firm_id.is_(None), Document.kind == "statute", Document.title == act,
                                                       func.upper(Chunk.para) == section.upper()).order_by(Chunk.seq).limit(1))


def verify(db: Session, text: str, user) -> list[dict]:
    """Statuses: verified, secondary (quoted inside an indexed judgment only), not_found (Act indexed, section absent), unverified."""
    results = []
    for p in extract_provisions(text):
        act = resolve_act(p["act"])
        hit = find_section(db, act, p["section"]) if act else None
        if hit:
            r = {"status": "verified", "reason": f"Section text is indexed: {hit.heading}.", "source": _where(hit)}
        elif act and db.scalar(select(Document.id).where(Document.title == act, Document.kind == "statute", Document.status == "ready")):
            r = {"status": "not_found", "reason": f"{act} is indexed, but it has no section {p['section']} in the library copy.", "source": None}
        else:
            r = {"status": "unverified", "reason": "This enactment is not in the library, so the provision could not be checked.", "source": None}
        results.append({"kind": "provision", "text": p["text"], **r})
    found = extract_citations(text)
    named = {flat(c["case_name"]) for c in found}
    for m in CASE_NAME.finditer(text):
        name = re.sub(r"\s+", " ", m[0])
        if flat(name) not in named and not any(flat(name) in n or n in flat(name) for n in named if n):
            named.add(flat(name))
            found.append({"citation": "", "reporter": "name", "case_name": name})
    scope = readable_documents(user)
    for c in found:
        doc = _judgment(db, c, scope)
        if doc:
            r = {"status": "verified", "reason": "The judgment itself is in the library.",
                 "source": {"document_id": doc.id, "document": doc.title, "page": 1, "para": "", "chunk_id": None, "source_url": doc.source_url}}
            if c["citation"] and c["case_name"] and not _same_case(c["case_name"], doc.title):
                r.update(status="mismatch", reason=f"{c['citation']} is indexed as “{doc.title}”, which does not match the case name given.")
        else:
            hit = _mention(db, c, scope)
            if hit:
                r = {"status": "secondary", "reason": "Quoted inside an indexed judgment. The cited judgment itself is not in the library, so read the original before relying on it.", "source": _where(hit)}
            else:
                r = {"status": "unverified", "reason": "Not found anywhere in the library. Confirm it exists before relying on it.", "source": None}
        results.append({"kind": "judgment", "text": ", ".join(x for x in (c["case_name"], c["citation"]) if x), **r})
    return results


def _parties(name):
    return [flat(x) for x in re.split(r"\s+(?:v\.?|vs\.?|versus)\s+", name, flags=re.I)]


def _same_case(a, b):
    x, y = _parties(a), _parties(b)
    drop = {"m", "s", "ltd", "limited", "pvt", "private", "anr", "ors", "and", "the", "of", "another", "others", "co", "company", "india"}
    def words(p):
        return {w for w in p.split() if w not in drop and len(w) > 1}
    return len(x) == len(y) == 2 and all(words(p) & words(q) for p, q in zip(x, y))


def _judgment(db, c, scope):
    base = select(Document).where(Document.kind == "judgment", Document.status == "ready", scope)
    if c["reporter"] == "neutral":
        return db.scalar(base.where(func.upper(Document.citation) == c["citation"].upper()).limit(1))
    if c["case_name"]:
        for d in db.scalars(base):
            if _same_case(c["case_name"], d.title):
                return d
    return None


def _mention(db, c, scope):
    base = select(Chunk).join(Document).where(Document.kind == "judgment", scope)
    needles = [c["citation"]] if c["citation"] else [c["case_name"]]
    for n in needles:
        # Match across line breaks and spacing differences.
        rx = r"\s*".join(re.escape(t) for t in re.findall(r"\w+|[^\w\s]", n))
        if len(flat(n)) < 6:
            continue
        hit = db.scalar(base.where(Chunk.text.regexp_match(rx, "i")).limit(1))
        if hit:
            return hit
    return None
