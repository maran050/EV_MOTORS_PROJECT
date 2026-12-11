from pathlib import Path
from typing import List
import uuid
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session, joinedload

from app.auth import get_optional_user, is_admin_user, log_event, require_admin
from app.config import BASE_DIR
from app.models import AuditLog, Category, Order, Product, ProductImage, User
from app.routers.shop import base_context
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
        raise HTTPException(status_code=403, detail="Administrator access required.")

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
    images: List[UploadFile] = File(...),
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    valid_uploads = [img for img in images if img and img.filename and img.filename.strip()]
    if len(valid_uploads) < 3:
        raise HTTPException(
            status_code=400,
            detail=f"At least 3 product images are required (received {len(valid_uploads)}).",
        )

    upload_dir = BASE_DIR / "static" / "uploads" / "products"
    upload_dir.mkdir(parents=True, exist_ok=True)
    saved_urls = []
    for img in valid_uploads:
        orig_name = Path(img.filename).name
        unique_name = f"{uuid.uuid4().hex[:8]}_{orig_name}"
        dest = upload_dir / unique_name
        with open(dest, "wb") as f:
            f.write(img.file.read())
        saved_urls.append(f"/static/uploads/products/{unique_name}")

    slug = name.strip().lower().replace(" ", "-")
    if db.query(Product).filter(Product.slug == slug).first():
        slug = f"{slug}-{db.query(Product).count() + 1}"
    p = Product(
        category_id=category_id,
        name=name.strip(),
        slug=slug,
        brand=brand.strip(),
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
    status: str = Form(...),
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    order = db.query(Order).filter(Order.id == order_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    order.status = status.strip()
    db.commit()
    log_event(db, "admin_update_order", f"order:{order.order_number}", f"Status -> {order.status}", admin.id)
    return RedirectResponse(url="/admin", status_code=303)


@router.get("/api/admin/overview")
def api_admin_overview(db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    return {
        "products_count": db.query(Product).count(),
        "orders_count": db.query(Order).count(),
        "users_count": db.query(User).count(),
        "accessed_by": admin.username,
    }
