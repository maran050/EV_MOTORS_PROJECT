import hashlib
import secrets
from datetime import datetime, timedelta
from typing import Optional, Tuple
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.config import (
    PREAUTH_COOKIE_NAME,
    PREAUTH_TTL_MINUTES,
    SESSION_COOKIE_NAME,
    SESSION_TTL_HOURS,
)
from app.models import AuditLog, User, UserSession
from database.db import get_db

ph = PasswordHasher()


def verify_password(plain_password: str, password_hash: str) -> bool:
    try:
        return ph.verify(password_hash, plain_password)
    except VerifyMismatchError:
        return False
    except Exception:
        return False


def hash_password(plain_password: str) -> str:
    return ph.hash(plain_password)


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def create_server_session(
    db: Session,
    user: User,
    state: str = "authenticated",
) -> Tuple[str, UserSession]:
    raw_token = secrets.token_urlsafe(32)
    csrf_token = secrets.token_urlsafe(24)
    ttl = (
        timedelta(minutes=PREAUTH_TTL_MINUTES)
        if state == "mfa_pending"
        else timedelta(hours=SESSION_TTL_HOURS)
    )
    sess = UserSession(
        token_hash=_hash_token(raw_token),
        user_id=user.id,
        state=state,
        csrf_token=csrf_token,
        expires_at=datetime.utcnow() + ttl,
    )
    db.add(sess)
    db.commit()
    db.refresh(sess)
    return raw_token, sess


def get_active_session(request: Request, db: Session) -> Optional[UserSession]:
    raw_token = request.cookies.get(SESSION_COOKIE_NAME)
    if not raw_token:
        return None
    sess = (
        db.query(UserSession)
        .filter(
            UserSession.token_hash == _hash_token(raw_token),
            UserSession.state == "authenticated",
            UserSession.expires_at > datetime.utcnow(),
        )
        .first()
    )
    return sess


def get_preauth_session(request: Request, db: Session) -> Optional[UserSession]:
    raw_token = request.cookies.get(PREAUTH_COOKIE_NAME)
    if not raw_token:
        return None
    return (
        db.query(UserSession)
        .filter(
            UserSession.token_hash == _hash_token(raw_token),
            UserSession.state == "mfa_pending",
            UserSession.expires_at > datetime.utcnow(),
        )
        .first()
    )


def revoke_session_by_token(db: Session, raw_token: Optional[str]) -> None:
    if not raw_token:
        return
    sess = db.query(UserSession).filter(UserSession.token_hash == _hash_token(raw_token)).first()
    if sess:
        db.delete(sess)
        db.commit()


def get_optional_user(request: Request, db: Session = Depends(get_db)) -> Optional[User]:
    # Strictly requires a fully authenticated, non-expired server-side session.
    # mfa_pending pre-auth tokens are NEVER treated as authenticated!
    sess = get_active_session(request, db)
    if not sess:
        return None
    return db.query(User).filter(User.id == sess.user_id).first()


def require_user(
    request: Request,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_optional_user),
) -> User:
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Complete sign-in including 2FA.",
        )
    return user


def is_admin_user(user: Optional[User]) -> bool:
    # Strict RBAC: ONLY explicit admin role grants admin access (never email domain).
    return bool(user and user.role == "admin")


def require_admin(
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
) -> User:
    if not is_admin_user(user):
        log_event(
            db,
            action="unauthorized_admin_attempt",
            resource=str(request.url.path),
            details=f"User {user.username} denied admin access",
            user_id=user.id,
            ip_address=request.client.host if request.client else "127.0.0.1",
            severity="warning",
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator role required.",
        )
    return user


def log_event(
    db: Session,
    action: str,
    resource: str,
    details: str = "",
    user_id: Optional[int] = None,
    ip_address: str = "127.0.0.1",
    severity: str = "info",
) -> None:
    db.add(
        AuditLog(
            user_id=user_id,
            action=action,
            resource=resource,
            details=details,
            ip_address=ip_address,
            severity=severity,
        )
    )
    db.commit()
