import hashlib, secrets
from datetime import timedelta
import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session
from .config import settings
from .db import get_db
from .models import AuditLog, AuthSession, CaseMember, Document, User, now

ROLES = ("admin", "partner", "associate", "paralegal")
hasher = PasswordHasher()
_DUMMY = hasher.hash(secrets.token_hex(16))
bearer = HTTPBearer(auto_error=False)


def check_password(user: User | None, password: str) -> bool:
    """Always does the same hashing work, so timing does not reveal which emails exist."""
    try:
        return hasher.verify(user.password_hash if user else _DUMMY, password) and user is not None
    except (VerifyMismatchError, InvalidHashError):
        return False


def new_refresh(db: Session, user: User) -> tuple[str, AuthSession]:
    raw = secrets.token_urlsafe(48)
    s = AuthSession(user_id=user.id, refresh_hash=hash_token(raw), expires_at=now() + timedelta(days=settings.refresh_token_days))
    db.add(s)
    db.flush()
    return raw, s


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def access_token(user: User, session: AuthSession) -> str:
    return jwt.encode({"sub": user.id, "sid": session.id, "typ": "access", "iat": now(),
                       "exp": now() + timedelta(minutes=settings.access_token_minutes)}, settings.jwt_secret, "HS256")


def current_user(request: Request, cred: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = Depends(get_db)) -> User:
    denied = HTTPException(401, "Sign in to continue")
    if not cred:
        raise denied
    try:
        claims = jwt.decode(cred.credentials, settings.jwt_secret, algorithms=["HS256"], options={"require": ["exp", "sub", "sid"]})
    except jwt.PyJWTError:
        raise denied
    # Role, status and session are read fresh, so removing access takes effect at once.
    user, session = db.get(User, claims["sub"]), db.get(AuthSession, claims["sid"])
    if not user or not user.is_active or not session or session.revoked_at or session.user_id != user.id:
        raise denied
    request.state.sid = session.id
    return user


def require(*roles):
    def dep(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(403, "Your role does not allow this action")
        return user
    return dep


def owned(db: Session, model, id_: str | None, user: User):
    """Fetch a firm-owned row. Another firm's row looks exactly like a missing one."""
    row = db.get(model, id_) if id_ else None
    if row is None or row.firm_id != user.firm_id:
        raise HTTPException(404, f"{model.__name__} not found")
    return row


def firm_document_rule(user: User):
    """SQL condition for documents of the user's own firm that this user may read."""
    rule = [Document.access_level == "firm", Document.uploaded_by == user.id]
    team = Document.case_id.in_(select(CaseMember.case_id).where(CaseMember.user_id == user.id))
    if user.role in ("admin", "partner"):
        rule.append(Document.access_level == "case_team")
    else:
        rule.append(and_(Document.access_level == "case_team", team))
    if user.role == "admin":
        rule.append(Document.access_level == "private")
    return and_(Document.firm_id == user.firm_id, or_(*rule))


def readable_documents(user: User):
    return or_(Document.firm_id.is_(None), firm_document_rule(user))


def get_document(db: Session, id_: str, user: User, own_only=False) -> Document:
    rule = firm_document_rule(user) if own_only else readable_documents(user)
    doc = db.scalar(select(Document).where(Document.id == id_, rule))
    if not doc:
        raise HTTPException(404, "Document not found")
    return doc


def audit(db: Session, user: User, action: str, entity_type="", entity_id="", request: Request | None = None, **detail):
    db.add(AuditLog(firm_id=user.firm_id, user_id=user.id, action=action, entity_type=entity_type, entity_id=entity_id or "",
                    detail=detail, ip=(request.client.host if request and request.client else "")))
