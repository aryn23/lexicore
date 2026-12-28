"""Single-document analysis, cross-document checks and version comparison."""
import difflib, re
from sklearn.feature_extraction.text import TfidfVectorizer
from . import nlp, risk
from .brief import extractive_summary
from .citations import verify
from .text import Page, sentences, squash

CONTRACTS = set(risk.EXPECTED) | {"Unclassified"}


def analyse(db, doc, pages: list[Page], user) -> dict:
    text = "\n".join(p.text for p in pages)
    t = nlp.document_type(text) if doc.kind == "document" else {"type": doc.kind.title(), "basis": "Set at ingestion."}
    cls, parties = nlp.clauses(pages), nlp.parties(text)

    def located(fn):
        out, seen = [], set()
        for p in pages:
            flat = squash(p.text)
            for x in fn(flat):
                key = x.get("iso") or x.get("value")
                if key not in seen:
                    seen.add(key)
                    out.append({"text": x["text"], "value": x.get("iso") or x.get("value"), "page": p.number,
                                "quote": flat[max(0, x["start"] - 90):x["end"] + 90]})
        return out[:60]

    is_contract = t["type"] in CONTRACTS and doc.kind == "document"
    return {
        "document_type": t, "summary": extractive_summary(pages, 6), "parties": parties, "people": nlp.people(text), "dates": located(nlp.dates),
        "amounts": located(nlp.amounts), "addresses": nlp.addresses(text), "clauses": cls[:200], "obligations": nlp.obligations(cls) if is_contract else [],
        "risk": risk.assess(db, cls) if is_contract else None, "missing": risk.missing(t["type"], cls, pages, parties),
        "citations": verify(db, text[:150_000], user)[:60], "ocr_pages": [p.number for p in pages if p.ocr],
    }


def _units(pages):
    out = []
    for c in nlp.clauses(pages):
        top = c["num"].split(".")[0]
        if out and not c["num"] and not c["heading"] and out[-1]["num"]:
            out[-1]["text"] += "\n" + c["text"]
        elif out and top and out[-1]["num"] == c["num"]:
            out[-1]["text"] += "\n" + c["text"]
        else:
            out.append(dict(c))
    return out


def _diff(a, b):
    x, y = re.findall(r"\S+|\n", a), re.findall(r"\S+|\n", b)
    out = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, x, y, autojunk=False).get_opcodes():
        if op == "equal":
            out.append(["same", " ".join(x[i1:i2])])
        else:
            if i2 > i1: out.append(["del", " ".join(x[i1:i2])])
            if j2 > j1: out.append(["add", " ".join(y[j1:j2])])
    return out


def compare(pages_a, pages_b) -> dict:
    A, B = _units(pages_a), _units(pages_b)
    if not A or not B:
        return {"changes": [], "counts": {}, "note": "One of the documents has no readable clauses."}
    vec = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, token_pattern=r"(?u)\b\w+\b").fit([u["text"] for u in A + B])
    sim = (vec.transform([u["text"] for u in A]) @ vec.transform([u["text"] for u in B]).T).toarray()
    pairs = []
    for i, a in enumerate(A):
        for j, b in enumerate(B):
            s = sim[i][j] + (0.25 if a["heading"] and a["heading"].lower() == b["heading"].lower() else 0) + (0.03 if a["num"] and a["num"] == b["num"] else 0)
            if s >= 0.42:
                pairs.append((s, i, j))
    left, right = {}, {}
    for s, i, j in sorted(pairs, reverse=True):
        if i not in left and j not in right:
            left[i], right[j] = j, i
    changes, same = [], 0

    def values(text):
        return ({(a["value"], a["text"]) for a in nlp.amounts(text)}, {(d["iso"], d["text"]) for d in nlp.dates(text)},
                {squash(m[0]).lower() for m in re.finditer(r"\b\(?\d+\)?\s*(?:\(\w+\)\s*)?(?:calendar |working |business )?(?:days?|months?|years?|%|per ?cent)", text, re.I)},
                {(o["party"], o["type"]) for o in nlp.obligations([{"text": text, "num": "", "page": 1}])})

    def item(kind, a, b):
        ta, tb = a["text"] if a else "", b["text"] if b else ""
        va, vb = values(ta), values(tb)
        def delta(k):
            ka, kb = {x[0] if isinstance(x, tuple) else x for x in va[k]}, {x[0] if isinstance(x, tuple) else x for x in vb[k]}
            show = lambda vs, other: sorted(x[1] if isinstance(x, tuple) else x for x in vs if (x[0] if isinstance(x, tuple) else x) not in other)
            r = {"before": show(va[k], kb), "after": show(vb[k], ka)}
            return r if r["before"] or r["after"] else None
        resp = None
        if va[3] != vb[3]:
            f = lambda s: sorted(f"{p if p != 'Not stated' else 'Party not named'}: {t}" for p, t in s)
            resp = {"before": f(va[3] - vb[3]), "after": f(vb[3] - va[3])}
        u = b or a
        return {"kind": kind, "heading": u["heading"], "num_a": a and a["num"], "num_b": b and b["num"], "page_a": a and a["page"], "page_b": b and b["page"],
                "text_a": ta, "text_b": tb, "diff": _diff(ta, tb) if a and b else None, "amounts": delta(0), "dates": delta(1), "periods": delta(2), "responsibilities": resp}

    for j, b in enumerate(B):
        if j not in right:
            changes.append((j, item("added", None, b)))
        elif squash(A[right[j]]["text"]).lower() != squash(b["text"]).lower():
            changes.append((j, item("modified", A[right[j]], b)))
        else:
            same += 1
    for i, a in enumerate(A):
        if i not in left:
            changes.append((i - 0.5, item("removed", a, None)))
    changes = [c for _, c in sorted(changes, key=lambda x: x[0])]
    n = lambda k: sum(c["kind"] == k for c in changes)
    return {"changes": changes, "counts": {"added": n("added"), "removed": n("removed"), "modified": n("modified"), "unchanged": same,
            "financial": sum(bool(c["amounts"]) for c in changes), "dates": sum(bool(c["dates"] or c["periods"]) for c in changes), "responsibilities": sum(bool(c["responsibilities"]) for c in changes)}}


