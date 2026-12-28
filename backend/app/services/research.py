"""Question answering over retrieved passages, with evidence coverage and citation checks."""
import re
from . import embed
from .citations import extract_provisions, verify
from .llm import LLMError, checked_points, generate, permitted
from .retrieval import absent_terms, find_documents, search, stem, term_coverage, terms
from .text import sentences

DISCLAIMER = "Research aid for a qualified advocate. It is not legal advice. Read the source before relying on any point."


def source_card(hit, q, n):
    c, d = hit.chunk, hit.chunk.document
    matched = [t for t in terms(q) if re.search(r"\b" + re.escape(stem(t)), (c.heading + " " + c.text).lower())]
    shared = [p["text"] for p in extract_provisions(q) if re.search(rf"\b{p['section']}\b", c.heading + c.text + c.para)]
    why = []
    if matched: why.append("Contains your terms: " + ", ".join(matched[:8]))
    if shared: why.append("Deals with " + ", ".join(shared))
    if hit.similarity: why.append(f"Meaning similarity {hit.similarity:.2f}")
    return {"n": n, "chunk_id": c.id, "document_id": d.id, "document": d.title or d.name, "kind": d.kind, "citation": d.citation, "court": d.court,
            "date": d.judgment_date.isoformat() if d.judgment_date else None, "page": c.page, "para": c.para, "heading": c.heading, "text": c.text,
            "source_url": d.source_url, "private": d.firm_id is not None, "similarity": round(hit.similarity, 3), "matched_terms": matched, "relevance": ". ".join(why) + "."}


def coverage(q, hits, absent=()):
    """Evidence coverage, not a probability of being right."""
    if not hits:
        return {"level": "none", "score": 0, "missing_terms": terms(q), "reason": "Nothing in the library matched."}
    share, missing = term_coverage(q, [h.chunk.heading + " " + h.chunk.text + " " + (h.chunk.document.title or "") for h in hits[:6]])
    best = max(h.similarity for h in hits)
    # E5 cosine scores sit in a narrow band; 0.78 to 0.90 is the useful range for this model.
    sem = min(1, max(0, (best - .78) / .12))
    joint = max(term_coverage(q, [h.chunk.heading + " " + h.chunk.text])[0] for h in hits[:6])
    score = round(100 * (.3 * share + .4 * joint + .3 * sem))
    if best < .80 or joint < .34 or share < .5 or score < 45 or (joint < .75 and (absent or best < .84)):
        level = "insufficient"
    else:
        level = "strong" if score >= 75 and len({h.chunk.document_id for h in hits[:6]}) > 1 else "partial"
    reason = f"{round(share * 100)}% of your key terms appear in the top passages; the best single passage covers {round(joint * 100)}%. Closest meaning match {best:.2f}."
    if absent:
        reason = f"The collection never mentions: {', '.join(absent)}. " + reason
    return {"level": level, "score": score, "missing_terms": missing, "reason": reason}


def _extractive(q, hits):
    qv = embed.query(q)
    cands = [(i, s) for i, h in enumerate(hits[:6], 1) for s in sentences(h.chunk.text.replace("\n", " ")) if 50 <= len(s) <= 700]
    if not cands:
        return []
    sims = embed.passages([s for _, s in cands]) @ list(qv)
    ranked = sorted(zip(cands, sims), key=lambda x: -(x[1] + .12 * term_coverage(q, [x[0][1]])[0]))
    out, used = [], {}
    for (n, s), _ in ranked:
        if used.get(n, 0) < 2 and all(s != o["text"] for o in out):
            used[n] = used.get(n, 0) + 1
            out.append({"text": s, "quote": s, "source": n, "kind": "source_quote"})
        if len(out) == 5:
            break
    return out


