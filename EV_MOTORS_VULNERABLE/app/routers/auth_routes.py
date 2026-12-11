import secrets
from typing import Optional
from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.auth import (
    decode_session,
    encode_session,
    get_optional_user,
    hash_password,
    log_event,
    require_user,
    verify_password,
)
from app.cart_utils import get_or_create_cart
from app.config import BASE_DIR, EMAIL_TRUNCATE_LEN, SESSION_COOKIE_NAME
from app.models import Address, User
from app.routers.shop import base_context
from database.db import get_db

router = APIRouter()
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request, db: Session = Depends(get_db), user: Optional[User] = Depends(get_optional_user)):
    ctx = base_context(request, db, user)
    ctx.update({"error": None})
    return templates.TemplateResponse(request, "login.html", ctx)


@router.post("/login")
def login_submit(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db),
):
    user = db.query(User).filter(User.username == username.strip()).first()
    if not user or not verify_password(password, user.password_hash):
        ctx = base_context(request, db, None)
        ctx.update({"error": "Invalid username or password."})
        return templates.TemplateResponse(request, "login.html", ctx, status_code=401)

    if user.mfa_enabled:
        # VULNERABILITY #9: Authentication bypass via flawed state machine
        # Sets full user_id in session cookie before 2FA is verified.
        # Skipping /login/verify-2fa leaves the user logged in!
        token = encode_session({"user_id": user.id, "role": user.role, "mfa_pending": True})
        resp = RedirectResponse(url="/login/verify-2fa", status_code=303)
        resp.set_cookie(SESSION_COOKIE_NAME, token, httponly=True, samesite="lax")
        return resp

    token = encode_session({"user_id": user.id, "role": user.role, "mfa_pending": False})
    resp = RedirectResponse(url="/profile", status_code=303)
    resp.set_cookie(SESSION_COOKIE_NAME, token, httponly=True, samesite="lax")
    get_or_create_cart(request, db, user, resp)
    log_event(db, "login_success", "auth", f"User {user.username} logged in", user.id)
    return resp


@router.get("/login/verify-2fa", response_class=HTMLResponse)
def verify_2fa_page(request: Request, db: Session = Depends(get_db)):
    ctx = base_context(request, db, get_optional_user(request, db))
    ctx.update({"error": None})
    return templates.TemplateResponse(request, "verify_2fa.html", ctx)


@router.post("/login/verify-2fa")
def verify_2fa_submit(
    request: Request,
    code: str = Form(...),
    db: Session = Depends(get_db),
):
    cookie = request.cookies.get(SESSION_COOKIE_NAME)
    data = decode_session(cookie) if cookie else None
    if not data or not data.get("user_id"):
        return RedirectResponse(url="/login", status_code=303)

    user = db.query(User).filter(User.id == int(data["user_id"])).first()
    if not user or (user.mfa_code and code.strip() != user.mfa_code):
        ctx = base_context(request, db, user)
        ctx.update({"error": "Invalid 2FA verification code."})
        return templates.TemplateResponse(request, "verify_2fa.html", ctx, status_code=401)

    token = encode_session({"user_id": user.id, "role": user.role, "mfa_pending": False})
    resp = RedirectResponse(url="/profile", status_code=303)
    resp.set_cookie(SESSION_COOKIE_NAME, token, httponly=True, samesite="lax")
    get_or_create_cart(request, db, user, resp)
    log_event(db, "mfa_verified", "auth", f"User {user.username} completed 2FA", user.id)
    return resp


@router.get("/logout")
def logout():
    resp = RedirectResponse(url="/", status_code=303)
    resp.delete_cookie(SESSION_COOKIE_NAME)
    return resp


@router.get("/register", response_class=HTMLResponse)
def register_page(request: Request, db: Session = Depends(get_db), user: Optional[User] = Depends(get_optional_user)):
    ctx = base_context(request, db, user)
    ctx.update({"error": None})
    return templates.TemplateResponse(request, "register.html", ctx)


