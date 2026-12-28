"""Clients, cases, tasks, hearings and the dashboard."""
from datetime import date, datetime, timedelta
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import AwareDatetime, BaseModel, EmailStr, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session
from ..db import get_db
from ..models import AuditLog, Case, CaseNote, Client, Document, Draft, Hearing, Task, User, now
from ..security import audit, current_user, firm_document_rule, owned, require

router = APIRouter(prefix="/api", tags=["Practice"])
S = lambda n, d="": Field(d, max_length=n)


def apply(row, body):
    data = body.model_dump(exclude_unset=True)
    changed = {k: [str(getattr(row, k))[:120], str(v)[:120]] for k, v in data.items() if hasattr(row, k) and getattr(row, k) != v}
    for k, v in data.items():
        if hasattr(row, k):
            setattr(row, k, v)
    return changed


class ClientIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    kind: Literal["individual", "company", "trust", "government"] = "individual"
    email: EmailStr | Literal[""] = ""
    phone: str = S(40)
    address: str = S(1000)
    notes: str = S(5000)
    is_active: bool = True


class CaseIn(BaseModel):
    title: str = Field(min_length=3, max_length=300)
    client_id: str | None = None
    case_number: str = S(120)
    category: str = S(60, "Civil")
    court: str = S(200)
    judge: str = S(200)
    status: Literal["active", "on_hold", "closed"] = "active"
    stage: str = S(80)
    opposing_party: str = S(200)
    summary: str = S(8000)
    filed_on: date | None = None
    limitation_date: date | None = None
    member_ids: list[str] | None = None


class NoteIn(BaseModel):
    body: str = Field(min_length=1, max_length=8000)


class TaskIn(BaseModel):
    title: str = Field(min_length=2, max_length=300)
    detail: str = S(4000)
    case_id: str | None = None
    assignee_id: str | None = None
    priority: Literal["low", "normal", "high"] = "normal"
    due_on: date | None = None


class TaskEdit(TaskIn):
    title: str | None = Field(None, min_length=2, max_length=300)
    done: bool | None = None


class HearingIn(BaseModel):
    case_id: str
    scheduled_at: AwareDatetime
    court: str = S(200)
    purpose: str = S(300)
    reminder_days: int = Field(3, ge=0, le=60)
    status: Literal["scheduled", "adjourned", "completed"] = "scheduled"
    outcome: str = S(4000)


cols = lambda r, *ks: {k: getattr(r, k) for k in ks}
client_out = lambda c: cols(c, "id", "name", "kind", "email", "phone", "address", "notes", "is_active", "created_at")
case_out = lambda c: {**cols(c, "id", "title", "case_number", "category", "court", "judge", "status", "stage", "opposing_party", "summary", "filed_on", "limitation_date", "client_id", "created_at", "updated_at"),
                      "client": c.client.name if c.client else None, "members": [{"id": m.id, "full_name": m.full_name, "role": m.role} for m in c.members]}
task_out = lambda t: {**cols(t, "id", "title", "detail", "priority", "due_on", "completed_at", "case_id", "assignee_id"), "case": t.case.title if t.case else None, "assignee": t.assignee.full_name if t.assignee else None}
hearing_out = lambda h: {**cols(h, "id", "case_id", "scheduled_at", "court", "purpose", "reminder_days", "status", "outcome"), "case": h.case.title, "reminder_due": h.status == "scheduled" and now() <= h.scheduled_at <= now() + timedelta(days=h.reminder_days)}
doc_out = lambda d: cols(d, "id", "name", "title", "kind", "doc_type", "status", "error", "page_count", "ocr_pages", "access_level", "case_id", "created_at", "size", "citation", "court", "judgment_date", "source_url", "publisher", "duplicate_of", "legal_category", "uploaded_by")


