"""Rule-based contract risk checks. Each rule states why it fired; none declares a clause invalid."""
import re
from .citations import find_section, _where
from .nlp import CLAUSES
from .text import squash

HIGH, MED, LOW = "high", "medium", "low"
POINTS = {HIGH: 18, MED: 9, LOW: 4}
# id, title, level, pattern, "must not also match" pattern, reason, question for counsel, (act, section)
RULES = [
    ("unlimited-indemnity", "Uncapped indemnity", HIGH, r"indemnif", r"(limited to|not exceed|cap(ped)? (at|to)|up to a maximum)", "The indemnity has no stated ceiling in this clause.", "Is there a cap elsewhere, and does the client accept open-ended exposure?", ("The Indian Contract Act, 1872", "124")),
    ("post-term-restraint", "Restraint after the contract ends", HIGH, r"(non-?compet|compet(e|ing)|engage in .{0,60}(similar|same) business|solicit).{0,400}(after|following|post|cessation|terminat)|(after|following|cessation|terminat).{0,250}(not .{0,40}compet|non-?compet|similar business)", None, "The restriction continues after the relationship ends.", "Is the restraint enforceable on these facts? Section 27 deals with agreements in restraint of trade.", ("The Indian Contract Act, 1872", "27")),
    ("penalty", "Penalty or fixed damages", HIGH, r"\bpenalt(y|ies)\b|liquidated damages|forfeit(ed|ure)?", None, "A sum is payable or forfeited on breach.", "Is the figure a genuine pre-estimate? Section 74 deals with compensation where a penalty is stipulated.", ("The Indian Contract Act, 1872", "74")),
    ("limits-legal-action", "Limit on bringing legal proceedings", HIGH, r"(waives?|relinquish|shall not).{0,80}(right to (sue|approach|initiate)|legal proceedings|approach any court)|no (suit|claim|action) shall (lie|be brought)|claims? .{0,40}(barred|extinguished) (after|unless)", None, "The clause restricts access to courts or shortens the time to claim.", "Does it fall within Section 28, which deals with agreements in restraint of legal proceedings?", ("The Indian Contract Act, 1872", "28")),
    ("one-sided-termination", "One-sided termination right", HIGH, r"\b(company|employer|landlord|lessor|licensor|client|service provider|supplier|buyer|customer)\b[^.]{0,60}\b(may|shall be entitled to|can|reserves the right to)\s+terminat[^.]{0,160}(without (cause|notice|assigning any reason)|at any time|sole discretion|immediate)", r"either party|each party|both parties", "Only one party can end the contract on these terms.", "Should the other side have a matching right or a notice period?", None),
    ("unilateral-change", "Terms can be changed by one side", HIGH, r"(may|reserves? the right to|entitled to).{0,60}(amend|modify|revise|vary|change|alter).{0,120}(sole discretion|without (prior )?(notice|consent)|at any time|unilateral)", None, "One party can alter the terms without agreement.", "Should changes need written consent?", None),
    ("sole-discretion", "Sole discretion", MED, r"(sole|absolute|unfettered) (and absolute )?discretion", None, "A decision is left entirely to one party.", "Should a reasonableness standard apply?", None),
    ("auto-renew", "Automatic renewal", MED, r"automatic(ally)? (renew|extend)|renew(ed)? automatically|deemed (to be )?renewed", None, "The contract continues unless someone acts.", "Who tracks the opt-out date?", None),
    ("high-interest", "High default interest", MED, r"interest[^.]{0,80}?\b(1[89]|[2-9]\d)(\.\d+)?\s*(%|per ?cent)|\b([2-9])(\.\d+)?\s*(%|per ?cent)\s*per month", None, "Default interest is 18% a year or more.", "Is the rate commercially justified?", ("The Indian Contract Act, 1872", "74")),
    ("foreign-forum", "Foreign law or seat", MED, r"(governed by|laws? of|seat .{0,30}|courts? (of|at|in))\s+(England|Singapore|New York|Delaware|Dubai|Hong Kong|London)", None, "The clause points outside India.", "Is the client ready for the cost of a foreign forum?", None),
    ("sole-arbitrator", "One party appoints the arbitrator", HIGH, r"arbitrator[^.]{0,120}(appointed|nominated) (solely )?by (the )?(company|employer|landlord|lessor|service provider|client|supplier|buyer|managing director)", r"mutual|jointly|both parties", "The arbitrator is chosen by one side.", "Does the appointment process raise an independence concern?", None),
    ("no-liability", "Broad exclusion of liability", HIGH, r"(shall not|in no event)[^.]{0,60}(be )?(liable|responsible)[^.]{0,160}(any|whatsoever|howsoever)", None, "One party excludes liability in wide terms.", "Are there carve-outs for wilful default and negligence?", None),
    ("lock-in", "Lock-in period", MED, r"lock-?in", None, "A party cannot exit during this period.", "What does early exit cost?", None),
    ("ip-assignment", "Assignment of all intellectual property", MED, r"(assigns?|vests?|belongs?)[^.]{0,120}(all|any)[^.]{0,40}(intellectual property|work product|inventions?)|(intellectual property|work product|inventions?)[^.]{0,100}(assign|vest|belong|property of)", None, "Rights in work product pass to the other side.", "Does it reach work done before or outside this contract?", None),
    ("entry-without-notice", "Entry without notice", MED, r"(enter|inspect)[^.]{0,80}(premises|property)[^.]{0,80}(without (prior )?notice|at any time)", None, "The owner can enter without warning.", "Should reasonable notice be required?", None),
    ("time-essence", "Time is of the essence", LOW, r"time (is|shall be) (of )?the essence", None, "Delay may allow the other side to end the contract.", "Can the client meet each date?", ("The Indian Contract Act, 1872", "55")),
    ("perpetual", "Perpetual duty", LOW, r"in perpetuity|perpetual(ly)?|indefinitely|survive .{0,40}forever", None, "The obligation has no end date.", "Is a fixed period workable?", None),
]
EXPECTED = {
    "Non-disclosure agreement": ["Term", "Governing law", "Dispute resolution", "Notice"],
    "Employment agreement": ["Term", "Payment", "Termination", "Notice", "Confidentiality", "Governing law"],
    "Rental agreement": ["Term", "Payment", "Security deposit", "Termination", "Notice", "Dispute resolution"],
    "Service agreement": ["Term", "Payment", "Termination", "Limitation of liability", "Confidentiality", "Governing law", "Dispute resolution", "Force majeure"],
    "Agreement to sell": ["Payment", "Term", "Penalty or damages", "Governing law"],
}
PLACEHOLDER = re.compile(r"_{4,}|\.{6,}|\[\s*[●•\-]?\s*(?:insert|date|name|amount|address|●|•)?[^\]\d]{0,40}\]|\bTBD\b|\bto be (?:decided|filled|inserted)\b", re.I)


