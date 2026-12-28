import time
from collections import defaultdict, deque
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session
from ..config import settings
from ..db import get_db
from ..models import AuditLog, AuthSession, Firm, User, now
from ..security import access_token, audit, check_password, current_user, hash_token, hasher, new_refresh, owned, require
from ..services import llm

router = APIRouter(prefix="/api", tags=["Accounts"])
COOKIE = "lexicore_refresh"
_fails: dict[str, deque] = defaultdict(deque)
Password = Field(min_length=10, max_length=128)


def throttle(*keys, limit=8, window=900):
    t = time.monotonic()
    for k in keys:
        q = _fails[k]
        while q and t - q[0] > window:
            q.popleft()
        if len(q) >= limit:
            raise HTTPException(429, "Too many attempts. Wait 15 minutes and try again.")


class Register(BaseModel):
    firm_name: str = Field(min_length=2, max_length=200)
    city: str = Field("", max_length=120)
    full_name: str = Field(min_length=2, max_length=160)
    email: EmailStr
    password: str = Password


class Login(BaseModel):
    email: EmailStr
    password: str = Field(max_length=128)


class NewUser(BaseModel):
    full_name: str = Field(min_length=2, max_length=160)
    email: EmailStr
    role: Literal["admin", "partner", "associate", "paralegal"]
    password: str = Password


class EditUser(BaseModel):
    full_name: str | None = Field(None, min_length=2, max_length=160)
    role: Literal["admin", "partner", "associate", "paralegal"] | None = None
    is_active: bool | None = None


class ChangePassword(BaseModel):
    current: str = Field(max_length=128)
    new: str = Password


class EditFirm(BaseModel):
    name: str | None = Field(None, min_length=2, max_length=200)
    city: str | None = Field(None, max_length=120)
    external_ai_allowed: bool | None = None


def profile(u: User, firm: Firm):
    return {"id": u.id, "email": u.email, "full_name": u.full_name, "role": u.role,
            "firm": {"id": firm.id, "name": firm.name, "city": firm.city, "external_ai_allowed": firm.external_ai_allowed},
            "ai": {"configured": llm.configured(), "model": settings.gemini_model if llm.configured() else None}}


def start(db, user, response):
    raw, s = new_refresh(db, user)
    response.set_cookie(COOKIE, raw, max_age=settings.refresh_token_days * 86400, httponly=True, samesite="strict", secure=settings.environment == "production", path="/api/auth")
    return {"access_token": access_token(user, s), "user": profile(user, db.get(Firm, user.firm_id))}


@router.post("/auth/register", status_code=201)
def register(body: Register, request: Request, response: Response, db: Session = Depends(get_db)):
    ip = "reg:" + (request.client.host if request.client else "")
    throttle(ip, limit=20)
    _fails[ip].append(time.monotonic())
    email = body.email.lower()
    if db.scalar(select(User.id).where(User.email == email)):
        raise HTTPException(409, "An account with this email already exists")
    firm = Firm(name=body.firm_name.strip(), city=body.city.strip())
    db.add(firm); db.flush()
    user = User(firm_id=firm.id, email=email, full_name=body.full_name.strip(), role="admin", password_hash=hasher.hash(body.password))
    db.add(user); db.flush()
    audit(db, user, "firm.created", "firm", firm.id, request)
    out = start(db, user, response)
    db.commit()
    return out


@router.post("/auth/login")
def login(body: Login, request: Request, response: Response, db: Session = Depends(get_db)):
    email = body.email.lower()
    key = "login:" + email
    throttle(key)
    user = db.scalar(select(User).where(User.email == email))
    if not check_password(user, body.password) or not user.is_active:
        _fails[key].append(time.monotonic())
        if user:
            audit(db, user, "auth.login_failed", "user", user.id, request); db.commit()
        raise HTTPException(401, "Email or password is incorrect")
    _fails.pop(key, None)
    out = start(db, user, response)
    audit(db, user, "auth.login", "user", user.id, request)
    db.commit()
    return out


