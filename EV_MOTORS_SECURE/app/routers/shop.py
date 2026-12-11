from difflib import get_close_matches
from typing import Optional
from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel
from sqlalchemy.orm import Session, joinedload

from app.auth import get_active_session, get_optional_user, is_admin_user, log_event, require_user
from app.cart_utils import get_cart_count
from app.config import BASE_DIR
from app.models import Category, Product, User, Wishlist
from database.db import get_db

router = APIRouter()
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


def base_context(request: Request, db: Session, user: Optional[User]):
    sess = get_active_session(request, db) if user else None
    return {
        "request": request,
        "user": user,
        "is_admin": is_admin_user(user),
        "cart_count": get_cart_count(request, db, user),
        "env_mode": "secure",
        "csrf_token": sess.csrf_token if sess else "",
    }


def filter_products(
    db: Session,
    q: Optional[str] = None,
    category: Optional[str] = None,
    brand: Optional[str] = None,
    min_price: Optional[float] = None,
    max_price: Optional[float] = None,
    min_range: Optional[int] = None,
    min_battery: Optional[float] = None,
    year: Optional[int] = None,
    sort: str = "featured",
):
    query = db.query(Product).options(joinedload(Product.images), joinedload(Product.category))

    if category:
        query = query.join(Category).filter(Category.slug == category)
    if brand:
        query = query.filter(Product.brand.ilike(f"%{brand}%"))
    if min_price is not None:
        query = query.filter(Product.price >= min_price)
    if max_price is not None:
        query = query.filter(Product.price <= max_price)
    if min_range is not None:
        query = query.filter(Product.range_km >= min_range)
    if min_battery is not None:
        query = query.filter(Product.battery_kwh >= min_battery)
    if year is not None:
        query = query.filter(Product.model_year == year)
    if q:
        term = q.strip()[:80]
        query = query.filter(
            (Product.name.ilike(f"%{term}%"))
            | (Product.brand.ilike(f"%{term}%"))
            | (Product.description.ilike(f"%{term}%"))
        )

    if sort == "price_asc":
        query = query.order_by(Product.price.asc())
    elif sort == "price_desc":
        query = query.order_by(Product.price.desc())
    elif sort == "newest":
        query = query.order_by(Product.model_year.desc(), Product.id.desc())
    elif sort == "range_desc":
        query = query.order_by(Product.range_km.desc())
    else:
        query = query.order_by(Product.is_featured.desc(), Product.id.asc())

    results = query.all()

    suggestion = None
    if q and not results:
        all_names = [p.name for p in db.query(Product).all()]
        all_brands = list({p.brand for p in db.query(Product).all()})
        matches = get_close_matches(q.strip(), all_names + all_brands, n=1, cutoff=0.45)
        if matches:
            suggestion = matches[0]

    return results, suggestion


@router.get("/", response_class=HTMLResponse)
def home_page(request: Request, db: Session = Depends(get_db), user: Optional[User] = Depends(get_optional_user)):
    featured = (
        db.query(Product)
        .options(joinedload(Product.images), joinedload(Product.category))
        .filter(Product.is_featured.is_(True))
        .limit(6)
        .all()
    )
    categories = db.query(Category).all()
    ctx = base_context(request, db, user)
    ctx.update({"featured": featured, "categories": categories})
    return templates.TemplateResponse(request, "home.html", ctx)


@router.get("/cars", response_class=HTMLResponse)
def cars_page(
    request: Request,
    q: Optional[str] = None,
    category: Optional[str] = None,
    sort: str = "featured",
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_optional_user),
):
    products, suggestion = filter_products(db, q=q, category=category, sort=sort)
    categories = db.query(Category).all()
    ctx = base_context(request, db, user)
    ctx.update(
        {
            "products": products,
            "categories": categories,
            "q": q or "",
            "selected_category": category or "",
            "sort": sort,
            "suggestion": suggestion,
        }
    )
    return templates.TemplateResponse(request, "cars.html", ctx)


@router.get("/search", response_class=HTMLResponse)
def search_page(
    request: Request,
    q: Optional[str] = None,
    category: Optional[str] = None,
    brand: Optional[str] = None,
    min_price: Optional[str] = None,
    max_price: Optional[str] = None,
    min_range: Optional[str] = None,
    min_battery: Optional[str] = None,
    year: Optional[str] = None,
    sort: str = "featured",
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_optional_user),
):
    def to_float(val):
        try:
            v = float(val) if val not in (None, "") else None
            return v if (v is not None and v >= 0) else None
        except ValueError:
            return None

    def to_int(val):
        try:
            v = int(val) if val not in (None, "") else None
            return v if (v is not None and v >= 0) else None
        except ValueError:
            return None

    products, suggestion = filter_products(
        db,
        q=q,
        category=category or None,
        brand=brand or None,
        min_price=to_float(min_price),
        max_price=to_float(max_price),
        min_range=to_int(min_range),
        min_battery=to_float(min_battery),
        year=to_int(year),
        sort=sort,
    )
    categories = db.query(Category).all()
    ctx = base_context(request, db, user)
    ctx.update(
        {
            "products": products,
            "categories": categories,
            "q": q or "",
            "selected_category": category or "",
            "brand": brand or "",
            "min_price": min_price or "",
            "max_price": max_price or "",
            "min_range": min_range or "",
            "min_battery": min_battery or "",
            "year": year or "",
            "sort": sort,
            "suggestion": suggestion,
        }
    )
    return templates.TemplateResponse(request, "search.html", ctx)


