import secrets
from typing import Optional
from fastapi import APIRouter, Depends, Form, HTTPException, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth import (
    create_server_session,
    get_active_session,
    get_optional_user,
    get_preauth_session,
    hash_password,
    log_event,
    require_user,
    revoke_session_by_token,
    verify_password,
)
from app.cart_utils import get_or_create_cart
from app.config import BASE_DIR, PREAUTH_COOKIE_NAME, SESSION_COOKIE_NAME
from app.models import Address, User
from app.routers.shop import base_context
from app.security import (
    normalize_and_validate_email,
    validate_password_strength,
    validate_username,
    verify_csrf_token,
)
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
        log_event(
            db,
            "login_failed",
            "auth",
            f"Failed login for {username[:40]}",
            severity="warning",
            ip_address=request.client.host if request.client else "127.0.0.1",
        )
        ctx = base_context(request, db, None)
        ctx.update({"error": "Invalid username or password."})
        return templates.TemplateResponse(request, "login.html", ctx, status_code=401)

    if user.mfa_enabled:
        # SECURE FIX #9: Issue ONLY a pre-auth cookie tied to state="mfa_pending".
        # Never issue an authenticated session cookie before 2FA succeeds!
        preauth_token, _ = create_server_session(db, user, state="mfa_pending")
        resp = RedirectResponse(url="/login/verify-2fa", status_code=303)
        resp.delete_cookie(SESSION_COOKIE_NAME)
        resp.set_cookie(PREAUTH_COOKIE_NAME, preauth_token, httponly=True, samesite="lax")
        return resp

    raw_token, _ = create_server_session(db, user, state="authenticated")
    resp = RedirectResponse(url="/profile", status_code=303)
    resp.set_cookie(SESSION_COOKIE_NAME, raw_token, httponly=True, samesite="lax")
    get_or_create_cart(request, db, user, resp)
    log_event(db, "login_success", "auth", f"User {user.username} logged in", user.id)
    return resp


@router.get("/login/verify-2fa", response_class=HTMLResponse)
def verify_2fa_page(request: Request, db: Session = Depends(get_db)):
    preauth = get_preauth_session(request, db)
    if not preauth:
        return RedirectResponse(url="/login", status_code=303)
    ctx = base_context(request, db, None)
    ctx.update({"error": None})
    return templates.TemplateResponse(request, "verify_2fa.html", ctx)


@router.post("/login/verify-2fa")
def verify_2fa_submit(
    request: Request,
    code: str = Form(...),
    db: Session = Depends(get_db),
):
    preauth = get_preauth_session(request, db)
    if not preauth:
        return RedirectResponse(url="/login", status_code=303)

    user = db.query(User).filter(User.id == preauth.user_id).first()
    if not user or not user.mfa_code or not secrets.compare_digest(code.strip(), user.mfa_code):
        log_event(db, "mfa_failed", "auth", f"Failed 2FA for user {preauth.user_id}", preauth.user_id, severity="warning")
        ctx = base_context(request, db, None)
        ctx.update({"error": "Invalid 2FA verification code."})
        return templates.TemplateResponse(request, "verify_2fa.html", ctx, status_code=401)

    # Rotate pre-auth token to a fresh authenticated session token
    db.delete(preauth)
    db.commit()
    raw_token, _ = create_server_session(db, user, state="authenticated")
    resp = RedirectResponse(url="/profile", status_code=303)
    resp.delete_cookie(PREAUTH_COOKIE_NAME)
    resp.set_cookie(SESSION_COOKIE_NAME, raw_token, httponly=True, samesite="lax")
    get_or_create_cart(request, db, user, resp)
    log_event(db, "mfa_verified", "auth", f"User {user.username} completed 2FA", user.id)
    return resp


@router.get("/logout")
def logout(request: Request, db: Session = Depends(get_db)):
    revoke_session_by_token(db, request.cookies.get(SESSION_COOKIE_NAME))
    revoke_session_by_token(db, request.cookies.get(PREAUTH_COOKIE_NAME))
    resp = RedirectResponse(url="/", status_code=303)
    resp.delete_cookie(SESSION_COOKIE_NAME)
    resp.delete_cookie(PREAUTH_COOKIE_NAME)
    return resp


@router.get("/register", response_class=HTMLResponse)
def register_page(request: Request, db: Session = Depends(get_db), user: Optional[User] = Depends(get_optional_user)):
    ctx = base_context(request, db, user)
    ctx.update({"error": None})
    return templates.TemplateResponse(request, "register.html", ctx)


