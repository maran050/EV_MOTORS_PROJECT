import secrets
from typing import Optional
from fastapi import Request, Response
from sqlalchemy.orm import Session

from app.models import Cart, CartItem, User

GUEST_COOKIE = "ev_sec_guest_cart"


def get_or_create_cart(
    request: Request,
    db: Session,
    user: Optional[User],
    response: Optional[Response] = None,
) -> Cart:
    guest_token = request.cookies.get(GUEST_COOKIE)

    if user:
        user_cart = db.query(Cart).filter(Cart.user_id == user.id).first()
        if guest_token:
            guest_cart = db.query(Cart).filter(Cart.guest_token == guest_token, Cart.user_id.is_(None)).first()
            if guest_cart:
                if not user_cart:
                    guest_cart.user_id = user.id
                    guest_cart.guest_token = None
                    db.commit()
                    db.refresh(guest_cart)
                    return guest_cart
                else:
                    for g_item in list(guest_cart.items):
                        if g_item.quantity <= 0:
                            continue
                        existing = (
                            db.query(CartItem)
                            .filter(CartItem.cart_id == user_cart.id, CartItem.product_id == g_item.product_id)
                            .first()
                        )
                        if existing:
                            existing.quantity = min(existing.quantity + g_item.quantity, 20)
                        else:
                            db.add(
                                CartItem(
                                    cart_id=user_cart.id,
                                    product_id=g_item.product_id,
                                    quantity=min(g_item.quantity, 20),
                                )
                            )
                    db.delete(guest_cart)
                    db.commit()
                    db.refresh(user_cart)
                    return user_cart
        if not user_cart:
            user_cart = Cart(user_id=user.id)
            db.add(user_cart)
            db.commit()
            db.refresh(user_cart)
        return user_cart

    if guest_token:
        guest_cart = db.query(Cart).filter(Cart.guest_token == guest_token, Cart.user_id.is_(None)).first()
        if guest_cart:
            return guest_cart

    new_token = secrets.token_hex(16)
    cart = Cart(guest_token=new_token)
    db.add(cart)
    db.commit()
    db.refresh(cart)
    if response is not None:
        response.set_cookie(GUEST_COOKIE, new_token, httponly=True, samesite="lax")
    return cart


def get_cart_count(request: Request, db: Session, user: Optional[User]) -> int:
    if user:
        cart = db.query(Cart).filter(Cart.user_id == user.id).first()
    else:
        guest_token = request.cookies.get(GUEST_COOKIE)
        cart = (
            db.query(Cart).filter(Cart.guest_token == guest_token, Cart.user_id.is_(None)).first()
            if guest_token
            else None
        )
    if not cart:
        return 0
    return sum(max(item.quantity, 0) for item in cart.items)
