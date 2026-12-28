"""Explainable extraction: dates, money, parties, addresses, obligations and document type."""
import re, threading
from collections import Counter
from datetime import date
from .text import Page, segments, sentences

MONTHS = {m: i for i, m in enumerate("january february march april may june july august september october november december".split(), 1)}
MONTHS |= {m[:3]: i for m, i in list(MONTHS.items())} | {"sept": 9}
_M = "(?:" + "|".join(sorted(MONTHS, key=len, reverse=True)) + r")\.?"
DATE = re.compile(rf"\b(?:(?P<d1>\d{{1,2}})(?:st|nd|rd|th)?\s+(?:day\s+of\s+)?(?P<m1>{_M})(?:,?\s+(?P<y1>\d{{4}}))?|(?P<m2>{_M})\s+(?P<d2>\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s+(?P<y2>\d{{4}}))?|(?P<d3>\d{{1,2}})[./-](?P<m3>\d{{1,2}})[./-](?P<y3>\d{{4}}|\d{{2}})|(?P<y4>\d{{4}})-(?P<m4>\d\d)-(?P<d4>\d\d))\b", re.I)
MONEY = re.compile(r"(?:₹|\bRs\.?|\bINR|\bRupees)\s*(?P<n>\d[\d,]*(?:\.\d+)?)\s*(?P<u>crores?|lakhs?|lacs?|thousand)?(?:\s*/-)?", re.I)
UNITS = {"crore": 10_000_000, "lakh": 100_000, "lac": 100_000, "thousand": 1000}
ADDRESS = re.compile(r"(?:residing at|resident of|r/o|office at|situated at|located at|address(?:ed)? (?:at|:)|having its (?:registered )?office at)\s*[:,]?\s*(.{8,170}?\b\d{3}\s?\d{3}\b|.{8,120}?(?=[.;(\n]|,? (?:hereinafter|and|who|which|represented)\b))", re.I)
OBLIGATION = re.compile(r"\b(shall(?: not)?|must(?: not)?|agrees? to|undertakes? to|covenants? to|is (?:required|obliged|liable) to|will be liable)\b", re.I)
_nlp, _lock = None, threading.Lock()


def spacy_doc(text):
    global _nlp
    with _lock:
        if _nlp is None:
            import spacy
            _nlp = spacy.load("en_core_web_sm", disable=["lemmatizer", "tagger", "attribute_ruler"])
        return _nlp(text[:100_000])


def dates(text: str) -> list[dict]:
    """Numeric dates are read day first, the Indian convention. A date without a year keeps '----'."""
    out = []
    for m in DATE.finditer(text):
        g = {k: v for k, v in m.groupdict().items() if v}
        d = int(g.get("d1") or g.get("d2") or g.get("d3") or g.get("d4"))
        mo = g.get("m1") or g.get("m2") or g.get("m3") or g.get("m4")
        mo = MONTHS[mo.lower().rstrip(".")] if not mo.isdigit() else int(mo)
        y = g.get("y1") or g.get("y2") or g.get("y3") or g.get("y4")
        if y and len(y) == 2:
            y = ("20" if int(y) < 50 else "19") + y
        try:
            date(int(y or 2000), mo, d)
        except ValueError:
            continue
        out.append({"text": m[0], "iso": f"{y or '----'}-{mo:02d}-{d:02d}", "start": m.start(), "end": m.end()})
    return out


def amounts(text: str) -> list[dict]:
    out = []
    for m in MONEY.finditer(text):
        try:
            v = float(m["n"].replace(",", "")) * UNITS.get((m["u"] or "").lower().rstrip("s"), 1)
        except ValueError:
            continue
        out.append({"text": m[0].strip(), "value": v, "start": m.start(), "end": m.end()})
    return out