def assess(db, clause_list: list[dict]) -> dict:
    flags = []
    for c in clause_list:
        for rid, title, level, rx, unless, reason, ask, law in RULES:
            m = re.search(rx, c["text"], re.I)
            if not m or (unless and re.search(unless, c["text"], re.I)):
                continue
            ref = find_section(db, *law) if law else None
            flags.append({"rule": rid, "title": title, "level": level, "points": POINTS[level], "reason": reason, "question": ask, "clause": c["num"],
                          "page": c["page"], "quote": c["text"][:900], "trigger": squash(m[0])[:160],
                          "provision": {"text": f"Section {law[1]}, {law[0]}", "heading": ref.heading, **_where(ref)} if ref else None})
    flags.sort(key=lambda f: -f["points"])
    seen, raw = set(), 0
    for f in flags:
        raw += f["points"] if f["rule"] not in seen else f["points"] // 3
        seen.add(f["rule"])
    score = min(100, raw)
    return {"score": score, "band": "High" if score >= 50 else "Moderate" if score >= 20 else "Low", "flags": flags,
            "method": "Sum of points per rule: high 18, medium 9, low 4. Repeats of a rule count one third. Capped at 100. The score ranks clauses for review and says nothing about legal validity."}


def missing(doc_type: str, clause_list, pages, parties) -> list[dict]:
    out = []
    present = {c for x in clause_list for c in x["categories"]}
    text = "\n".join(p.text for p in pages)
    for c in EXPECTED.get(doc_type, []):
        if c not in present and not re.search(CLAUSES[c], text, re.I):
            out.append({"item": f"{c} clause", "detail": f"No wording on this was found. It is common in a {doc_type.lower()}.", "page": None})
    if doc_type in EXPECTED and not parties:
        out.append({"item": "Named parties", "detail": "The parties could not be read from the opening clause.", "page": None})
    for p in pages:
        for m in PLACEHOLDER.finditer(p.text):
            out.append({"item": "Unfilled blank", "detail": squash(p.text[max(0, m.start() - 60):m.end() + 40]), "page": p.number})
    if doc_type in EXPECTED and not re.search(r"signed|signature|in witness whereof", text, re.I):
        out.append({"item": "Signature block", "detail": "No execution wording was found.", "page": None})
    return out[:30]
