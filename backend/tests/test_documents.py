import sys
from pathlib import Path
import pytest
from conftest import firm
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import seed


@pytest.fixture(scope="module")
def api(app):
    return firm(app)


@pytest.fixture(scope="module")
def case_id(api):
    c = api.post("/api/cases", json={"title": "Sample cheque case", "category": "Cheque dishonour", "summary": "A cheque was dishonoured for insufficient funds."}).json()["id"]
    for n, b in [("notice.docx", seed.make_docx(seed.NOTICE)), ("reply.docx", seed.make_docx(seed.REPLY)), ("witness.pdf", seed.make_pdf(seed.WITNESS)), ("memo scan.pdf", seed.make_pdf(seed.MEMO, True))]:
        assert not api.upload(n, b, case_id=c)["rejected"]
    assert all(d["status"] == "ready" for d in api.get(f"/api/documents?case_id={c}").json())
    return c


def test_ocr(api, case_id):
    d = next(x for x in api.get(f"/api/documents?case_id={case_id}").json() if "scan" in x["name"])
    assert d["ocr_pages"] == 1
    assert "004512" in api.get(f"/api/documents/{d['id']}").json()["pages"][0]["text"]


def test_contradictions_timeline_and_review(api, case_id):
    r = api.post(f"/api/cases/{case_id}/intelligence").json()
    date = [f for f in r["findings"] if f["kind"] == "date"]
    assert any({f["value_a"], f["value_b"]} == {"12 January 2024", "15 January 2024"} for f in date)
    assert any({f["name_a"], f["name_b"]} == {"notice.docx", "witness.pdf"} for f in date)
    assert any(f["kind"] == "statement" and "004512" in f["quote_a"] + f["quote_b"] for f in r["findings"]), r["findings"]
    assert all("false" not in f["explanation"].lower() for f in r["findings"])
    dates = [e["date"] for e in r["timeline"] if e["date"][0] != "-"]
    assert dates == sorted(dates) and any(e["conflict"] for e in r["timeline"])
    texts = {d["id"]: " ".join(p["text"] for p in api.get(f"/api/documents/{d['id']}").json()["pages"]) for d in r["documents"]}
    for f in r["findings"]:
        assert f["quote_a"][:40] in " ".join(texts[f["doc_a"]].split())
    assert any("Annexure C" in g["item"] for g in r["gaps"])
    assert any("Kulkarni" in w["value"] for w in r["witnesses"])
    f = date[0]
    assert api.patch(f"/api/findings/{f['id']}", json={"status": "confirmed", "note": "Checked"}).json()["status"] == "confirmed"
    again = api.post(f"/api/cases/{case_id}/intelligence").json()
    assert next(x for x in again["findings"] if x["id"] == f["id"])["note"] == "Checked"
    assert len(again["findings"]) == len(r["findings"])


@pytest.fixture(scope="module")
def contracts(api):
    return [api.upload(n, seed.make_docx(t))["documents"][0]["id"] for n, t in (("v1.docx", seed.V1), ("v2.docx", seed.V2))]


def test_compare(api, contracts):
    r = api.post("/api/compare", json={"before_id": contracts[0], "after_id": contracts[1]}).json()
    by = {c["heading"]: c for c in r["changes"]}
    assert by["Fee"]["kind"] == "modified" and by["Fee"]["amounts"] == {"before": ["Rs. 2,00,000"], "after": ["Rs. 2,75,000"]}
    assert by["Term"]["dates"]["after"] == ["1 May 2024"]
    assert by["Indemnity"]["kind"] == "added" and by["Non-compete"]["kind"] == "added" and by["Liability"]["kind"] == "removed"
    assert "Confidentiality" not in by and "Services" not in by


def test_risk_flags_are_explained(api, contracts):
    r = api.post(f"/api/documents/{contracts[1]}/analysis").json()
    rules = {f["rule"] for f in r["risk"]["flags"]}
    assert {"unlimited-indemnity", "post-term-restraint", "one-sided-termination", "sole-arbitrator", "auto-renew", "high-interest"} <= rules
    assert all(f["reason"] and f["quote"] and f["question"] for f in r["risk"]["flags"])
    base = api.post(f"/api/documents/{contracts[0]}/analysis").json()["risk"]
    assert base["score"] < 20 < r["risk"]["score"], base
    assert {(p["name"], p["role"]) for p in r["parties"]} == {("Meridian Foods Private Limited", "Client"), ("Orbit Logistics LLP", "Service Provider")}
    assert "invalid" not in str(r["risk"]).lower() and "unenforceable" not in str(r["risk"]).lower()
    for f in ("pdf", "docx"):
        x = api.get(f"/api/documents/{contracts[1]}/report?format={f}")
        assert x.status_code == 200 and len(x.content) > 1500


def test_upload_rules(api):
    for name, data in [("a.exe", b"MZ123"), ("fake.pdf", b"not a pdf"), ("empty.txt", b""), ("fake.docx", b"PK00")]:
        r = api.upload(name, data)
        assert r["rejected"] and not r["documents"], name
    bad = api.upload("broken.pdf", b"%PDF-1.4 garbage")["documents"][0]
    assert api.get(f"/api/documents/{bad['id']}/status").json()["status"] == "failed"
    d = api.upload("../../etc/x.txt", "Notes about a lease of shop premises in Pune.")["documents"][0]
    assert "/" not in d["name"]
    assert api.upload("again.txt", "Notes about a lease of shop premises in Pune.")["rejected"][0]["document_id"] == d["id"]
    same = api.upload("other.docx", seed.make_docx("Notes about a lease of shop premises in Pune."))["documents"][0]
    assert api.get(f"/api/documents/{same['id']}/status").json()["duplicate_of"] == d["id"]
    assert api.delete(f"/api/documents/{d['id']}").status_code == 204
    assert api.get(f"/api/documents/{d['id']}").status_code == 404
    assert api.http.post("/api/documents", files=[("files", ("t.txt", b"some words here"))], data={"access_level": "case_team"}).status_code == 400
