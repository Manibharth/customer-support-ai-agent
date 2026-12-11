"""Clearly labelled demonstration commerce records.

These records exist only so the support agents have something to look up. They
are flagged ``is_demo`` and rendered with a "Demo data" badge in the UI; tracking
numbers are prefixed ``DEMO-`` and payment methods say "(demo)". No real
transactions are ever represented.
"""
from __future__ import annotations

import random
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import utcnow
from app.models import Customer, Invoice, Order, OrderItem, Product
from app.utils.identifiers import unique_reference

CATALOG = [
    ("LM-HP-100", "Aurora Wireless Headphones", "audio", 129.00, "Over-ear Bluetooth headphones with ANC."),
    ("LM-SP-200", "Pulse Smart Speaker", "audio", 89.00, "Voice-assistant speaker with room-filling sound."),
    ("LM-KB-300", "Glide Mechanical Keyboard", "accessories", 149.00, "Low-profile mechanical keyboard, USB-C."),
    ("LM-MS-310", "Arc Ergonomic Mouse", "accessories", 59.00, "Vertical ergonomic wireless mouse."),
    ("LM-WT-400", "Stride Fitness Watch", "wearables", 199.00, "GPS fitness watch with heart-rate sensor."),
    ("LM-CH-500", "Volt 65W USB-C Charger", "power", 39.00, "GaN fast charger with two ports."),
    ("LM-PB-510", "Volt Power Bank 20k", "power", 49.00, "20,000 mAh power bank."),
    ("LM-CM-600", "Lumen 4K Webcam", "video", 119.00, "4K webcam with auto-framing."),
    ("LM-HB-700", "Nest Smart Hub", "smart-home", 99.00, "Smart-home hub (Zigbee/Thread)."),
    ("LM-LB-710", "Glow Smart Bulb (2-pack)", "smart-home", 29.00, "Colour smart bulbs, app controlled."),
]

CITIES = [("Chennai", "India"), ("Austin", "USA"), ("Berlin", "Germany"), ("Toronto", "Canada"), ("Sydney", "Australia")]


def ensure_products(db: Session) -> list[Product]:
    existing = {p.sku: p for p in db.scalars(select(Product))}
    for sku, name, cat, price, desc in CATALOG:
        if sku not in existing:
            p = Product(sku=sku, name=name, category=cat, price=price, description=desc, is_demo=True)
            db.add(p)
            existing[sku] = p
    db.flush()
    return list(existing.values())


def _invoice(db: Session, order: Order, status: str, issued, *, failure: str | None = None) -> Invoice:
    inv = Invoice(
        invoice_number=unique_reference(db, Invoice, "invoice_number", "INV"),
        order_id=order.id, customer_id=order.customer_id, amount=order.total_amount, currency=order.currency,
        status=status, payment_method="Visa •••• 4242 (demo)", issued_at=issued, due_at=issued + timedelta(days=14),
        paid_at=issued if status == "paid" else None, failure_reason=failure, is_demo=True,
    )
    db.add(inv)
    return inv


def create_demo_orders(db: Session, customer: Customer, seed: int | None = None) -> list[Order]:
    """Create five demo orders covering every support scenario (shipped, delivered, failed payment...)."""
    rng = random.Random(seed if seed is not None else customer.id * 7919)
    products = ensure_products(db)
    now = utcnow()
    address = f"{rng.randint(10, 999)} Demo Street, {customer.city or 'Demo City'}, {customer.country or 'Demo Country'}"

    scenarios = [
        # status, placed_days_ago, extra
        ("delivered", 12, {"delivered_days_ago": 8, "invoice": "paid"}),
        ("shipped", 3, {"eta_days": 3, "invoice": "paid"}),
        ("processing", 1, {"invoice": "pending"}),
        ("delivered", 75, {"delivered_days_ago": 68, "invoice": "paid"}),
        ("cancelled", 6, {"invoice": "failed", "failure": "Card declined by issuer (demo)"}),
    ]
    orders = []
    for status, placed_ago, extra in scenarios:
        picks = rng.sample(products, k=rng.randint(1, 3))
        placed = now - timedelta(days=placed_ago, hours=rng.randint(0, 20))
        order = Order(
            order_number=unique_reference(db, Order, "order_number", "ORD"),
            customer_id=customer.id, status=status, total_amount=0.0, currency="USD",
            shipping_address=address, placed_at=placed, is_demo=True,
        )
        db.add(order)
        db.flush()
        total = 0.0
        for p in picks:
            qty = rng.randint(1, 2)
            db.add(OrderItem(order_id=order.id, product_id=p.id, quantity=qty, unit_price=p.price))
            total += qty * p.price
        order.total_amount = round(total, 2)
        if status in ("shipped", "delivered"):
            order.carrier = "Demo Express"
            order.tracking_number = f"DEMO-TRK-{rng.randint(10**7, 10**8 - 1)}"
            order.shipped_at = placed + timedelta(days=1)
        if status == "shipped":
            order.estimated_delivery = now + timedelta(days=extra["eta_days"])
        if status == "delivered":
            order.delivered_at = now - timedelta(days=extra["delivered_days_ago"])
            order.estimated_delivery = order.delivered_at
        db.flush()
        _invoice(db, order, extra["invoice"], placed, failure=extra.get("failure"))
        orders.append(order)
    db.flush()
    return orders
