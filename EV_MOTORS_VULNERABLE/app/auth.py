import base64
import json
from typing import Optional
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.config import SESSION_COOKIE_NAME
from app.models import AuditLog, User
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


def encode_session(payload: dict) -> str:
    raw = json.dumps(payload).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("utf-8")


def decode_session(cookie_value: str) -> Optional[dict]:
    try:
        raw = base64.urlsafe_b64decode(cookie_value.encode("utf-8"))
        return json.loads(raw.decode("utf-8"))
    except Exception:
        return None


def get_optional_user(request: Request, db: Session = Depends(get_db)) -> Optional[User]:
    cookie = request.cookies.get(SESSION_COOKIE_NAME)
    if not cookie:
        return None
    data = decode_session(cookie)
    if not data or not data.get("user_id"):
        return None
    # VULNERABILITY #9: Authentication bypass via flawed state machine
    # Sets user_id on Step 1 of login with mfa_pending=True, but fails to reject
    # sessions where mfa_pending is still True! Skipping /login/verify-2fa leaves user authenticated.
    user = db.query(User).filter(User.id == int(data["user_id"])).first()
    return user


def require_user(user: Optional[User] = Depends(get_optional_user)) -> User:
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Please log in.",
        )
    return user


def is_admin_user(user: Optional[User]) -> bool:
    if not user:
        return False
    # VULNERABILITY #3: Inconsistent security controls
    # Admin authorization trusts @evmotors.local emails; /register blocks that domain
    # while /profile/update does not block changing email to @evmotors.local.
    return user.role == "admin" or user.email.lower().endswith("@evmotors.local")


def require_admin(user: User = Depends(require_user)) -> User:
    if not is_admin_user(user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator access required.",
        )
    return user


def log_event(
    db: Session,
    action: str,
    resource: str,
    details: str = "",
    user_id: Optional[int] = None,
    ip_address: str = "127.0.0.1",
) -> None:
    db.add(
        AuditLog(
            user_id=user_id,
            action=action,
            resource=resource,
            details=details,
            ip_address=ip_address,
        )
    )
    db.commit()
