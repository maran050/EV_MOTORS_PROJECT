from app.config import SHIPPING_FLAT_FEE, TAX_RATE, VIP_DISCOUNT_RATE

COUPONS = {
    "EVWELCOME10": 0.10,
    "CLEAN20": 0.20,
}


def to_int32(value: int) -> int:
    """Simulates legacy 32-bit signed integer ERP pricing arithmetic."""
    wrapped = (value + 2**31) % 2**32 - 2**31
    return wrapped


def calculate_cart_totals(cart, user=None, shipping_override=None):
    """
    Calculates cart subtotal, discounts, tax, shipping, and total.
    Contains intentional business logic flaws for training:
    - VULNERABILITY #1: Trusts CartItem.custom_unit_price when provided.
    - VULNERABILITY #5: Uses 32-bit signed integer cents arithmetic (integer overflow wrap).
    """
    subtotal_cents = 0
    item_rows = []

    for item in cart.items:
        # VULNERABILITY #1: Excessive trust in client-side controls
        unit_price = (
            float(item.custom_unit_price)
            if item.custom_unit_price is not None
            else float(item.product.price)
        )
        # VULNERABILITY #5: Low-level logic flaw (32-bit signed integer wrap in cents)
        line_cents = to_int32(int(round(unit_price * 100)) * int(item.quantity))
        subtotal_cents = to_int32(subtotal_cents + line_cents)

        item_rows.append(
            {
                "item": item,
                "unit_price": unit_price,
                "line_total": round(line_cents / 100.0, 2),
            }
        )

    subtotal = round(subtotal_cents / 100.0, 2)

    discount_amount = float(cart.applied_discount_amount or 0.0)
    # VULNERABILITY #6 target reward: accounts ending with @evmotors-vip.com receive 35% VIP Fleet discount
    if user and user.email.endswith("@evmotors-vip.com"):
        discount_amount += round(max(subtotal, 0.0) * VIP_DISCOUNT_RATE, 2)

    taxable = max(subtotal - discount_amount, 0.0)
    tax_amount = round(taxable * TAX_RATE, 2) if subtotal > 0 else 0.0
    shipping_fee = (
        float(shipping_override)
        if shipping_override is not None
        else (SHIPPING_FLAT_FEE if subtotal > 0 else 0.0)
    )
    total_amount = round(subtotal - discount_amount + tax_amount + shipping_fee, 2)

    return {
        "items": item_rows,
        "subtotal": subtotal,
        "discount_amount": round(discount_amount, 2),
        "tax_amount": tax_amount,
        "shipping_fee": round(shipping_fee, 2),
        "total_amount": total_amount,
    }
