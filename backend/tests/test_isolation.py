"""Another firm's data must be unreachable, and restricted documents must stay restricted inside a firm."""
import pytest
from conftest import PW, Api, firm, member

SECRET = "Confidential memo. The zirconium settlement figure for Project Falconer is Rs. 77,00,000 and was agreed on 4 May 2024 in Nagpur."


def case(api, **kw):
    r = api.post("/api/cases", json={"title": "Matter One", **kw}); assert r.status_code == 201, r.text
    return r.json()


def test_other_firm_gets_404_everywhere(two_firms):
    a, b = two_firms
    cl = a.post("/api/clients", json={"name": "Alpha Client"}).json()
    c = case(a, client_id=cl["id"])
    d = a.upload("memo.txt", SECRET, case_id=c["id"])["documents"][0]
    t = a.post("/api/tasks", json={"title": "Do it", "case_id": c["id"]}).json()
    h = a.post("/api/hearings", json={"case_id": c["id"], "scheduled_at": "2027-01-05T10:00:00+05:30"}).json()
    dr = a.post("/api/drafts", json={"category": "nda", "title": "NDA"}).json()
    for p in [f"clients/{cl['id']}", f"cases/{c['id']}", f"cases/{c['id']}/intelligence", f"cases/{c['id']}/similar", f"documents/{d['id']}", f"documents/{d['id']}/file", f"documents/{d['id']}/status", f"documents/{d['id']}/report", f"documents/{d['id']}/similar", f"drafts/{dr['id']}", f"drafts/{dr['id']}/export"]:
        assert a.get("/api/" + p).status_code in (200, 409), p
        assert b.get("/api/" + p).status_code == 404, p
    for m, p, body in [("patch", f"cases/{c['id']}", {"title": "Hacked"}), ("put", f"clients/{cl['id']}", {"name": "Hacked"}), ("patch", f"tasks/{t['id']}", {"done": True}), ("post", f"cases/{c['id']}/notes", {"body": "x"}), ("patch", f"documents/{d['id']}", {"access_level": "firm"}),
                       ("post", f"documents/{d['id']}/analysis", {}), ("post", f"documents/{d['id']}/brief", {}), ("post", f"cases/{c['id']}/intelligence", {}), ("put", f"drafts/{dr['id']}", {"title": "zz", "content": "x", "version": 1}), ("patch", f"users/{a.user['id']}", {"role": "paralegal"})]:
        assert getattr(b, m)("/api/" + p, json=body).status_code == 404, p
    assert b.delete(f"/api/documents/{d['id']}").status_code == 404
    assert b.delete(f"/api/tasks/{t['id']}").status_code == 404
    # References to another firm's rows are refused when creating records.
    own = case(b)
    for p, body in [("cases", {"title": "Matter", "client_id": cl["id"]}), ("cases", {"title": "Matter", "member_ids": [a.user["id"]]}), ("tasks", {"title": "Task", "case_id": c["id"]}), ("tasks", {"title": "Task", "assignee_id": a.user["id"]}), ("hearings", {"case_id": c["id"], "scheduled_at": "2027-01-05T10:00:00Z"}), ("drafts", {"category": "nda", "title": "NDA", "case_id": c["id"]}), ("research", {"question": "zirconium", "case_id": c["id"]})]:
        assert b.post("/api/" + p, json=body).status_code in (400, 404), p
    mine = b.upload("x.txt", "An unrelated note about delivery dates and other office matters.")["documents"][0]
    for p, body in [("compare", {"before_id": d["id"], "after_id": mine["id"]}), ("inconsistencies", {"document_ids": [d["id"], mine["id"]]})]:
        assert b.post("/api/" + p, json=body).status_code == 404
    assert b.http.post("/api/documents", files=[("files", ("y.txt", b"hello there, some text"))], data={"case_id": c["id"]}).status_code == 404
    assert own["id"] != c["id"]
    for p in ("clients", "cases", "documents?scope=all", "tasks", "hearings", "drafts", "users", "audit", "dashboard"):
        body = b.get("/api/" + p).text
        assert "Alpha Client" not in body and "memo.txt" not in body and a.user["id"] not in body, p


