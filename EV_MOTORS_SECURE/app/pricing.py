from decimal import Decimal, ROUND_HALF_UP
from app.config import SHIPPING_FLAT_FEE, TAX_RATE

COUPONS = {
    "EVWELCOME10": Decimal("0.10"),
    "CLEAN20": Decimal("0.20"),
}


def _money(val: Decimal) -> float:
    return float(val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def calculate_cart_totals(cart, user=None):
    """
    Hardened server-side pricing calculation:
    - Always uses authoritative Product.price from SQLite (never client-supplied prices).
    - Uses Python Decimal to prevent 32-bit integer overflow/wraparound.
    - Enforces single active coupon per cart (no stacking).
    """
    subtotal = Decimal("0.00")
    item_rows = []

    for item in cart.items:
        if item.quantity <= 0:
            continue
        unit_price = Decimal(str(item.product.price))
        line_total = unit_price * Decimal(item.quantity)
        subtotal += line_total
        item_rows.append(
            {
                "item": item,
                "unit_price": _money(unit_price),
                "line_total": _money(line_total),
            }
        )

    discount_amount = Decimal("0.00")
    if cart.last_coupon_code and cart.last_coupon_code in COUPONS and subtotal > Decimal("0.00"):
        discount_amount = (subtotal * COUPONS[cart.last_coupon_code]).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )

    taxable = max(subtotal - discount_amount, Decimal("0.00"))
    tax_amount = (taxable * Decimal(str(TAX_RATE))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) if subtotal > 0 else Decimal("0.00")
    shipping_fee = Decimal(str(SHIPPING_FLAT_FEE)) if subtotal > 0 else Decimal("0.00")
    total_amount = taxable + tax_amount + shipping_fee

    return {
        "items": item_rows,
        "subtotal": _money(subtotal),
        "discount_amount": _money(discount_amount),
        "tax_amount": _money(tax_amount),
        "shipping_fee": _money(shipping_fee),
        "total_amount": _money(total_amount),
    }
