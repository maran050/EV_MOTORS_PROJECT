import secrets
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, joinedload

from app.auth import get_active_session, get_optional_user, log_event, require_user
from app.cart_utils import get_or_create_cart
from app.config import BASE_DIR, MAX_CART_QTY_PER_ITEM
from app.models import Address, Cart, CartItem, Order, OrderItem, Payment, Product, User
from app.pricing import COUPONS, calculate_cart_totals
from app.routers.shop import base_context
from app.security import verify_csrf_token
from database.db import get_db

router = APIRouter()
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


def _load_cart(db: Session, cart_id: int) -> Cart:
    return (
        db.query(Cart)
        .options(joinedload(Cart.items).joinedload(CartItem.product).joinedload(Product.images))
        .filter(Cart.id == cart_id)
        .first()
    )


def _check_csrf_if_authenticated(request: Request, db: Session, user: Optional[User]) -> None:
    if user:
        sess = get_active_session(request, db)
        if not sess:
            raise HTTPException(status_code=401, detail="Invalid session")
        verify_csrf_token(request, sess.csrf_token)


@router.get("/cart", response_class=HTMLResponse)
def cart_page(
    request: Request,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_optional_user),
):
    cart = get_or_create_cart(request, db, user)
    cart = _load_cart(db, cart.id)
    totals = calculate_cart_totals(cart, user=user)
    ctx = base_context(request, db, user)
    ctx.update({"cart": cart, "totals": totals})
    return templates.TemplateResponse(request, "cart.html", ctx)


class AddToCartBody(BaseModel):
    product_id: int = Field(..., gt=0)
    # SECURE FIX #2 & #5: Strict positive bounds reject negative and overflow quantities
    quantity: int = Field(default=1, ge=1, le=MAX_CART_QTY_PER_ITEM)
    # Optional field accepted for schema parity but strictly ignored (Fix #1)
    unit_price: Optional[float] = None


@router.post("/api/cart/add")
def api_cart_add(
    body: AddToCartBody,
    request: Request,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_optional_user),
):
    _check_csrf_if_authenticated(request, db, user)

    product = db.query(Product).filter(Product.id == body.product_id).first()
    if not product:
        raise HTTPException(status_code=404, detail="Vehicle not found")

    cart = get_or_create_cart(request, db, user)
    existing = (
        db.query(CartItem)
        .filter(CartItem.cart_id == cart.id, CartItem.product_id == product.id)
        .first()
    )
    new_qty = (existing.quantity if existing else 0) + body.quantity
    if new_qty > product.stock:
        raise HTTPException(status_code=400, detail="Requested quantity exceeds available stock")
    if new_qty > MAX_CART_QTY_PER_ITEM:
        raise HTTPException(status_code=400, detail=f"Maximum {MAX_CART_QTY_PER_ITEM} units per item")

    # SECURE FIX #1: Client unit_price is completely ignored; custom_unit_price stays None
    if existing:
        existing.quantity = new_qty
        existing.custom_unit_price = None
    else:
        db.add(
            CartItem(
                cart_id=cart.id,
                product_id=product.id,
                quantity=body.quantity,
                custom_unit_price=None,
            )
        )
    db.commit()
    cart = _load_cart(db, cart.id)
    totals = calculate_cart_totals(cart, user=user)
    return {
        "status": "ok",
        "cart_count": sum(i.quantity for i in cart.items),
        "subtotal": totals["subtotal"],
        "total_amount": totals["total_amount"],
    }


class UpdateCartBody(BaseModel):
    product_id: int = Field(..., gt=0)
    # SECURE FIX #2 & #5: ge=0 rejects negative quantities; le=20 blocks overflow
    quantity: int = Field(..., ge=0, le=MAX_CART_QTY_PER_ITEM)


@router.post("/api/cart/update")
def api_cart_update(
    body: UpdateCartBody,
    request: Request,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_optional_user),
):
    _check_csrf_if_authenticated(request, db, user)

    cart = get_or_create_cart(request, db, user)
    item = (
        db.query(CartItem)
        .filter(CartItem.cart_id == cart.id, CartItem.product_id == body.product_id)
        .first()
    )
    if not item:
        raise HTTPException(status_code=404, detail="Item not in cart")

    product = db.query(Product).filter(Product.id == body.product_id).first()
    if body.quantity == 0:
        db.delete(item)
    else:
        if body.quantity > product.stock:
            raise HTTPException(status_code=400, detail="Quantity exceeds stock")
        item.quantity = body.quantity
    db.commit()

    cart = _load_cart(db, cart.id)
    totals = calculate_cart_totals(cart, user=user)
    return {"status": "ok", "subtotal": totals["subtotal"], "total_amount": totals["total_amount"]}


