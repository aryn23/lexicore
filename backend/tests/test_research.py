import json, sys
from pathlib import Path
import pytest
from conftest import firm
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))


@pytest.fixture(scope="module")
def api(app):
    """A small public library: two Acts and two judgments."""
    import seed
    from app.db import SessionLocal
    from app.models import Document
    from app.services import ingest
    root, ids = Path(seed.settings.corpus_dir), []
    with SessionLocal() as db:
        for m in json.loads((root / "manifest.json").read_text()):
            if any(k in m["file"] for k in ("Contract_Act", "Negotiable", "24253_", "40179_")):
                data = (root / m["file"]).read_bytes()
                d = Document(name=m["file"], title=m["title"] or "", kind="judgment" if "judg" in m["file"] else "statute", sha256=m["sha256"], source_url=m["source_url"], storage_path=ingest.store(data, None, "pdf"))
                db.add(d); db.flush(); ids.append(d.id)
        db.commit()
    for i in ids: ingest.process(i)
    return firm(app)


def test_answers_quote_their_sources(api):
    r = api.post("/api/research", json={"question": "Is a cheque notice valid if it demands a different amount from the cheque?"}).json()
    assert r["coverage"]["level"] in ("strong", "partial") and r["points"] and r["mode"] == "extractive"
    for p in r["points"]:
        s = r["sources"][p["source"] - 1]
        assert p["kind"] == "source_quote" and p["quote"] in s["text"].replace("\n", " ")
        assert s["page"] and s["source_url"].startswith("https://") and s["relevance"]
    assert any(s["citation"] == "2025 INSC 1133" for s in r["sources"])


def test_refuses_without_evidence(api):
    r = api.post("/api/research", json={"question": "Grounds for divorce by mutual consent under the Hindu Marriage Act"}).json()
    assert r["coverage"]["level"] == "insufficient" and r["points"] == []


def test_lookup_by_name_and_citation(api):
    for q in ("Vijaya Bank v Prashant Narnaware", "2025 INSC 691"):
        assert api.post("/api/research", json={"question": q}).json()["documents"][0]["citation"] == "2025 INSC 691"


def test_citation_check(api):
    text = ("Section 138 of the Negotiable Instruments Act, 1881 applies. Section 999 of the Indian Contract Act, 1872 is wrong. Section 420 IPC. "
            "See Kaveri Plastics v. Mahdoom Bawa, 2025 INSC 1133. See Wrong Name v. Another Person, 2025 INSC 691. See Imaginary Traders v. Nobody Industries, (2031) 9 SCC 999.")
    got = {c["text"]: c["status"] for c in api.post("/api/citations/verify", json={"text": text}).json()}
    pick = lambda s: next(v for k, v in got.items() if s in k)
    assert pick("Section 138") == "verified" and pick("Section 999") == "not_found" and pick("420") == "unverified"
    assert pick("Kaveri") == "verified" and pick("Wrong Name") == "mismatch" and pick("Imaginary") == "unverified"


def test_brief(api):
    d = next(x for x in api.get("/api/documents?scope=library").json() if x["citation"] == "2025 INSC 691")
    b = api.post(f"/api/documents/{d['id']}/brief").json()
    page = {p["page"]: " ".join(p["text"].split()) for p in api.get(f"/api/documents/{d['id']}").json()["pages"]}
    outcome = next(s for s in b["sections"] if s["key"] == "outcome")["points"]
    assert outcome and b["provisions"] and all(p["page"] in page for p in outcome)
    assert api.get(f"/api/documents/{d['id']}/similar").status_code == 200


def test_library_is_read_only_for_firms(api):
    d = api.get("/api/documents?scope=library").json()[0]
    assert api.delete(f"/api/documents/{d['id']}").status_code == 404
    assert api.patch(f"/api/documents/{d['id']}", json={"access_level": "private"}).status_code == 404


class FakeGemini:
    def __init__(self, reply): self.reply, self.prompts = reply, []
    def __call__(self, prompt, system=""):
        self.prompts.append(prompt)
        return self.reply(prompt) if callable(self.reply) else self.reply