def _register_user_logic(
    db: Session,
    username: str,
    email: str,
    password: str,
    full_name: str,
    phone: str = "",
) -> User:
    clean_username = username.strip()
    raw_email = email.strip().lower()

    # VULNERABILITY #3: /register blocks @evmotors.local, whereas /profile/update does not!
    if raw_email.endswith("@evmotors.local"):
        raise ValueError("Internal @evmotors.local email addresses cannot be registered publicly.")

    # VULNERABILITY #6: Inconsistent handling of exceptional input
    # Validates restricted VIP domain and uniqueness BEFORE truncating email to 24 chars.
    # Registering 'vipcorp@evmotors-vip.com.evil.com' passes this check, then truncates to 'vipcorp@evmotors-vip.com'!
    if raw_email.endswith("@evmotors-vip.com"):
        raise ValueError("VIP Fleet email domain requires corporate onboarding.")

    if db.query(User).filter((User.username == clean_username) | (User.email == raw_email)).first():
        raise ValueError("Username or email already registered.")

    # Truncation happens AFTER validation
    stored_email = raw_email[:EMAIL_TRUNCATE_LEN]

    if db.query(User).filter(User.email == stored_email).first():
        raise ValueError("Email conflict after normalization.")

    new_user = User(
        username=clean_username,
        email=stored_email,
        password_hash=hash_password(password),
        full_name=full_name.strip(),
        phone=phone.strip(),
        role="customer",
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    return new_user


@router.post("/register")
def register_submit(
    request: Request,
    username: str = Form(...),
    email: str = Form(...),
    password: str = Form(...),
    full_name: str = Form(...),
    phone: str = Form(""),
    db: Session = Depends(get_db),
):
    try:
        user = _register_user_logic(db, username, email, password, full_name, phone)
    except ValueError as exc:
        ctx = base_context(request, db, None)
        ctx.update({"error": str(exc)})
        return templates.TemplateResponse(request, "register.html", ctx, status_code=400)

    token = encode_session({"user_id": user.id, "role": user.role, "mfa_pending": False})
    resp = RedirectResponse(url="/profile", status_code=303)
    resp.set_cookie(SESSION_COOKIE_NAME, token, httponly=True, samesite="lax")
    get_or_create_cart(request, db, user, resp)
    return resp


class RegisterApiBody(BaseModel):
    username: str
    email: str
    password: str
    full_name: str = ""
    phone: str = ""


@router.post("/api/auth/register")
def api_register(body: RegisterApiBody, db: Session = Depends(get_db)):
    try:
        user = _register_user_logic(db, body.username, body.email, body.password, body.full_name, body.phone)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"id": user.id, "username": user.username, "email": user.email, "role": user.role}


@router.get("/profile", response_class=HTMLResponse)
def profile_page(
    request: Request,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_optional_user),
):
    if not user:
        return RedirectResponse(url="/login", status_code=303)
    addresses = db.query(Address).filter(Address.user_id == user.id).all()
    ctx = base_context(request, db, user)
    ctx.update({"addresses": addresses, "message": None, "error": None})
    return templates.TemplateResponse(request, "profile.html", ctx)