TYPES = {
    "Non-disclosure agreement": [r"non[- ]disclosure", r"confidential information", r"receiving party", r"disclosing party"],
    "Employment agreement": [r"employment agreement", r"\bemployee\b", r"\bemployer\b", r"probation", r"\bsalary\b"],
    "Rental agreement": [r"(rental|rent|lease|leave and licen[cs]e) agreement", r"\b(landlord|lessor|licensor)\b", r"\b(tenant|lessee|licensee)\b", r"security deposit", r"monthly rent"],
    "Service agreement": [r"(service|services|supply|consultancy|master services) agreement", r"service provider|supplier|consultant", r"scope of (work|services)", r"invoice"],
    "Agreement to sell": [r"agreement (to|for) (sell|sale)", r"\bvendor\b|\bseller\b", r"\bpurchaser\b|\bbuyer\b", r"sale consideration", r"earnest money"],
    "Legal notice": [r"legal notice", r"under (the )?instructions (from|of|and on behalf)", r"call(ed)? upon you", r"my client"],
    "Affidavit": [r"\baffidavit\b", r"solemnly affirm", r"\bdeponent\b", r"verification"],
    "Witness statement": [r"statement of", r"\bwitness\b", r"i (saw|state|heard|was present)", r"\bPW[- ]?\d"],
    "Judgment": [r"supreme court of india|high court", r"\bjudgment\b", r"appellant|petitioner", r"respondent", r"appeal (is|stands)? ?(allowed|dismissed)"],
    "Invoice": [r"\binvoice\b", r"\bgstin?\b", r"\btotal\b", r"bill to"],
    "Bank memo": [r"return memo|cheque return", r"\bcheque\b", r"insufficient", r"\bbranch\b"],
    "Correspondence": [r"^dear ", r"yours (faithfully|sincerely|truly)", r"^subject\s*:", r"^from\s*:"],
}


def document_type(text: str) -> dict:
    head, body = text[:1500], text[:30000]
    scored = []
    for name, rx in TYPES.items():
        hits = [r for r in rx if re.search(r, body, re.I | re.M)]
        scored.append((len(hits) / len(rx) + (0.5 if re.search(rx[0], head, re.I | re.M) else 0), name, len(hits), len(rx)))
    s, name, n, total = max(scored)
    if s < 0.6:
        return {"type": "Unclassified", "basis": "Too few recognised markers to name a type."}
    return {"type": name, "basis": f"{n} of {total} typical markers found."}


ROLE_WORDS = "Landlord|Tenant|Lessor|Lessee|Licensor|Licensee|Employer|Employee|Company|Client|Consultant|Supplier|Buyer|Purchaser|Seller|Vendor|Service Provider|Disclosing Party|Receiving Party|Customer|Contractor|Borrower|Lender|Deponent|Complainant|Accused|First Party|Second Party"


DEFINED = re.compile(r"[“\"‘']\s*(?P<role>" + ROLE_WORDS + r")\s*[”\"’']", re.I)
NAME = re.compile(r"(?:M/s\.?\s+|(?:Mr|Mrs|Ms|Dr|Shri|Smt)\.?\s+)?[A-Z][\w.&'’-]*(?:\s+(?:[A-Z][\w.&'’-]*|of|and|&|\([A-Z]\w*\)))*")


def parties(text: str) -> list[dict]:
    """Read each defined role, then take the name that opens the wording before it."""
    out, seen, start = [], set(), 0
    head = re.sub(r"\s+", " ", text[:6000])
    for m in DEFINED.finditer(head):
        role, before = m["role"].strip(), head[start:m.start()]
        start = m.end()
        if role.lower() in seen:
            continue
        # The name follows "between" for the first party and "and" for the next.
        cut = list(re.finditer(r"\b(?:between|by and between|BETWEEN)\b:?\s*", before))
        lead = before[cut[-1].end():] if cut else re.sub(r"^[\s),.;:]*(?:of the (?:one|first|other|second) part[,;:]?\s*)?(?:and|AND)?\s*[:,]?\s*", "", before)
        n = NAME.match(lead)
        if not n or len(lead) > 500:
            continue
        seen.add(role.lower())
        out.append({"name": n[0].strip(" ,."), "role": role.title(), "quote": (lead + m[0])[:320]})
    for m in re.finditer(r"\bI,\s+(?P<n>[A-Z][\w.]*(?:\s+[A-Z][\w.]*){0,3}),?\s+(?:son|daughter|wife|aged|s/o|d/o|w/o|resident|working|a\b|the\b)", head):
        if m["n"].lower() not in seen:
            seen.add(m["n"].lower())
            out.append({"name": m["n"], "role": "Deponent or witness", "quote": m[0]})
    return out


def people(text: str) -> list[dict]:
    c, kinds = Counter(), {}
    for e in spacy_doc(text).ents:
        name = re.sub(r"\s+", " ", e.text).strip(" .,'’")
        if e.label_ in ("PERSON", "GPE", "LOC", "FAC") and 3 < len(name) < 60 and re.match(r"^[A-Z][\w.'’ -]+$", name) and not re.search(r"\d", name) \
                and not re.search(r"\b(Section|Act|Court|Agreement|Notice|Clause|Exhibit|Annexure|Cheque|Invoice|Party|Tenant|Landlord|Employee|Dear|Subject)\b", name):
            c[name] += 1
            kinds.setdefault(name, "person" if e.label_ == "PERSON" else "location")
    return [{"name": n, "kind": kinds[n], "count": k} for n, k in c.most_common(40)]