class RemoveCartBody(BaseModel):
    product_id: int = Field(..., gt=0)


@router.post("/api/cart/remove")
def api_cart_remove(
    body: RemoveCartBody,
    request: Request,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_optional_user),
):
    _check_csrf_if_authenticated(request, db, user)
    cart = get_or_create_cart(request, db, user)
    item = (
        db.query(CartItem)
        .filter(CartItem.cart_id == cart.id, CartItem.product_id == body.product_id)
        .first()
    )
    if item:
        db.delete(item)
        db.commit()
    return {"status": "ok"}


class CouponBody(BaseModel):
    code: str = Field(..., min_length=2, max_length=32)


@router.post("/api/cart/apply-coupon")
def api_apply_coupon(
    body: CouponBody,
    request: Request,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_optional_user),
):
    _check_csrf_if_authenticated(request, db, user)
    code = body.code.strip().upper()
    if code not in COUPONS:
        raise HTTPException(status_code=400, detail="Invalid coupon code")

    cart = get_or_create_cart(request, db, user)
    cart = _load_cart(db, cart.id)
    if not cart.items:
        raise HTTPException(status_code=400, detail="Cart is empty")

    # SECURE FIX #4: Allow at most one active coupon per cart (no alternating stacking)
    if cart.last_coupon_code is not None:
        raise HTTPException(
            status_code=400,
            detail=f"Coupon {cart.last_coupon_code} is already active. Only one coupon per order is allowed.",
        )

    cart.last_coupon_code = code
    db.commit()

    new_totals = calculate_cart_totals(cart, user=user)
    return {
        "status": "ok",
        "code": code,
        "discount_amount": new_totals["discount_amount"],
        "total_amount": new_totals["total_amount"],
    }


@router.get("/checkout", response_class=HTMLResponse)
def checkout_page(
    request: Request,
    order_id: Optional[int] = None,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_optional_user),
):
    if not user:
        return RedirectResponse(url="/login", status_code=303)

    cart = _load_cart(db, get_or_create_cart(request, db, user).id)
    totals = calculate_cart_totals(cart, user=user)
    addresses = db.query(Address).filter(Address.user_id == user.id).all()
    active_order = None
    if order_id:
        active_order = db.query(Order).filter(Order.id == order_id, Order.user_id == user.id).first()

    ctx = base_context(request, db, user)
    ctx.update(
        {
            "cart": cart,
            "totals": totals,
            "addresses": addresses,
            "active_order": active_order,
        }
    )
    return templates.TemplateResponse(request, "checkout.html", ctx)


class ShippingBody(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=120)
    street: str = Field(..., min_length=3, max_length=200)
    city: str = Field(..., min_length=2, max_length=80)
    country: str = Field(..., min_length=2, max_length=80)
    postal_code: str = Field(..., min_length=2, max_length=30)
    phone: str = Field(..., min_length=5, max_length=40)
    # Accepted for API parity but completely ignored (Fix #1)
    shipping_fee: Optional[float] = None