# --- Contradictions -------------------------------------------------------------------------------
NEG = re.compile(r"\bno\b(?!s?\.|\s*\d)|\b(not|never|denies|denied|refused|failed to|without|neither|nor)\b|n['’]t\b", re.I)
COMMON = set("the a an of to in on at by for and or that this it is was were be been has had have he she they his her their its i we my our with from as which who whom would said state states stated mr ms mrs shri smt rs dated date day under any all also then there did do does not no never".split())


def _content(s):
    s = nlp.MONEY.sub(" ", nlp.DATE.sub(" ", s)).lower()
    return {re.sub(r"(ing|ed|es|s)$", "", w) for w in re.findall(r"[a-z]{3,}", s) if w not in COMMON}


def statements(doc_id, pages: list[Page]) -> list[dict]:
    out = []
    for p in pages:
        # Numbered paragraphs start a new statement even when the PDF leaves no blank line between them.
        for block in re.split(r"\n\s*\n|\n(?=\s*\d{1,2}[.)]\s)", p.text):
            for s in sentences(squash(block)):
                s = re.sub(r"^\d{1,2}[.)]\s+", "", s)
                w = _content(s)
                if 25 <= len(s) <= 700 and len(w) >= 3:
                    out.append({"doc": doc_id, "page": p.number, "text": s, "words": w, "dates": nlp.dates(s), "amounts": nlp.amounts(s), "neg": bool(NEG.search(s))})
    return out


def contradictions(sts: list[dict]) -> list[dict]:
    """Pairs from different documents that describe the same matter but differ in date, amount or polarity."""
    from .embed import passages
    sts = sts[:1500]
    if len({s["doc"] for s in sts}) < 2:
        return []
    masked = [re.sub(r"\s+", " ", NEG.sub(" ", nlp.MONEY.sub(" AMOUNT ", nlp.DATE.sub(" DATE ", s["text"])))) for s in sts]
    sim = passages(masked)
    sim = sim @ sim.T
    best = {}
    for i, a in enumerate(sts):
        for j in range(i + 1, len(sts)):
            b = sts[j]
            if a["doc"] == b["doc"] or sim[i][j] < 0.86:
                continue
            shared = a["words"] & b["words"]
            overlap = len(shared) / min(len(a["words"]), len(b["words"]))
            if len(shared) < 3 or overlap < 0.4:
                continue
            s = round(float(0.5 * sim[i][j] + 0.5 * overlap), 3)
            topic = ", ".join(sorted(shared, key=len, reverse=True)[:5])
            da, db_ = _dates(a), _dates(b)
            if da and db_ and not _same_dates(da, db_):
                _keep(best, "date", a, b, s, " and ".join(d["text"] for d in a["dates"]), " and ".join(d["text"] for d in b["dates"]), f"Both passages appear to describe the same event (shared terms: {topic}) but give different dates.")
            va, vb = {x["value"] for x in a["amounts"]}, {x["value"] for x in b["amounts"]}
            if va and vb and not va & vb:
                _keep(best, "amount", a, b, s, ", ".join(x["text"] for x in a["amounts"]), ", ".join(x["text"] for x in b["amounts"]), f"Both passages appear to describe the same sum (shared terms: {topic}) but state different amounts.")
            if a["neg"] != b["neg"] and overlap >= 0.55 and sim[i][j] >= 0.89:
                _keep(best, "statement", a, b, s, "Negative statement" if a["neg"] else "Positive statement", "Negative statement" if b["neg"] else "Positive statement", f"One passage affirms and the other denies what looks like the same matter (shared terms: {topic}).")
    return sorted(best.values(), key=lambda f: -f["similarity"])[:60]


def _dates(s):
    return {d["iso"] for d in s["dates"]}


def _same_dates(a, b):
    return any(x == y or (("----" in x or "----" in y) and x[5:] == y[5:]) for x in a for y in b)


def _keep(best, kind, a, b, s, va, vb, why):
    # One finding per pair of documents and pair of values; the closest-matching passages represent it.
    key = (kind, a["doc"], b["doc"], va if kind != "statement" else a["text"], vb if kind != "statement" else b["text"])
    if key not in best or best[key]["similarity"] < s:
        best[key] = {"kind": kind, "doc_a": a["doc"], "doc_b": b["doc"], "page_a": a["page"], "page_b": b["page"], "quote_a": a["text"], "quote_b": b["text"],
                     "value_a": va[:300], "value_b": vb[:300], "similarity": s, "explanation": why}