@router.post("/profile/update", response_class=HTMLResponse)
def profile_update_form(
    request: Request,
    full_name: str = Form(...),
    email: str = Form(...),
    phone: str = Form(""),
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    # VULNERABILITY #3: Inconsistent security controls
    # Unlike /register, profile update fails to block @evmotors.local domain!
    clean_email = email.strip().lower()
    conflict = db.query(User).filter(User.email == clean_email, User.id != user.id).first()
    addresses = db.query(Address).filter(Address.user_id == user.id).all()
    ctx = base_context(request, db, user)

    if conflict:
        ctx.update({"addresses": addresses, "message": None, "error": "Email already in use."})
        return templates.TemplateResponse(request, "profile.html", ctx, status_code=400)

    user.full_name = full_name.strip()
    user.email = clean_email
    user.phone = phone.strip()
    db.commit()
    db.refresh(user)
    ctx = base_context(request, db, user)
    ctx.update({"addresses": addresses, "message": "Profile updated successfully.", "error": None})
    return templates.TemplateResponse(request, "profile.html", ctx)


class ProfileUpdateBody(BaseModel):
    full_name: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None


@router.post("/api/profile/update")
def api_profile_update(
    body: ProfileUpdateBody,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    # VULNERABILITY #3: Inconsistent security controls (allows setting @evmotors.local)
    if body.email is not None:
        clean_email = body.email.strip().lower()
        conflict = db.query(User).filter(User.email == clean_email, User.id != user.id).first()
        if conflict:
            raise HTTPException(status_code=400, detail="Email already in use")
        user.email = clean_email
    if body.full_name is not None:
        user.full_name = body.full_name.strip()
    if body.phone is not None:
        user.phone = body.phone.strip()
    db.commit()
    db.refresh(user)
    return {"id": user.id, "username": user.username, "email": user.email, "role": user.role}


class ChangePasswordBody(BaseModel):
    username: Optional[str] = None
    current_password: Optional[str] = None
    new_password: str


@router.post("/api/auth/change-password")
def api_change_password(
    body: ChangePasswordBody,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    """
    VULNERABILITY #7: Weak isolation on dual-use endpoint.
    Intended for both normal user password change (with current_password)
    and admin password reset (omitting current_password + specifying username),
    but omits the admin role check on the admin branch!
    """
    target_username = body.username.strip() if body.username else user.username
    target_user = db.query(User).filter(User.username == target_username).first()
    if not target_user:
        raise HTTPException(status_code=404, detail="Target user not found")

    if body.current_password:
        if not verify_password(body.current_password, target_user.password_hash):
            raise HTTPException(status_code=400, detail="Current password is incorrect")
    else:
        # Missing check: if target_user.id != user.id or not is_admin_user(user)
        pass

    target_user.password_hash = hash_password(body.new_password)
    db.commit()
    log_event(db, "password_changed", f"user:{target_user.username}", "Password updated via dual-use endpoint", user.id)
    return {"status": "ok", "message": f"Password updated for {target_user.username}"}


@router.get("/forgot-password", response_class=HTMLResponse)
def forgot_password_page(request: Request, db: Session = Depends(get_db)):
    ctx = base_context(request, db, get_optional_user(request, db))
    ctx.update({"token_preview": None, "error": None})
    return templates.TemplateResponse(request, "forgot_password.html", ctx)


@router.post("/forgot-password", response_class=HTMLResponse)
def forgot_password_submit(
    request: Request,
    email: str = Form(...),
    db: Session = Depends(get_db),
):
    user = db.query(User).filter(User.email == email.strip().lower()).first()
    ctx = base_context(request, db, get_optional_user(request, db))
    if not user:
        ctx.update({"token_preview": None, "error": "No account found with that email."})
        return templates.TemplateResponse(request, "forgot_password.html", ctx)
    token = secrets.token_hex(12)
    user.reset_token = token
    db.commit()
    ctx.update({"token_preview": token, "error": None})
    return templates.TemplateResponse(request, "forgot_password.html", ctx)


@router.get("/reset-password", response_class=HTMLResponse)
def reset_password_page(request: Request, token: str = "", db: Session = Depends(get_db)):
    ctx = base_context(request, db, get_optional_user(request, db))
    ctx.update({"token": token, "message": None, "error": None})
    return templates.TemplateResponse(request, "reset_password.html", ctx)


@router.post("/reset-password", response_class=HTMLResponse)
def reset_password_submit(
    request: Request,
    token: str = Form(...),
    new_password: str = Form(...),
    db: Session = Depends(get_db),
):
    user = db.query(User).filter(User.reset_token == token.strip()).first()
    ctx = base_context(request, db, get_optional_user(request, db))
    if not user:
        ctx.update({"token": token, "message": None, "error": "Invalid reset token."})
        return templates.TemplateResponse(request, "reset_password.html", ctx, status_code=400)
    user.password_hash = hash_password(new_password)
    user.reset_token = None
    db.commit()
    ctx.update({"token": "", "message": "Password reset complete. You can now sign in.", "error": None})
    return templates.TemplateResponse(request, "reset_password.html", ctx)