def _register_user_secure(
    db: Session,
    username: str,
    email: str,
    password: str,
    full_name: str,
    phone: str = "",
) -> User:
    # SECURE FIX #3 & #6: Never truncate emails; validate length, syntax, and restricted domains uniformly.
    clean_username = validate_username(username)
    clean_email = normalize_and_validate_email(email)
    validate_password_strength(password)

    if db.query(User).filter((User.username == clean_username) | (User.email == clean_email)).first():
        raise ValueError("Username or email already registered.")

    new_user = User(
        username=clean_username,
        email=clean_email,
        password_hash=hash_password(password),
        full_name=full_name.strip()[:120],
        phone=phone.strip()[:40],
        role="customer",  # Always hardcoded on self-registration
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
        user = _register_user_secure(db, username, email, password, full_name, phone)
    except ValueError as exc:
        ctx = base_context(request, db, None)
        ctx.update({"error": str(exc)})
        return templates.TemplateResponse(request, "register.html", ctx, status_code=400)

    raw_token, _ = create_server_session(db, user, state="authenticated")
    resp = RedirectResponse(url="/profile", status_code=303)
    resp.set_cookie(SESSION_COOKIE_NAME, raw_token, httponly=True, samesite="lax")
    get_or_create_cart(request, db, user, resp)
    log_event(db, "user_registered", "auth", f"Registered {user.username}", user.id)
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
        user = _register_user_secure(db, body.username, body.email, body.password, body.full_name, body.phone)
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
    csrf_token: str = Form(""),
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    sess = get_active_session(request, db)
    verify_csrf_token(request, sess.csrf_token, csrf_token)

    addresses = db.query(Address).filter(Address.user_id == user.id).all()
    ctx = base_context(request, db, user)
    try:
        # SECURE FIX #3 & #6: Apply the exact same email domain & format rules as registration
        clean_email = normalize_and_validate_email(email)
    except ValueError as exc:
        ctx.update({"addresses": addresses, "message": None, "error": str(exc)})
        return templates.TemplateResponse(request, "profile.html", ctx, status_code=400)

    conflict = db.query(User).filter(User.email == clean_email, User.id != user.id).first()
    if conflict:
        ctx.update({"addresses": addresses, "message": None, "error": "Email already in use."})
        return templates.TemplateResponse(request, "profile.html", ctx, status_code=400)

    user.full_name = full_name.strip()[:120]
    user.email = clean_email
    user.phone = phone.strip()[:40]
    db.commit()
    db.refresh(user)
    ctx = base_context(request, db, user)
    ctx.update({"addresses": addresses, "message": "Profile updated securely.", "error": None})
    return templates.TemplateResponse(request, "profile.html", ctx)


class ProfileUpdateBody(BaseModel):
    full_name: Optional[str] = Field(default=None, max_length=120)
    email: Optional[str] = Field(default=None, max_length=120)
    phone: Optional[str] = Field(default=None, max_length=40)


@router.post("/api/profile/update")
def api_profile_update(
    body: ProfileUpdateBody,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    sess = get_active_session(request, db)
    verify_csrf_token(request, sess.csrf_token)

    if body.email is not None:
        try:
            clean_email = normalize_and_validate_email(body.email)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        conflict = db.query(User).filter(User.email == clean_email, User.id != user.id).first()
        if conflict:
            raise HTTPException(status_code=400, detail="Email already in use")
        user.email = clean_email
    if body.full_name is not None:
        user.full_name = body.full_name.strip()[:120]
    if body.phone is not None:
        user.phone = body.phone.strip()[:40]
    db.commit()
    db.refresh(user)
    return {"id": user.id, "username": user.username, "email": user.email, "role": user.role}


class ChangePasswordBody(BaseModel):
    current_password: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=8, max_length=128)


@router.post("/api/auth/change-password")
def api_change_password(
    body: ChangePasswordBody,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    """
    SECURE FIX #7: Isolated self-service password change endpoint.
    Strictly requires current_password and operates ONLY on the authenticated caller.
    """
    sess = get_active_session(request, db)
    verify_csrf_token(request, sess.csrf_token)

    if not verify_password(body.current_password, user.password_hash):
        log_event(db, "password_change_failed", f"user:{user.username}", "Invalid current password", user.id, severity="warning")
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Current password is incorrect")

    user.password_hash = hash_password(body.new_password)
    db.commit()
    log_event(db, "password_changed", f"user:{user.username}", "Self-service password updated", user.id)
    return {"status": "ok", "message": f"Password updated for {user.username}"}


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
        ctx.update({"token_preview": None, "error": "If the email exists, a reset token has been generated."})
        return templates.TemplateResponse(request, "forgot_password.html", ctx)
    token = secrets.token_urlsafe(24)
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
    ctx = base_context(request, db, get_optional_user(request, db))
    try:
        validate_password_strength(new_password)
    except ValueError as exc:
        ctx.update({"token": token, "message": None, "error": str(exc)})
        return templates.TemplateResponse(request, "reset_password.html", ctx, status_code=400)

    user = db.query(User).filter(User.reset_token == token.strip()).first()
    if not user:
        ctx.update({"token": token, "message": None, "error": "Invalid reset token."})
        return templates.TemplateResponse(request, "reset_password.html", ctx, status_code=400)
    user.password_hash = hash_password(new_password)
    user.reset_token = None
    db.commit()
    ctx.update({"token": "", "message": "Password reset complete. You can now sign in.", "error": None})
    return templates.TemplateResponse(request, "reset_password.html", ctx)