_NAME = r"(?:(?:[A-Z]\.)+|[A-Z][\w'’]+)"
WITNESS = re.compile(rf"(?:\b(?:PW|DW|CW)[- ]?\d+\b[,:(]?[ \t]*(?P<a>{_NAME}(?:[ \t]+{_NAME}){{0,2}})|\b(?i:statement of|witness(?:ed by)?:?|deposition of)[ \t]+(?:(?i:witness)[ \t]+)?(?:Mr\.?|Ms\.?|Mrs\.?|Shri|Smt\.?)?[ \t]*(?P<b>{_NAME}(?:[ \t]+{_NAME}){{1,2}}))")
NOT_A_NAME = re.compile(r"\b(document|court|statement|sample|whereof|state|section|exhibit|annexure|evidence|affidavit)\b", re.I)


def witnesses(text):
    out = {}
    for m in WITNESS.finditer(text):
        n = re.sub(r"\s+", " ", (m["a"] or m["b"])).strip(" .")
        if not NOT_A_NAME.search(n):
            out.setdefault(n, re.sub(r"\s+", " ", text[max(0, m.start() - 20):m.end() + 60]).strip())
    return [{"name": k, "quote": v} for k, v in out.items()]


def addresses(text):
    out, t = {}, re.sub(r"\s+", " ", text)
    for m in ADDRESS.finditer(t):
        a = m[1].strip(" ,.")
        if re.search(r"\d|Road|Street|Nagar|Floor|Marg|Lane", a):
            out.setdefault(a.lower(), {"text": a, "quote": m[0]})
    return list(out.values())[:20]


CLAUSES = {
    "Termination": r"terminat|expiry", "Payment": r"\bpay(ment|able)?\b|invoice|\brent\b|\bfees?\b|salary|consideration", "Confidentiality": r"confidential|non-disclosure",
    "Indemnity": r"indemnif|hold harmless", "Limitation of liability": r"limitation of liability|aggregate liability|liability .{0,40}(exceed|limited)", "Dispute resolution": r"arbitrat|dispute",
    "Governing law": r"governing law|governed by|jurisdiction", "Non-compete": r"non-?compet|compet(e|ing) (with|business)|restrictive covenant", "Intellectual property": r"intellectual property|copyright|patent",
    "Force majeure": r"force majeure|act of god", "Assignment": r"\bassign(ment)?\b", "Notice": r"\bnotices?\b", "Term": r"\bterm of\b|commence|duration|\btenure\b", "Security deposit": r"security deposit",
    "Penalty or damages": r"penalt|liquidated damages", "Lock-in": r"lock-?in",
}


def clauses(pages: list[Page]) -> list[dict]:
    out = []
    for s in segments(pages):
        if len(s.text) < 25:
            continue
        base = f"{s.heading} {s.heading} {s.text[:600]}"
        head = [c for c, rx in CLAUSES.items() if s.heading and re.search(rx, s.heading, re.I)]
        cats = head or [c for c, rx in CLAUSES.items() if re.search(rx, base, re.I)]
        # Subclauses such as "4.1" and unnumbered continuations belong to their parent for display.
        out.append({"num": s.num, "heading": s.heading, "text": s.text, "page": s.page, "categories": cats[:3]})
    return out


def obligations(cls: list[dict]) -> list[dict]:
    out = []
    for c in cls:
        for sent in sentences(c["text"]):
            m = OBLIGATION.search(sent)
            if not m or len(sent) < 25:
                continue
            who = re.search(r"\b(?:the\s+)?(" + ROLE_WORDS + r"|parties|either party|both parties|each party)\b", sent[:m.start()], re.I)
            out.append({"party": who[1].title() if who else "Not stated", "text": sent[:600], "type": "restriction" if "not" in m[0].lower() else "duty",
                        "clause": c["num"], "page": c["page"], "deadline": (re.search(r"\b(within|not later than|on or before|before|by the)\s+[^.;,]{3,60}?(days?|months?|years?|week|\d{4}|each month|every month)\b", sent, re.I) or [""])[0]})
    return out[:80]