@pytest.fixture
def gemini(monkeypatch):
    from app.config import settings
    from app.services import brief, llm, research
    monkeypatch.setattr(settings, "ai_mode", "auto"); monkeypatch.setattr(settings, "gemini_api_key", "test")
    def use(reply):
        f = FakeGemini(reply)
        for m in (research, brief, llm): monkeypatch.setattr(m, "generate", f)
        return f
    return use


def test_model_points_must_be_traceable(api, gemini):
    def reply(prompt):
        first = prompt.split("SOURCE 1 (")[1].split("\n", 1)[1]
        quote = " ".join(first.split()[:9])
        return {"points": [{"text": "A supported point.", "source": 1, "quote": quote}, {"text": "Invented quote.", "source": 1, "quote": "the court awarded nine hundred crore to the plaintiff"},
                           {"text": "See Ghost v. Phantom, (2019) 3 SCC 111.", "source": 1, "quote": quote}, {"text": "Bad source", "source": 99, "quote": quote}, "junk"]}
    gemini(reply)
    r = api.post("/api/research", json={"question": "Dishonour of cheque for insufficiency of funds", "scope": "library"}).json()
    assert r["mode"] == "gemini" and [p["text"] for p in r["points"]] == ["A supported point."] and r["dropped_points"] == 4
    assert r["points"][0]["kind"] == "interpretation"


def test_private_text_needs_opt_in(app, gemini, api):
    f, a = gemini({"points": []}), firm(app)
    a.upload("m.txt", "The tungsten consignment for Project Heron was rejected by the buyer at Surat on 9 June 2024.")
    q = {"question": "Why was the tungsten consignment for Project Heron rejected?", "scope": "firm"}
    r = a.post("/api/research", json=q).json()
    assert f.prompts == [] and r["mode"] == "extractive" and r["points"]
    d = a.post("/api/drafts", json={"category": "nda", "title": "NDA"}).json()
    body = {"passage": "The Receiving Party keeps it secret.", "instruction": "Make formal"}
    assert a.post(f"/api/drafts/{d['id']}/rewrite", json=body).status_code == 403 and f.prompts == []
    a.patch("/api/firm", json={"external_ai_allowed": True})
    a.post("/api/research", json=q)
    assert len(f.prompts) == 1


def test_drafts(api):
    r = api.post("/api/drafts", json={"category": "legal_notice", "title": "Notice", "fields": {"client_name": "A & B <Traders>", "facts": "First fact.\nSecond fact.", "notice_date": "2024-03-05"}}).json()
    assert "1. First fact.\n\n2. Second fact." in r["content"] and "5 March 2024" in r["content"]
    assert "[Recipient: to be supplied]" in r["blanks"]
    s = api.put(f"/api/drafts/{r['id']}", json={"title": "Notice", "content": r["content"] + "\n\nMore ₹ 500.", "version": 1})
    assert s.json()["version"] == 2
    assert api.put(f"/api/drafts/{r['id']}", json={"title": "Notice", "content": "stale", "version": 1}).status_code == 409
    import io, docx, pymupdf
    w = docx.Document(io.BytesIO(api.get(f"/api/drafts/{r['id']}/export?format=docx").content))
    assert "Review by a qualified advocate" in w.sections[0].header.paragraphs[0].text
    p = pymupdf.open(stream=api.get(f"/api/drafts/{r['id']}/export?format=pdf").content)
    assert all("Review by a qualified advocate" in x.get_text() for x in p) and "A & B <Traders>" in p[0].get_text()
    for t in api.get("/api/drafts/templates").json():
        x = api.post("/api/drafts", json={"category": t["key"], "title": t["name"]}).json()
        assert x["blanks"] and "{" not in x["content"], t["key"]
        assert api.get(f"/api/drafts/suggestions/{t['key']}").json()["clauses"]
    assert len(api.get("/api/drafts/templates").json()) == 8


def test_paragraph_numbers_match_the_judgment(api):
    """A quoted notice inside this judgment has its own numbering, which must not leak into pinpoints."""
    from app.db import SessionLocal
    from app.models import Chunk, Document
    with SessionLocal() as db:
        rows = db.query(Chunk).join(Document).filter(Document.citation == "2025 INSC 1133").all()
        at = lambda s: {c.para for c in rows if s in c.text}
        assert at("The Court observed that the demand in the notice has to be made") == {"5.2.3"}
        assert at("A failure in above regard") == {"8.1"}
        assert "7" not in at("That you have defrauded my client")