@router.post("/api/checkout/shipping")
def api_checkout_shipping(
    body: ShippingBody,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    _check_csrf_if_authenticated(request, db, user)

    cart = _load_cart(db, get_or_create_cart(request, db, user).id)
    if not cart.items:
        raise HTTPException(status_code=400, detail="Your cart is empty")

    # Verify every cart item has valid positive quantity & sufficient stock
    for ci in cart.items:
        if ci.quantity <= 0 or ci.quantity > ci.product.stock:
            raise HTTPException(status_code=400, detail=f"Invalid stock/quantity for {ci.product.name}")

    # SECURE FIX #1: Ignores body.shipping_fee; calculates authoritative prices server-side
    totals = calculate_cart_totals(cart, user=user)
    if totals["total_amount"] <= 0:
        raise HTTPException(status_code=400, detail="Order total must be positive")

    addr = Address(
        user_id=user.id,
        label="Delivery",
        full_name=body.full_name.strip(),
        street=body.street.strip(),
        city=body.city.strip(),
        country=body.country.strip(),
        postal_code=body.postal_code.strip(),
        phone=body.phone.strip(),
    )
    db.add(addr)
    db.flush()

    order = Order(
        order_number=f"EVM-{secrets.token_hex(3).upper()}",
        user_id=user.id,
        address_id=addr.id,
        subtotal=totals["subtotal"],
        shipping_fee=totals["shipping_fee"],
        tax_amount=totals["tax_amount"],
        discount_amount=totals["discount_amount"],
        total_amount=totals["total_amount"],
        status="pending_payment",
    )
    db.add(order)
    db.flush()

    for row in totals["items"]:
        ci = row["item"]
        db.add(
            OrderItem(
                order_id=order.id,
                product_id=ci.product_id,
                product_name=ci.product.name,
                unit_price=row["unit_price"],
                quantity=ci.quantity,
                line_total=row["line_total"],
            )
        )

    db.commit()
    db.refresh(order)
    return {
        "status": "pending_payment",
        "order_id": order.id,
        "order_number": order.order_number,
        "total_amount": order.total_amount,
    }


class PaymentBody(BaseModel):
    order_id: int = Field(..., gt=0)
    method: str = Field(default="mock_card", pattern="^(mock_card|mock_wire)$")
    card_last4: str = Field(default="4242", min_length=4, max_length=4)


@router.post("/api/checkout/payment")
def api_checkout_payment(
    body: PaymentBody,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    _check_csrf_if_authenticated(request, db, user)

    order = db.query(Order).filter(Order.id == body.order_id, Order.user_id == user.id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    if order.status != "pending_payment":
        raise HTTPException(status_code=400, detail=f"Order cannot be paid in state '{order.status}'")

    txn_ref = f"MOCK-{secrets.token_hex(4).upper()}"
    db.add(
        Payment(
            order_id=order.id,
            user_id=user.id,
            method=body.method,
            amount=order.total_amount,
            status="paid",
            transaction_ref=txn_ref,
        )
    )
    order.status = "paid"
    db.commit()
    return {"status": "paid", "order_id": order.id, "transaction_ref": txn_ref}


class ConfirmBody(BaseModel):
    order_id: int = Field(..., gt=0)


@router.post("/api/checkout/confirm")
def api_checkout_confirm(
    body: ConfirmBody,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(require_user),
):
    _check_csrf_if_authenticated(request, db, user)

    order = (
        db.query(Order)
        .options(joinedload(Order.items), joinedload(Order.payments))
        .filter(Order.id == body.order_id, Order.user_id == user.id)
        .first()
    )
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    # SECURE FIX #8: Enforce state machine — order MUST be paid before confirmation!
    if order.status != "paid":
        log_event(
            db,
            action="workflow_bypass_blocked",
            resource=f"order:{order.order_number}",
            details=f"Attempted confirmation in state {order.status}",
            user_id=user.id,
            severity="warning",
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Payment verification required before confirming order.",
        )

    paid_record = next(
        (p for p in order.payments if p.status == "paid" and abs(p.amount - order.total_amount) < 0.01),
        None,
    )
    if not paid_record:
        raise HTTPException(status_code=400, detail="Matching paid transaction not found.")

    # Atomic stock decrement check
    for item in order.items:
        product = db.query(Product).filter(Product.id == item.product_id).first()
        if not product or product.stock < item.quantity:
            raise HTTPException(status_code=400, detail=f"Insufficient stock for {item.product_name}")
        product.stock -= item.quantity

    order.status = "confirmed"

    cart = db.query(Cart).filter(Cart.user_id == user.id).first()
    if cart:
        for ci in list(cart.items):
            db.delete(ci)
        cart.last_coupon_code = None
        cart.applied_discount_amount = 0.0

    db.commit()
    log_event(db, "order_confirmed", f"order:{order.order_number}", f"Total ${order.total_amount}", user.id)
    return {"status": "confirmed", "order_id": order.id, "order_number": order.order_number}


@router.get("/orders", response_class=HTMLResponse)
def my_orders_page(
    request: Request,
    db: Session = Depends(get_db),
    user: Optional[User] = Depends(get_optional_user),
):
    if not user:
        return RedirectResponse(url="/login", status_code=303)
    orders = (
        db.query(Order)
        .options(joinedload(Order.items), joinedload(Order.payments))
        .filter(Order.user_id == user.id)
        .order_by(Order.id.desc())
        .all()
    )
    ctx = base_context(request, db, user)
    ctx.update({"orders": orders})
    return templates.TemplateResponse(request, "orders.html", ctx)


@router.get("/api/orders")
def api_my_orders(db: Session = Depends(get_db), user: User = Depends(require_user)):
    orders = db.query(Order).filter(Order.user_id == user.id).order_by(Order.id.desc()).all()
    return [
        {
            "id": o.id,
            "order_number": o.order_number,
            "total_amount": o.total_amount,
            "status": o.status,
            "created_at": o.created_at.isoformat(),
        }
        for o in orders
    ]