def test_search_never_crosses_firms(two_firms):
    a, b = two_firms
    a.upload("memo.txt", SECRET)
    q = {"question": "What is the zirconium settlement figure for Project Falconer?"}
    assert "77,00,000" in a.post("/api/research", json=q).text
    r = b.post("/api/research", json=q)
    assert "77,00,000" not in r.text and r.json()["points"] == []
    assert r.json()["coverage"]["level"] in ("none", "insufficient")
    from app.services import embed, vectors
    v = embed.query(q["question"])
    ids = [d["id"] for d in a.get("/api/documents").json()]
    assert vectors.search(a.user["firm"]["id"], v, ids, 5) and not vectors.search(b.user["firm"]["id"], v, ids, 5)


def test_document_levels_inside_a_firm(app, two_firms):
    a, _ = two_firms
    on, off = member(app, a, "associate"), member(app, a, "associate")
    partner = member(app, a, "partner")
    c = case(a, member_ids=[on.user["id"]])
    team = on.upload("team.txt", SECRET, case_id=c["id"], access_level="case_team")["documents"][0]["id"]
    priv = on.upload("private.txt", "Private note. The obsidian ledger is kept in the Kolhapur office safe.", access_level="private")["documents"][0]["id"]
    see = lambda u, i: u.get(f"/api/documents/{i}").status_code == 200
    assert [see(u, team) for u in (on, off, partner, a)] == [True, False, True, True]
    assert [see(u, priv) for u in (on, off, partner, a)] == [True, False, False, True]
    q = {"question": "zirconium settlement figure Project Falconer"}
    assert "77,00,000" in on.post("/api/research", json=q).text and "77,00,000" not in off.post("/api/research", json=q).text
    assert "Kolhapur" not in partner.post("/api/research", json={"question": "where is the obsidian ledger kept"}).text
    on.post(f"/api/cases/{c['id']}/intelligence")
    assert "77,00,000" in on.get(f"/api/cases/{c['id']}/intelligence").text
    assert "77,00,000" not in off.get(f"/api/cases/{c['id']}/intelligence").text
    assert "team.txt" not in off.get(f"/api/cases/{c['id']}").text + off.get("/api/dashboard").text
    # An outsider cannot add themselves to the team to gain access.
    assert off.patch(f"/api/cases/{c['id']}", json={"title": "Matter One", "member_ids": [off.user["id"]]}).status_code == 403
    # A duplicate check must not reveal a file the uploader cannot see.
    dup = off.upload("copy.txt", "Private note. The obsidian ledger is kept in the Kolhapur office safe.")
    assert dup["rejected"] == [] and off.get(f"/api/documents/{dup['documents'][0]['id']}").json()["duplicate_of"] is None
    assert off.patch(f"/api/documents/{team}", json={"access_level": "firm"}).status_code == 404


def test_roles_and_sessions(app, two_firms):
    a, _ = two_firms
    p = member(app, a, "paralegal")
    assert p.get("/api/audit").status_code == 403
    assert p.post("/api/users", json={"full_name": "Zed", "email": "z@z.example.com", "role": "admin", "password": PW}).status_code == 403
    assert p.patch("/api/firm", json={"external_ai_allowed": True}).status_code == 403
    assert a.patch(f"/api/users/{a.user['id']}", json={"role": "partner"}).status_code == 400
    assert a.patch(f"/api/users/{p.user['id']}", json={"is_active": False}).status_code == 200
    assert p.get("/api/cases").status_code == 401
    assert a.post("/api/auth/refresh").status_code in (200, 401)
    assert a.post("/api/auth/logout").status_code == 204
    assert a.get("/api/cases").status_code == 401
    assert Api(app).get("/api/cases").status_code == 401


def test_token_forgery_and_throttle(app):
    import jwt
    a = firm(app)
    good = jwt.decode(a.http.headers["Authorization"][7:], options={"verify_signature": False})
    for t in (jwt.encode(good, "y" * 40, "HS256"), jwt.encode(good, None, "none"), "junk"):
        assert Api(app, t).get("/api/cases").status_code == 401
    codes = [Api(app).post("/api/auth/login", json={"email": "nobody@x.example.com", "password": "wrong"}).status_code for _ in range(9)]
    assert codes[:8] == [401] * 8 and codes[8] == 429


def test_audit_log_is_append_only(app):
    a = firm(app)
    from app.db import SessionLocal
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError
    a.upload("n.txt", "A short office note about filing and court fees.")
    acts = {x["action"] for x in a.get("/api/audit").json()}
    assert {"firm.created", "document.uploaded"} <= acts
    for q in ("UPDATE audit_logs SET action='x'", "DELETE FROM audit_logs"):
        with SessionLocal() as db, pytest.raises(DBAPIError):
            db.execute(text(q))
