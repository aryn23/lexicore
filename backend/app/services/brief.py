"""Case briefs and summaries. The local engine selects sentences verbatim; Gemini, when allowed, writes points that must quote their source."""
import re
from . import nlp
from .citations import extract_citations, extract_provisions
from .llm import LLMError, checked_points, generate
from .text import Page, segments, sentences

CUES = {
    "background": (r"leave granted|challenge[sd]?|arises? (out of|from)|assail|aggrieved|filed (a |an )?(suit|appeal|complaint|petition)|present appeal|impugned", 0, .3),
    "facts": (r"\bon \d|entered into|agreement|cheque|paid|issued|executed|appointed|terminated|loan|possession|dated", .02, .45),
    "issues": (r"question[s]? (that |which )?(arises?|falls?|of law|for|before)|issue[s]? (that |which )?(arises?|falls?|for|before)|whether|point for (determination|consideration)", 0, 1),
    "arguments": (r"(learned|senior) (senior )?(counsel|advocate|solicitor)|contended|submitted (that|on behalf)|submission|argued|urged", .05, .8),
    "findings": (r"we (are of|find|hold|have no|do not|agree|conclude|see no|reject)|in our (view|opinion|considered)|this court (holds|finds|is of)|it is (clear|evident|settled|trite)|cannot be (said|held)", .3, 1),
    "outcome": (r"appeals? (is|are|stands?|fails?|succeeds?|deserves?)|(hereby |accordingly )(dismissed|allowed|set aside|disposed)|set aside|dismissed|allowed|restored|no order as to costs|petitions? (is|are|stand)", .8, 1),
}
TITLES = {"background": "Case background", "facts": "Relevant facts", "issues": "Legal issues", "arguments": "Arguments", "findings": "Court findings", "outcome": "Outcome"}


def _sents(pages, kind="judgment"):
    segs = segments(pages, kind)
    out = [(s.num, s.page, x) for s in segs for x in sentences(s.text)]
    return [x for x in out if 45 <= len(x[2]) <= 650 and not re.match(r"^\d+\s", x[2])]


def pick(pages: list[Page], n=4) -> dict:
    ss = _sents(pages)
    total = max(1, len(ss))
    used, out = set(), {}
    for sec in ("outcome", "issues", "findings", "arguments", "background", "facts"):
        rx, lo, hi = CUES[sec]
        scored = []
        for i, (num, page, s) in enumerate(ss):
            pos = i / total
            if i in used or not lo <= pos <= hi:
                continue
            hits = len(re.findall(rx, s, re.I))
            if hits:
                score = hits + (0.6 if 80 < len(s) < 420 else 0) + {"outcome": 3 * pos, "background": 1.5 * (1 - pos), "facts": 1 - pos, "issues": 1.5 * (1 - pos) + (1 if "?" in s else 0)}.get(sec, 0)
                scored.append((score, i))
        top = sorted(i for _, i in sorted(scored, reverse=True)[:n])
        used.update(top)
        out[sec] = [{"text": ss[i][2], "quote": ss[i][2], "page": ss[i][1], "para": ss[i][0], "kind": "source_quote"} for i in top]
    return out


def extractive_summary(pages: list[Page], n=5) -> list[dict]:
    """Pick the sentences closest to the document's own vocabulary centre, in reading order."""
    from sklearn.feature_extraction.text import TfidfVectorizer
    ss = _sents(pages, "document")[:600]
    if not ss:
        return []
    try:
        X = TfidfVectorizer(stop_words="english", sublinear_tf=True).fit_transform([s[2] for s in ss])
    except ValueError:
        return []
    c = X.mean(axis=0).A1 if hasattr(X.mean(axis=0), "A1") else X.mean(axis=0)
    score = X @ c
    chosen = []
    for i in sorted(range(len(ss)), key=lambda i: -(score[i] * (1.25 if i < len(ss) * .15 else 1))):
        if all((X[i] @ X[j].T).sum() < .5 for j in chosen):
            chosen.append(i)
        if len(chosen) == n:
            break
    return [{"text": ss[i][2], "page": ss[i][1], "para": ss[i][0], "kind": "source_quote"} for i in sorted(chosen)]


def build(doc, pages: list[Page], use_llm: bool) -> dict:
    text = "\n".join(p.text for p in pages)
    sections, mode, dropped = pick(pages), "extractive", 0
    if use_llm:
        try:
            sections, dropped = _llm(pages)
            mode = "gemini"
        except LLMError:
            mode = "extractive_fallback"
    provisions = {}
    for p in extract_provisions(text):
        provisions.setdefault(p["text"], 0)
        provisions[p["text"]] = len(re.findall(rf"\b{p['section']}\b", text))
    seen, precedents = set(), []
    for c in extract_citations(text):
        if c["citation"].upper() != (doc.citation or "").upper() and c["citation"] not in seen:
            seen.add(c["citation"])
            page = next((p.number for p in pages if re.sub(r"\s+", "", c["citation"]) in re.sub(r"\s+", "", p.text)), None)
            precedents.append({"case_name": c["case_name"], "citation": c["citation"], "page": page})
    return {"document_id": doc.id, "title": doc.title or doc.name, "citation": doc.citation, "court": doc.court, "date": doc.judgment_date.isoformat() if doc.judgment_date else None,
            "source_url": doc.source_url, "mode": mode, "dropped_points": dropped, "parties": [x.strip() for x in re.split(r"\s+v\.\s+", doc.title)] if " v. " in doc.title else [],
            "sections": [{"key": k, "title": TITLES[k], "points": sections.get(k, [])} for k in TITLES],
            "provisions": [k for k, _ in sorted(provisions.items(), key=lambda x: -x[1])[:15]], "precedents": precedents[:25]}


def _llm(pages):
    # Long judgments: opening, closing and the passages the local engine rated useful.
    picked = {p["page"] for v in pick(pages, 6).values() for p in v}
    use = [p for i, p in enumerate(pages) if i < 6 or i >= len(pages) - 4 or p.number in picked][:45]
    src = "\n\n".join(f"SOURCE {i} (page {p.number}):\n{p.text}" for i, p in enumerate(use, 1))
    data = generate(f'''Prepare a case brief from the SOURCE passages. Return {{"background":[],"facts":[],"issues":[],"arguments":[],"findings":[],"outcome":[]}}.
Each list holds up to 4 objects {{"text": "one or two plain sentences", "source": passage number, "quote": "exact words from that passage"}}.\n\n{src}''')
    out, dropped = {}, 0
    for k in TITLES:
        kept, d = checked_points(data.get(k), [p.text for p in use])
        dropped += d
        out[k] = [{**x, "page": use[x["source"] - 1].number, "para": ""} for x in kept]
    if not any(out.values()):
        raise LLMError("No point survived quote checking.")
    return out, dropped