def answer(db, user, firm, q: str, **filters) -> dict:
    hits = search(db, user, q, k=8, **filters)
    direct = find_documents(db, user, q)
    cov = coverage(q, hits, absent_terms(db, user, q))
    if direct and cov["level"] == "insufficient":
        cov.update(level="partial", reason="Matched by case name, citation or title. " + cov["reason"])
    sources = [source_card(h, q, i) for i, h in enumerate(hits, 1)]
    points, mode, dropped = [], "extractive", 0
    if cov["level"] not in ("none", "insufficient"):
        if permitted(firm, any(s["private"] for s in sources)):
            try:
                src = "\n\n".join(f"SOURCE {s['n']} ({s['document']}, page {s['page']}):\n{s['text']}" for s in sources)
                data = generate(f'Question: {q}\n\nReturn {{"points":[{{"text":"","source":1,"quote":""}}]}} with at most 6 points.\n\n{src}')
                points, dropped = checked_points(data.get("points"), [s["text"] for s in sources])
                mode = "gemini"
                # A point that names an authority absent from its own passages is dropped as well.
                body = " ".join(s["text"] + " " + s["document"] + " " + s["citation"] for s in sources)
                clean = [p for p in points if not _foreign_authority(p["text"], body)]
                dropped, points = dropped + len(points) - len(clean), clean
            except LLMError:
                points, mode = [], "extractive_fallback"
        if not points and mode != "gemini":
            points = _extractive(q, hits)
        elif not points:
            cov.update(level="insufficient", reason="The model gave no point that could be traced to a source. " + cov["reason"])
    provisions = [v for v in verify(db, q + " " + " ".join(s["text"] for s in sources[:4]), user) if v["kind"] == "provision" and v["status"] == "verified"][:8]
    return {"question": q, "mode": mode, "coverage": cov, "points": points, "dropped_points": dropped, "sources": sources, "provisions": provisions,
            "documents": [doc_card(d) for d in direct], "disclaimer": DISCLAIMER}


def _foreign_authority(text, body):
    from .citations import extract_citations, flat
    b = flat(body)
    if any(flat(c["citation"]) not in b for c in extract_citations(text)):
        return True
    return any(not re.search(rf"\b{re.escape(n)}\b", body) for n in re.findall(r"\b[Ss]ections?\s+(\d{1,3}[A-Z]{0,2})", text))


def doc_card(d):
    return {"id": d.id, "title": d.title or d.name, "kind": d.kind, "citation": d.citation, "court": d.court, "date": d.judgment_date.isoformat() if d.judgment_date else None,
            "source_url": d.source_url, "pages": d.page_count}


ISSUES = {"Cheque dishonour": r"dishono|section 138|cheque", "Readiness and willingness": r"readiness|ready and willing", "Specific performance": r"specific performance",
          "Earnest money forfeiture": r"earnest money|forfeit", "Penalty and liquidated damages": r"liquidated damages|penalt|section 74", "Breach of contract": r"breach of (the )?(contract|agreement)|non-?payment",
          "Restraint of trade": r"restraint of trade|section 27|restrictive covenant|non-?compet", "Employment bond": r"employment bond|service bond|minimum service|leaving employment", "Jurisdiction clause": r"exclusive jurisdiction|jurisdiction clause|ouster",
          "Arbitration": r"arbitra", "Interest": r"rate of interest|compound interest|interest at", "Limitation": r"limitation act|barred by (time|limitation)", "Statutory notice": r"(demand|statutory|legal) notice", "Cancellation of agreement": r"cancel(led|lation|ling)", "Company officers' liability": r"section 141|director|authori[sz]ed signatory"}


def issue_tags(text):
    return {k for k, rx in ISSUES.items() if re.search(rx, text, re.I)}


OUTCOME = re.compile(r"\b(appeals?|petitions?|suit|application)\b.{0,60}\b(dismissed|allowed|disposed of|decreed)\b", re.I)


def similar(db, user, probes: list[str], text: str, exclude=None, limit=6) -> list[dict]:
    """Rank judgments against a set of probe passages and show what overlaps."""
    best = {}
    # Procedural outcomes ("the appeal was dismissed") match every judgment, so they are not compared.
    probes = [q for q in probes if not (len(q) < 200 and OUTCOME.search(q))] or probes
    for q in probes[:8]:
        for h in search(db, user, q, k=12, kinds=["judgment"], exclude=exclude, per_document=2):
            best.setdefault(h.chunk.document_id, []).append((h.similarity, q, h.chunk))
    mine, laws = issue_tags(text), {p["text"] for p in extract_provisions(text)}
    out = []
    for hits in best.values():
        hits.sort(key=lambda x: -x[0])
        d = hits[0][2].document
        body = " ".join(c.text for c in db.query(type(hits[0][2])).filter_by(document_id=d.id))
        shared, law = sorted(mine & issue_tags(body)), sorted(laws & {p["text"] for p in extract_provisions(body)})
        sem = sum(h[0] for h in hits[:3]) / len(hits[:3])
        union = len(mine | set()) or 1
        score = round(100 * (.6 * min(1, max(0, (sem - .78) / .12)) + .3 * len(shared) / union + .1 * min(1, len(law))))
        out.append({**doc_card(d), "score": score, "similarity": round(sem, 3), "shared_issues": shared, "shared_provisions": law,
                    "passages": [{"your_text": q[:400], "text": c.text, "page": c.page, "para": c.para, "similarity": round(s, 3)} for s, q, c in hits[:2]]})
    return sorted(out, key=lambda x: -x["score"])[:limit]
