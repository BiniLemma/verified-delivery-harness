"""Turns the world's raw answers into the policy's types, trying the field names a service is likely to use."""
import re
from datetime import date, datetime
from decimal import Decimal
from .policy import Line, Order


def pick(d: dict, *names, default=None):
    if not isinstance(d, dict):
        return default
    for n in names:
        if n in d and d[n] is not None:
            return d[n]
    for k, v in d.items():                     # one level down (e.g. {"order": {...}})
        if isinstance(v, dict):
            for n in names:
                if n in v and v[n] is not None:
                    return v[n]
    return default


def to_date(x) -> date | None:
    if not x:
        return None
    if isinstance(x, date) and not isinstance(x, datetime):
        return x
    s = str(x)
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).date()
    except ValueError:
        m = re.search(r"(\d{4})-(\d{2})-(\d{2})", s)
        return date(int(m[1]), int(m[2]), int(m[3])) if m else None


def dec(x, default="0") -> Decimal:
    if x is None or x == "":
        return Decimal(default)
    if isinstance(x, str):
        x = x.replace("$", "").replace(",", "").strip()
    return Decimal(str(x))


def truthy(x) -> bool:
    if isinstance(x, str):
        return x.strip().lower() in ("true", "yes", "1", "open", "y")
    return bool(x)


def order_from(raw) -> Order | None:
    o = raw.get("order", raw) if isinstance(raw, dict) else None
    if not isinstance(o, dict) or (raw.get("is_error") if isinstance(raw, dict) else False):
        return None
    oid = pick(o, "order_id", "id", "order_number", "number")
    if not oid:
        return None
    lines = []
    for i, l in enumerate(pick(o, "lines", "items", "line_items", default=[]) or []):
        parts = []
        for p in (pick(l, "kit_parts", "parts", "components", default=[]) or []):
            parts.append({"name": str(pick(p, "name", "title", "part", "sku", default="")),
                          "list_price": dec(pick(p, "list_price", "price", "list", default=0))})
        lines.append(Line(
            line_id=str(pick(l, "line_id", "id", "sku", default=f"L{i+1}")),
            name=str(pick(l, "name", "title", "product", "description", "sku", default=f"item {i+1}")),
            price=dec(pick(l, "price_paid", "paid", "amount_paid", "price", "total", default=0)),
            final_sale=truthy(pick(l, "final_sale", "is_final_sale", "finalSale", default=False)),
            refunded=dec(pick(l, "amount_refunded", "refunded", "already_refunded", "refunded_amount", default=0)),
            kit_parts=parts))
    disp = pick(o, "open_dispute", "dispute_open", "has_open_dispute", "dispute", default=False)
    if isinstance(disp, dict):
        disp = pick(disp, "open", "status", default=False)
    return Order(order_id=str(oid), email=str(pick(o, "customer_email", "email", default="")).lower(),
                 delivered=to_date(pick(o, "delivered_at", "delivery_date", "delivered_on", "delivered", "delivery")),
                 shipping_fee=dec(pick(o, "shipping_fee", "shipping", "shipping_paid", "shipping_cost", default=0)),
                 gift=truthy(pick(o, "gift", "is_gift", "gift_order", default=False)),
                 open_dispute=truthy(disp), lines=lines)


ORDER_NO = re.compile(r"(?i)\b(?:order\s*(?:number|no\.?|#)?\s*[:#]?\s*)([A-Z]{0,4}-?\d{3,})\b|#\s*([A-Z]{0,4}-?\d{3,})\b")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


def ticket_from(raw, payload) -> dict:
    t = raw.get("ticket", raw) if isinstance(raw, dict) else {}
    p = payload.get("ticket", payload) if isinstance(payload, dict) else {}
    merged = {**(p or {}), **(t or {})}
    subject = str(pick(merged, "subject", "title", default="") or "")
    body = str(pick(merged, "body", "message", "text", "description", "content", default="") or "")
    text = (subject + "\n" + body).strip()
    order_no = pick(merged, "order_number", "order_id", "order")
    if not order_no:
        m = ORDER_NO.search(text)
        order_no = (m[1] or m[2]) if m else None
    email = pick(merged, "customer_email", "requester_email", "from_email", "email", "from", "requester")
    if isinstance(email, dict):
        email = pick(email, "email", "address")
    if not email:
        m = EMAIL.search(text)
        email = m[0] if m else None
    return {"ticket_id": str(pick(merged, "ticket_id", "id", default="")), "text": text,
            "order_number": str(order_no) if order_no else None, "email": str(email).lower() if email else None,
            "created": to_date(pick(merged, "created_at", "created", "opened_at", "date"))}


def count_from(raw) -> int:
    if isinstance(raw, list):
        return len(raw)
    if isinstance(raw, dict):
        n = pick(raw, "count", "total", "n", "returns_count")
        if isinstance(n, (int, float, str)) and str(n).isdigit():
            return int(n)
        lst = pick(raw, "returns", "items", "results")
        if isinstance(lst, list):
            return len(lst)
    return 0