@router.get("/cars/{slug_or_id}", response_class=HTMLResponse)
def car_details_page(
    slug_or_id: str,
    request: Request,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_optional_user),
):
    query = db.query(Product).options(joinedload(Product.images), joinedload(Product.category))
    if slug_or_id.isdigit():
        product = query.filter(Product.id == int(slug_or_id)).first()
    else:
        product = query.filter(Product.slug == slug_or_id).first()

    if not product:
        raise HTTPException(status_code=404, detail="Vehicle not found")

    in_wishlist = False
    if user:
        in_wishlist = (
            db.query(Wishlist)
            .filter(Wishlist.user_id == user.id, Wishlist.product_id == product.id)
            .first()
            is not None
        )

    ctx = base_context(request, db, user)
    ctx.update({"product": product, "in_wishlist": in_wishlist})
    return templates.TemplateResponse(request, "car_details.html", ctx)


@router.get("/compare", response_class=HTMLResponse)
def compare_page(
    request: Request,
    ids: Optional[str] = None,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_optional_user),
):
    all_products = db.query(Product).options(joinedload(Product.images)).all()
    selected_ids = []
    if ids:
        for part in ids.split(","):
            if part.strip().isdigit():
                selected_ids.append(int(part.strip()))
    if not selected_ids:
        selected_ids = [p.id for p in all_products[:3]]

    compared = [p for p in all_products if p.id in selected_ids][:3]
    ctx = base_context(request, db, user)
    ctx.update({"compared": compared, "all_products": all_products, "selected_ids": selected_ids})
    return templates.TemplateResponse(request, "compare.html", ctx)


@router.get("/wishlist", response_class=HTMLResponse)
def wishlist_page(
    request: Request,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_optional_user),
):
    items = []
    if user:
        rows = (
            db.query(Wishlist)
            .options(joinedload(Wishlist.product).joinedload(Product.images))
            .filter(Wishlist.user_id == user.id)
            .all()
        )
        items = [r.product for r in rows if r.product]
    ctx = base_context(request, db, user)
    ctx.update({"items": items})
    return templates.TemplateResponse(request, "wishlist.html", ctx)


class WishlistToggleBody(BaseModel):
    product_id: int


@router.post("/api/wishlist/toggle")
def api_wishlist_toggle(
    body: WishlistToggleBody,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    product = db.query(Product).filter(Product.id == body.product_id).first()
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")

    existing = (
        db.query(Wishlist)
        .filter(Wishlist.user_id == user.id, Wishlist.product_id == body.product_id)
        .first()
    )
    if existing:
        db.delete(existing)
        db.commit()
        return {"in_wishlist": False, "product_id": body.product_id}

    db.add(Wishlist(user_id=user.id, product_id=body.product_id))
    db.commit()
    return {"in_wishlist": True, "product_id": body.product_id}


@router.get("/contact", response_class=HTMLResponse)
def contact_page(request: Request, db: Session = Depends(get_db), user: Optional[User] = Depends(get_optional_user)):
    ctx = base_context(request, db, user)
    ctx.update({"sent": False})
    return templates.TemplateResponse(request, "contact.html", ctx)


@router.post("/contact", response_class=HTMLResponse)
def contact_submit(
    request: Request,
    name: str = Form(...),
    email: str = Form(...),
    subject: str = Form(...),
    message: str = Form(...),
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_optional_user),
):
    log_event(
        db,
        action="contact_inquiry",
        resource="contact_form",
        details=f"From {name[:60]} <{email[:120]}> | {subject[:80]}: {message[:200]}",
        user_id=user.id if user else None,
        ip_address=request.client.host if request.client else "127.0.0.1",
    )
    ctx = base_context(request, db, user)
    ctx.update({"sent": True})
    return templates.TemplateResponse(request, "contact.html", ctx)


@router.get("/about", response_class=HTMLResponse)
def about_page(request: Request, db: Session = Depends(get_db), user: Optional[User] = Depends(get_optional_user)):
    ctx = base_context(request, db, user)
    return templates.TemplateResponse(request, "about.html", ctx)


@router.get("/api/products")
def api_list_products(
    q: Optional[str] = None,
    category: Optional[str] = None,
    sort: str = "featured",
    db: Session = Depends(get_db),
):
    products, suggestion = filter_products(db, q=q, category=category, sort=sort)
    return {
        "count": len(products),
        "suggestion": suggestion,
        "products": [
            {
                "id": p.id,
                "name": p.name,
                "slug": p.slug,
                "brand": p.brand,
                "model_year": p.model_year,
                "price": p.price,
                "range_km": p.range_km,
                "battery_kwh": p.battery_kwh,
                "horsepower": p.horsepower,
                "stock": p.stock,
                "image": p.images[0].image_url if p.images else None,
            }
            for p in products
        ],
    }


@router.get("/api/products/{product_id}")
def api_get_product(product_id: int, db: Session = Depends(get_db)):
    p = (
        db.query(Product)
        .options(joinedload(Product.images), joinedload(Product.category))
        .filter(Product.id == product_id)
        .first()
    )
    if not p:
        raise HTTPException(status_code=404, detail="Product not found")
    return {
        "id": p.id,
        "name": p.name,
        "slug": p.slug,
        "brand": p.brand,
        "category": p.category.name if p.category else None,
        "model_year": p.model_year,
        "price": p.price,
        "range_km": p.range_km,
        "battery_kwh": p.battery_kwh,
        "charging_time": p.charging_time,
        "horsepower": p.horsepower,
        "top_speed_kmh": p.top_speed_kmh,
        "seats": p.seats,
        "charging_system": p.charging_system,
        "stock": p.stock,
        "description": p.description,
        "images": [img.image_url for img in p.images],
    }