@router.post("/auth/refresh")
def refresh(request: Request, db: Session = Depends(get_db)):
    raw = request.cookies.get(COOKIE)
    s = db.scalar(select(AuthSession).where(AuthSession.refresh_hash == hash_token(raw))) if raw else None
    user = db.get(User, s.user_id) if s else None
    if not s or s.revoked_at or s.expires_at < now() or not user or not user.is_active:
        raise HTTPException(401, "Sign in to continue")
    return {"access_token": access_token(user, s), "user": profile(user, db.get(Firm, user.firm_id))}


@router.post("/auth/logout", status_code=204)
def logout(request: Request, response: Response, user: User = Depends(current_user), db: Session = Depends(get_db)):
    db.get(AuthSession, request.state.sid).revoked_at = now()
    audit(db, user, "auth.logout", "user", user.id, request)
    db.commit()
    response.delete_cookie(COOKIE, path="/api/auth")


@router.post("/auth/password", status_code=204)
def change_password(body: ChangePassword, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not check_password(user, body.current):
        raise HTTPException(400, "Your current password is incorrect")
    user.password_hash = hasher.hash(body.new)
    db.execute(update(AuthSession).where(AuthSession.user_id == user.id, AuthSession.id != request.state.sid).values(revoked_at=now()))
    audit(db, user, "auth.password_changed", "user", user.id, request)
    db.commit()


def person(u):
    return {"id": u.id, "full_name": u.full_name, "email": u.email, "role": u.role, "is_active": u.is_active}


@router.get("/users")
def users(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return [person(u) for u in db.scalars(select(User).where(User.firm_id == user.firm_id).order_by(User.full_name))]


@router.post("/users", status_code=201)
def add_user(body: NewUser, request: Request, user: User = Depends(require("admin")), db: Session = Depends(get_db)):
    email = body.email.lower()
    if db.scalar(select(User.id).where(User.email == email)):
        raise HTTPException(409, "An account with this email already exists")
    u = User(firm_id=user.firm_id, email=email, full_name=body.full_name, role=body.role, password_hash=hasher.hash(body.password))
    db.add(u); db.flush()
    audit(db, user, "user.created", "user", u.id, request, name=u.full_name, role=u.role)
    db.commit()
    return person(u)


@router.patch("/users/{id_}")
def edit_user(id_: str, body: EditUser, request: Request, user: User = Depends(require("admin")), db: Session = Depends(get_db)):
    u = owned(db, User, id_, user)
    before = {"role": u.role, "is_active": u.is_active}
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(u, k, v)
    db.flush()
    if not db.scalar(select(func.count()).select_from(User).where(User.firm_id == user.firm_id, User.role == "admin", User.is_active)):
        raise HTTPException(400, "A firm needs at least one active admin")
    if not u.is_active:
        db.execute(update(AuthSession).where(AuthSession.user_id == u.id).values(revoked_at=now()))
    audit(db, user, "user.permissions_changed", "user", u.id, request, name=u.full_name, before=before, after={"role": u.role, "is_active": u.is_active})
    db.commit()
    return person(u)


@router.patch("/firm")
def edit_firm(body: EditFirm, request: Request, user: User = Depends(require("admin")), db: Session = Depends(get_db)):
    firm = db.get(Firm, user.firm_id)
    changes = body.model_dump(exclude_none=True)
    for k, v in changes.items():
        setattr(firm, k, v)
    audit(db, user, "firm.settings_changed", "firm", firm.id, request, **changes)
    db.commit()
    return profile(user, firm)


@router.get("/audit")
def audit_log(before: int | None = None, action: str = "", user: User = Depends(require("admin", "partner")), db: Session = Depends(get_db)):
    q = select(AuditLog).where(AuditLog.firm_id == user.firm_id)
    if before: q = q.where(AuditLog.id < before)
    if action: q = q.where(AuditLog.action.startswith(action, autoescape=True))
    return [{"id": a.id, "at": a.created_at, "user": a.user.full_name if a.user else "", "action": a.action, "entity_type": a.entity_type, "entity_id": a.entity_id, "detail": a.detail, "ip": a.ip}
            for a in db.scalars(q.order_by(AuditLog.id.desc()).limit(60))]
