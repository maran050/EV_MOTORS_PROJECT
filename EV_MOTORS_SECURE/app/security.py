import io
import re
import secrets
import uuid
from pathlib import Path
from fastapi import HTTPException, Request, UploadFile, status
from PIL import Image

from app.config import RESTRICTED_EMAIL_DOMAINS

ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
MAX_IMAGE_BYTES = 5 * 1024 * 1024  # 5 MB per image


def validate_and_save_product_image(upload: UploadFile, upload_dir: Path) -> str:
    """Validates image extension, size, and binary integrity before saving safely with a UUID name."""
    filename = (upload.filename or "").strip()
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_IMAGE_EXTENSIONS:
        raise ValueError(f"Unsupported image extension '{ext}'. Allowed: JPG, JPEG, PNG, WEBP.")

    data = upload.file.read(MAX_IMAGE_BYTES + 1)
    if not data:
        raise ValueError("Uploaded image file is empty.")
    if len(data) > MAX_IMAGE_BYTES:
        raise ValueError("Image exceeds maximum allowed size of 5 MB.")

    try:
        with Image.open(io.BytesIO(data)) as im:
            im.verify()
    except Exception:
        raise ValueError("Uploaded file is not a valid image.")

    upload_dir.mkdir(parents=True, exist_ok=True)
    safe_name = f"{uuid.uuid4().hex}{ext}"
    dest = (upload_dir / safe_name).resolve()
    if dest.parent != upload_dir.resolve():
        raise ValueError("Invalid target path.")

    with open(dest, "wb") as f:
        f.write(data)
    return f"/static/uploads/products/{safe_name}"

EMAIL_REGEX = re.compile(r"^[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}$")
USERNAME_REGEX = re.compile(r"^[a-zA-Z0-9_]{3,32}$")


def normalize_and_validate_email(raw_email: str) -> str:
    if not isinstance(raw_email, str):
        raise ValueError("Email must be a valid string.")
    clean = raw_email.strip().lower()
    if len(clean) == 0 or len(clean) > 120:
        raise ValueError("Email length must be between 1 and 120 characters.")
    if not EMAIL_REGEX.fullmatch(clean):
        raise ValueError("Invalid email format.")
    for domain in RESTRICTED_EMAIL_DOMAINS:
        if clean.endswith(domain):
            raise ValueError(f"Email domain {domain} is restricted to internal provisioning.")
    return clean


def validate_username(raw_username: str) -> str:
    if not isinstance(raw_username, str):
        raise ValueError("Username must be a valid string.")
    clean = raw_username.strip()
    if not USERNAME_REGEX.fullmatch(clean):
        raise ValueError("Username must be 3-32 alphanumeric or underscore characters.")
    return clean


def validate_password_strength(password: str) -> str:
    if not isinstance(password, str) or len(password) < 8 or len(password) > 128:
        raise ValueError("Password must be between 8 and 128 characters.")
    return password


def verify_csrf_token(request: Request, session_csrf_token: str, form_token: str = "") -> None:
    candidate = request.headers.get("X-CSRF-Token") or form_token
    if not candidate or not secrets.compare_digest(candidate, session_csrf_token):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid or missing CSRF token.",
        )
