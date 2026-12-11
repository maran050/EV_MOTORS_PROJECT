from typing import List
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, joinedload

from app.auth import get_active_session, get_optional_user, hash_password, is_admin_user, log_event, require_admin
from app.config import BASE_DIR
from app.models import AuditLog, Category, Order, Product, ProductImage, User
from app.routers.shop import base_context
from app.security import validate_and_save_product_image, verify_csrf_token
from database.db import get_db

router = APIRouter()
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


@router.get("/admin", response_class=HTMLResponse)
def admin_dashboard(
    request: Request,
    db: Session = Depends(get_db),
    user=Depends(get_optional_user),
):
    if not user:
        return RedirectResponse(url="/login", status_code=303)
    if not is_admin_user(user):
        log_event(
            db,
            action="unauthorized_admin_attempt",
            resource="/admin",
            details=f"Blocked user {user.username}",
            user_id=user.id,
            severity="warning",
        )
        raise HTTPException(status_code=403, detail="Administrator role required.")

    products = (
        db.query(Product)
        .options(joinedload(Product.category), joinedload(Product.images))
        .order_by(Product.id.desc())
        .all()
    )
    orders = db.query(Order).options(joinedload(Order.user)).order_by(Order.id.desc()).all()
    users = db.query(User).order_by(User.id.asc()).all()
    categories = db.query(Category).all()
    logs = db.query(AuditLog).order_by(AuditLog.id.desc()).limit(25).all()

    ctx = base_context(request, db, user)
    ctx.update(
        {
            "products": products,
            "orders": orders,
            "users": users,
            "categories": categories,
            "logs": logs,
        }
    )
    return templates.TemplateResponse(request, "admin.html", ctx)


@router.post("/admin/products/create")
def admin_create_product(
    request: Request,
    name: str = Form(...),
    brand: str = Form(...),
    category_id: int = Form(...),
    model_year: int = Form(2026),
    price: float = Form(...),
    range_km: int = Form(500),
    battery_kwh: float = Form(95.0),
    charging_time: str = Form("20 min"),
    horsepower: int = Form(500),
    top_speed_kmh: int = Form(230),
    seats: int = Form(5),
    charging_system: str = Form("800V NACS"),
    stock: int = Form(10),
    description: str = Form(""),
    csrf_token: str = Form(""),
    images: List[UploadFile] = File(...),
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    sess = get_active_session(request, db)
    verify_csrf_token(request, sess.csrf_token, csrf_token)

    if price <= 0 or stock < 0:
        raise HTTPException(status_code=400, detail="Price must be positive and stock non-negative.")

    valid_uploads = [img for img in images if img and img.filename and img.filename.strip()]
    if len(valid_uploads) < 3:
        raise HTTPException(
            status_code=400,
            detail=f"At least 3 product images are required (received {len(valid_uploads)}).",
        )
    if len(valid_uploads) > 10:
        raise HTTPException(status_code=400, detail="Maximum 10 images allowed per vehicle.")

    upload_dir = BASE_DIR / "static" / "uploads" / "products"
    saved_urls = []
    try:
        for img in valid_uploads:
            saved_urls.append(validate_and_save_product_image(img, upload_dir))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    slug = name.strip().lower().replace(" ", "-")
    if db.query(Product).filter(Product.slug == slug).first():
        slug = f"{slug}-{db.query(Product).count() + 1}"
    p = Product(
        category_id=category_id,
        name=name.strip()[:140],
        slug=slug[:140],
        brand=brand.strip()[:80],
        model_year=model_year,
        price=price,
        range_km=range_km,
        battery_kwh=battery_kwh,
        charging_time=charging_time,
        horsepower=horsepower,
        top_speed_kmh=top_speed_kmh,
        seats=seats,
        charging_system=charging_system,
        stock=stock,
        is_featured=False,
        description=description.strip(),
    )
    db.add(p)
    db.flush()
    for idx, img_url in enumerate(saved_urls):
        db.add(
            ProductImage(
                product_id=p.id,
                image_url=img_url,
                alt_text=f"{p.name} image {idx + 1}",
                is_primary=(idx == 0),
            )
        )
    db.commit()
    log_event(db, "admin_create_product", f"product:{p.id}", f"Created {p.name} with {len(saved_urls)} images", admin.id)
    return RedirectResponse(url="/admin", status_code=303)


@router.post("/admin/orders/{order_id}/status")
def admin_update_order_status(
    order_id: int,
    request: Request,
    status: str = Form(...),
    csrf_token: str = Form(""),
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    sess = get_active_session(request, db)
    verify_csrf_token(request, sess.csrf_token, csrf_token)

    allowed = {"pending_payment", "paid", "confirmed", "delivered", "cancelled"}
    clean_status = status.strip()
    if clean_status not in allowed:
        raise HTTPException(status_code=400, detail="Invalid order status")

    order = db.query(Order).filter(Order.id == order_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    order.status = clean_status
    db.commit()
    log_event(db, "admin_update_order", f"order:{order.order_number}", f"Status -> {order.status}", admin.id)
    return RedirectResponse(url="/admin", status_code=303)


class AdminResetPasswordBody(BaseModel):
    new_password: str = Field(..., min_length=8, max_length=128)


@router.post("/api/admin/users/{user_id}/reset-password")
def admin_reset_user_password(
    user_id: int,
    body: AdminResetPasswordBody,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """SECURE FIX #7: Dedicated admin-only password reset endpoint."""
    sess = get_active_session(request, db)
    verify_csrf_token(request, sess.csrf_token)

    target = db.query(User).filter(User.id == user_id).first()
    if not target:
        raise HTTPException(status_code=404, detail="User not found")
    target.password_hash = hash_password(body.new_password)
    db.commit()
    log_event(db, "admin_password_reset", f"user:{target.username}", f"Reset by {admin.username}", admin.id, severity="info")
    return {"status": "ok", "message": f"Admin reset password for {target.username}"}


@router.get("/api/admin/overview")
def api_admin_overview(db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    return {
        "products_count": db.query(Product).count(),
        "orders_count": db.query(Order).count(),
        "users_count": db.query(User).count(),
        "accessed_by": admin.username,
    }