@router.get("/clients")
def clients(q: str = "", user: User = Depends(current_user), db: Session = Depends(get_db)):
    counts = dict(db.execute(select(Case.client_id, func.count()).where(Case.firm_id == user.firm_id, Case.status != "closed").group_by(Case.client_id)).all())
    s = select(Client).where(Client.firm_id == user.firm_id)
    if q: s = s.where(or_(Client.name.icontains(q, autoescape=True), Client.email.icontains(q, autoescape=True), Client.phone.icontains(q, autoescape=True)))
    return [{**client_out(c), "open_cases": counts.get(c.id, 0)} for c in db.scalars(s.order_by(Client.name))]


@router.post("/clients", status_code=201)
def add_client(body: ClientIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = Client(firm_id=user.firm_id, **body.model_dump())
    db.add(c); db.flush()
    audit(db, user, "client.created", "client", c.id, request, name=c.name); db.commit()
    return client_out(c)


@router.get("/clients/{id_}")
def client(id_: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = owned(db, Client, id_, user)
    cases = list(db.scalars(select(Case).where(Case.client_id == c.id, Case.firm_id == user.firm_id).order_by(Case.created_at.desc())))
    ids = [c.id] + [x.id for x in cases]
    history = db.scalars(select(AuditLog).where(AuditLog.firm_id == user.firm_id, AuditLog.entity_id.in_(ids), AuditLog.entity_type.in_(["client", "case"])).order_by(AuditLog.id.desc()).limit(30))
    return {**client_out(c), "cases": [case_out(x) for x in cases], "history": [{"at": a.created_at, "action": a.action, "user": a.user.full_name if a.user else "", "detail": a.detail} for a in history]}


@router.put("/clients/{id_}")
def edit_client(id_: str, body: ClientIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = owned(db, Client, id_, user)
    audit(db, user, "client.updated", "client", c.id, request, name=c.name, changed=list(apply(c, body))); db.commit()
    return client_out(c)


def _members(db, user, ids):
    found = list(db.scalars(select(User).where(User.id.in_(ids), User.firm_id == user.firm_id, User.is_active)))
    if len(found) != len(set(ids)):
        raise HTTPException(400, "One of the team members was not found in your firm")
    return found


@router.get("/cases")
def cases(q: str = "", status: str = "", user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = select(Case).where(Case.firm_id == user.firm_id)
    if status: s = s.where(Case.status == status)
    if q: s = s.where(or_(*[f.icontains(q, autoescape=True) for f in (Case.title, Case.case_number, Case.opposing_party, Case.court)]))
    nxt = dict(db.execute(select(Hearing.case_id, func.min(Hearing.scheduled_at)).where(Hearing.firm_id == user.firm_id, Hearing.status == "scheduled", Hearing.scheduled_at >= now()).group_by(Hearing.case_id)).all())
    return [{**case_out(c), "next_hearing": nxt.get(c.id)} for c in db.scalars(s.order_by(Case.updated_at.desc()))]


@router.post("/cases", status_code=201)
def add_case(body: CaseIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if body.client_id: owned(db, Client, body.client_id, user)
    c = Case(firm_id=user.firm_id, **body.model_dump(exclude={"member_ids"}))
    c.members = _members(db, user, body.member_ids or [user.id])
    db.add(c); db.flush()
    audit(db, user, "case.created", "case", c.id, request, title=c.title); db.commit()
    return case_out(c)


@router.get("/cases/{id_}")
def case(id_: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = owned(db, Case, id_, user)
    get = lambda m, o: list(db.scalars(select(m).where(m.case_id == c.id, m.firm_id == user.firm_id).order_by(o)))
    docs = db.scalars(select(Document).where(Document.case_id == c.id, firm_document_rule(user)).order_by(Document.created_at.desc()))
    return {**case_out(c), "notes": [{**cols(n, "id", "body", "created_at"), "author": n.author.full_name} for n in get(CaseNote, CaseNote.created_at.desc())], "tasks": [task_out(t) for t in get(Task, Task.due_on)],
            "hearings": [hearing_out(h) for h in get(Hearing, Hearing.scheduled_at)], "documents": [doc_out(d) for d in docs], "drafts": [cols(d, "id", "title", "category", "version", "updated_at") for d in get(Draft, Draft.updated_at.desc())]}


@router.patch("/cases/{id_}")
def edit_case(id_: str, body: CaseIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = owned(db, Case, id_, user)
    if body.client_id: owned(db, Client, body.client_id, user)
    if body.member_ids is not None:
        before = sorted(m.full_name for m in c.members)
        new = _members(db, user, body.member_ids)
        if {m.id for m in new} != {m.id for m in c.members}:
            # Team membership opens case-team documents, so it is treated as a permission change.
            if user.role not in ("admin", "partner"):
                raise HTTPException(403, "Only an admin or partner can change the case team")
            c.members = new
            audit(db, user, "case.team_changed", "case", c.id, request, title=c.title, before=before, after=sorted(m.full_name for m in new))
    changed = apply(c, body)
    if changed:
        audit(db, user, "case.updated", "case", c.id, request, title=c.title, changed=changed)
    db.commit()
    return case_out(c)


@router.post("/cases/{id_}/notes", status_code=201)
def add_note(id_: str, body: NoteIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = owned(db, Case, id_, user)
    n = CaseNote(firm_id=user.firm_id, case_id=c.id, author_id=user.id, body=body.body)
    db.add(n)
    audit(db, user, "case.note_added", "case", c.id, request, title=c.title); db.commit()
    return {"id": n.id, "body": n.body, "created_at": n.created_at, "author": user.full_name}


def _links(db, user, body):
    if body.case_id: owned(db, Case, body.case_id, user)
    if getattr(body, "assignee_id", None): owned(db, User, body.assignee_id, user)


@router.get("/tasks")
def tasks(open_only: bool = False, mine: bool = False, user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = select(Task).where(Task.firm_id == user.firm_id)
    if open_only: s = s.where(Task.completed_at.is_(None))
    if mine: s = s.where(Task.assignee_id == user.id)
    return [task_out(t) for t in db.scalars(s.order_by(Task.completed_at.isnot(None), Task.due_on.nulls_last()).limit(300))]


@router.post("/tasks", status_code=201)
def add_task(body: TaskIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _links(db, user, body)
    t = Task(firm_id=user.firm_id, **body.model_dump())
    db.add(t); db.flush()
    audit(db, user, "task.created", "task", t.id, request, title=t.title); db.commit()
    return task_out(t)


@router.patch("/tasks/{id_}")
def edit_task(id_: str, body: TaskEdit, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    t = owned(db, Task, id_, user)
    _links(db, user, body)
    apply(t, body)
    if t.title is None: raise HTTPException(422, "A task needs a title")
    if body.done is not None: t.completed_at = now() if body.done else None
    audit(db, user, "task.completed" if body.done else "task.updated", "task", t.id, request, title=t.title); db.commit()
    return task_out(t)


@router.delete("/tasks/{id_}", status_code=204)
def delete_task(id_: str, request: Request, user: User = Depends(require("admin", "partner", "associate")), db: Session = Depends(get_db)):
    t = owned(db, Task, id_, user)
    audit(db, user, "task.deleted", "task", t.id, request, title=t.title)
    db.delete(t); db.commit()


@router.get("/hearings")
def hearings(start: datetime | None = None, end: datetime | None = None, user: User = Depends(current_user), db: Session = Depends(get_db)):
    s = select(Hearing).where(Hearing.firm_id == user.firm_id)
    if start: s = s.where(Hearing.scheduled_at >= start)
    if end: s = s.where(Hearing.scheduled_at < end)
    return [hearing_out(h) for h in db.scalars(s.order_by(Hearing.scheduled_at).limit(500))]


@router.post("/hearings", status_code=201)
def add_hearing(body: HearingIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = owned(db, Case, body.case_id, user)
    h = Hearing(firm_id=user.firm_id, **body.model_dump())
    h.court = h.court or c.court
    db.add(h); db.flush()
    audit(db, user, "hearing.created", "case", c.id, request, title=c.title, at=h.scheduled_at.isoformat()); db.commit()
    return hearing_out(h)


@router.put("/hearings/{id_}")
def edit_hearing(id_: str, body: HearingIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    h = owned(db, Hearing, id_, user)
    c = owned(db, Case, body.case_id, user)
    changed = apply(h, body)
    audit(db, user, "hearing.updated", "case", c.id, request, title=c.title, changed=changed); db.commit()
    db.refresh(h)
    return hearing_out(h)


@router.get("/dashboard")
def dashboard(user: User = Depends(current_user), db: Session = Depends(get_db)):
    f = user.firm_id
    status = dict(db.execute(select(Case.status, func.count()).where(Case.firm_id == f).group_by(Case.status)).all())
    category = db.execute(select(Case.category, func.count()).where(Case.firm_id == f, Case.status != "closed").group_by(Case.category).order_by(func.count().desc())).all()
    today = date.today()
    open_tasks = select(func.count()).select_from(Task).where(Task.firm_id == f, Task.completed_at.is_(None))
    visible = firm_document_rule(user)
    recent = db.scalars(select(Document).where(visible).order_by(Document.created_at.desc()).limit(6))
    seen = select(AuditLog.entity_id, func.max(AuditLog.created_at).label("at")).where(AuditLog.firm_id == f, AuditLog.user_id == user.id, AuditLog.action == "document.viewed").group_by(AuditLog.entity_id).subquery()
    accessed = db.execute(select(Document, seen.c.at).join(seen, seen.c.entity_id == Document.id).where(or_(Document.firm_id.is_(None), visible)).order_by(seen.c.at.desc()).limit(6)).all()
    # Other people's document and research activity can hint at restricted files, so juniors see their own trail only.
    log = select(AuditLog).where(AuditLog.firm_id == f, ~AuditLog.action.startswith("auth."))
    if user.role not in ("admin", "partner"): log = log.where(AuditLog.user_id == user.id)
    act = lambda q: [{"at": a.created_at, "action": a.action, "user": a.user.full_name if a.user else "", "detail": a.detail, "entity_type": a.entity_type, "entity_id": a.entity_id} for a in db.scalars(q.order_by(AuditLog.id.desc()).limit(8))]
    weeks = [today - timedelta(days=today.weekday()) + timedelta(weeks=i) for i in range(8)]
    hs = [h.scheduled_at.date() for h in db.scalars(select(Hearing).where(Hearing.firm_id == f, Hearing.status == "scheduled", Hearing.scheduled_at >= now() - timedelta(days=7)))]
    return {"active": status.get("active", 0), "on_hold": status.get("on_hold", 0), "closed": status.get("closed", 0), "open_tasks": db.scalar(open_tasks), "overdue_tasks": db.scalar(open_tasks.where(Task.due_on < today)),
            "categories": [{"name": c or "Uncategorised", "count": n} for c, n in category], "workload": [{"week": w, "hearings": sum(w <= d < w + timedelta(days=7) for d in hs)} for w in weeks],
            "hearings": [hearing_out(h) for h in db.scalars(select(Hearing).where(Hearing.firm_id == f, Hearing.status == "scheduled", Hearing.scheduled_at >= now()).order_by(Hearing.scheduled_at).limit(6))],
            "tasks": [task_out(t) for t in db.scalars(select(Task).where(Task.firm_id == f, Task.completed_at.is_(None)).order_by(Task.due_on.nulls_last()).limit(7))],
            "limitation": [{"id": c.id, "title": c.title, "date": c.limitation_date} for c in db.scalars(select(Case).where(Case.firm_id == f, Case.status != "closed", Case.limitation_date.between(today, today + timedelta(days=60))).order_by(Case.limitation_date))],
            "uploads": [doc_out(d) for d in recent], "accessed": [{**doc_out(d), "at": at} for d, at in accessed], "activity": act(log), "ai_activity": act(log.where(AuditLog.action.startswith("ai.")))}
