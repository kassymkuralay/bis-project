"""Server-side, reusable percentage codes. No database schema changes."""
import json
import os
import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from fastapi import HTTPException


def promo_quote(price: Decimal, code: str) -> dict:
    normalized = code.strip().upper()
    if not re.fullmatch(r"[A-Z0-9_-]{1,32}", normalized):
        raise HTTPException(400, "This promo code is invalid or unavailable.")
    try:
        configured = json.loads(os.getenv("PROMO_CODES_JSON", "{}"))
        if not isinstance(configured, dict):
            raise ValueError()
        raw = configured.get(normalized)
        if raw is None:
            raise HTTPException(400, "This promo code is invalid or unavailable.")
        if isinstance(raw, bool):
            raise ValueError()
        percent = Decimal(str(raw))
        if not percent.is_finite() or not 0 < percent < 100:
            raise ValueError()
    except (ValueError, TypeError, InvalidOperation):
        raise HTTPException(503, "Promo codes are temporarily unavailable.") from None
    original = Decimal(price).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if original <= 0:
        raise HTTPException(409, "This class does not require individual payment.")
    discount = (original * percent / 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    total = original - discount
    if total <= 0 or discount <= 0:
        raise HTTPException(400, "This promo code is invalid or unavailable.")
    return dict(code=normalized, original=str(original), discount=str(discount), total=str(total))


def checkout_amount(price: Decimal, code: str | None, expected_total: Decimal | None) -> Decimal:
    if not code:
        if expected_total is not None:
            raise HTTPException(400, "Apply the promo code again before paying.")
        return price
    quote = promo_quote(price, code)
    total = Decimal(quote["total"])
    if expected_total is None or expected_total != total:
        raise HTTPException(409, "Apply the promo code again before paying.")
    return total
