"""Orders, invoices and refund requests (demo data only; no real money movement)."""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError, ForbiddenError, NotFoundError
from app.core.security import utcnow
from app.models import Customer, Invoice, Order, RefundRequest, User
from app.services import settings_service
from app.services.audit import audit
from app.services.notifications import notify, notify_role
from app.utils.identifiers import unique_reference

OPEN_REFUND_STATUSES = ("pending", "approved")


def customer_for_user(db: Session, user: User) -> Customer | None:
    return db.scalar(select(Customer).where(Customer.user_id == user.id))


def require_customer(db: Session, user: User) -> Customer:
    c = customer_for_user(db, user)
    if c is None:
        raise ForbiddenError("This action is only available to customer accounts.")
    return c


def _iso(dt):
    return dt.isoformat() if dt else None


def order_to_dict(order: Order, invoice: Invoice | None = None) -> dict:
    return {
        "id": order.id, "order_number": order.order_number, "status": order.status,
        "total_amount": round(order.total_amount, 2), "currency": order.currency,
        "placed_at": _iso(order.placed_at), "shipped_at": _iso(order.shipped_at),
        "estimated_delivery": _iso(order.estimated_delivery), "delivered_at": _iso(order.delivered_at),
        "carrier": order.carrier, "tracking_number": order.tracking_number,
        "shipping_address": order.shipping_address, "is_demo": order.is_demo,
        "items": [{"product_name": i.product.name, "sku": i.product.sku, "quantity": i.quantity,
                   "unit_price": round(i.unit_price, 2)} for i in order.items],
        "invoice": invoice_to_dict(invoice) if invoice else None,
    }


def invoice_to_dict(inv: Invoice) -> dict:
    return {
        "id": inv.id, "invoice_number": inv.invoice_number, "order_id": inv.order_id, "amount": round(inv.amount, 2),
        "currency": inv.currency, "status": inv.status, "payment_method": inv.payment_method,
        "issued_at": _iso(inv.issued_at), "due_at": _iso(inv.due_at), "paid_at": _iso(inv.paid_at),
        "failure_reason": inv.failure_reason, "is_demo": inv.is_demo,
    }


def refund_to_dict(r: RefundRequest) -> dict:
    return {
        "id": r.id, "refund_number": r.refund_number, "order_id": r.order_id,
        "order_number": r.order.order_number if r.order else None, "customer_id": r.customer_id,
        "amount": round(r.amount, 2), "reason": r.reason, "status": r.status, "source": r.source,
        "eligibility": r.eligibility, "decision_note": r.decision_note, "decided_at": _iso(r.decided_at),
        "created_at": _iso(r.created_at), "is_demo": r.is_demo,
    }


def invoice_for_order(db: Session, order_id: int) -> Invoice | None:
    return db.scalar(select(Invoice).where(Invoice.order_id == order_id).order_by(Invoice.id.desc()))


def get_order(db: Session, *, order_id: int | None = None, order_number: str | None = None,
              customer_id: int | None = None) -> Order:
    stmt = select(Order)
    if order_id is not None:
        stmt = stmt.where(Order.id == order_id)
    elif order_number:
        stmt = stmt.where(func.upper(Order.order_number) == order_number.strip().upper())
    else:
        raise AppError("order_id or order_number is required")
    if customer_id is not None:  # customer scope: someone else's order looks exactly like a missing one
        stmt = stmt.where(Order.customer_id == customer_id)
    order = db.scalar(stmt)
    if order is None:
        raise NotFoundError("Order not found.")
    return order


def list_orders(db: Session, customer_id: int | None, *, status: str | None = None, q: str | None = None,
                offset: int = 0, limit: int = 20) -> tuple[list[Order], int]:
    stmt = select(Order)
    if customer_id is not None:
        stmt = stmt.where(Order.customer_id == customer_id)
    if status:
        stmt = stmt.where(Order.status == status)
    if q:
        stmt = stmt.where(Order.order_number.ilike(f"%{q.strip()}%"))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(Order.placed_at.desc()).offset(offset).limit(limit)).all()
    return list(rows), total


def billing_issues(invoices: list[Invoice]) -> list[str]:
    issues = []
    now = utcnow()
    for inv in invoices:
        if inv.status == "failed":
            issues.append(f"Payment for invoice {inv.invoice_number} failed"
                          + (f": {inv.failure_reason}" if inv.failure_reason else "") + ".")
        elif inv.status == "pending" and inv.due_at and inv.due_at < now:
            issues.append(f"Invoice {inv.invoice_number} is overdue (due {inv.due_at.date().isoformat()}).")
    paid_by_order: dict[int, int] = {}
    for inv in invoices:
        if inv.status == "paid":
            paid_by_order[inv.order_id] = paid_by_order.get(inv.order_id, 0) + 1
    for order_id, n in paid_by_order.items():
        if n > 1:
            issues.append(f"Possible duplicate charge: {n} paid invoices for the same order (id {order_id}).")
    return issues


def refund_eligibility(db: Session, order: Order) -> dict:
    window = int(settings_service.get(db, "refund.window_days"))
    review_limit = float(settings_service.get(db, "refund.max_auto_eligible_amount"))
    reasons: list[str] = []
    now = utcnow()
    days_since = None
    if order.status != "delivered":
        reasons.append(f"Order status is '{order.status}'; only delivered orders can be refunded "
                       "(cancelled orders are never charged, and in-transit orders can be refused on delivery).")
    elif order.delivered_at:
        days_since = (now - order.delivered_at).days
        if days_since > window:
            reasons.append(f"Delivered {days_since} days ago, outside the {window}-day refund window.")
    existing = db.scalar(select(RefundRequest).where(RefundRequest.order_id == order.id,
                                                     RefundRequest.status.in_(OPEN_REFUND_STATUSES)))
    if existing:
        reasons.append(f"A refund request ({existing.refund_number}, status {existing.status}) already exists.")
    invoice = invoice_for_order(db, order.id)
    if invoice is not None and invoice.status in ("failed", "refunded"):
        reasons.append(f"Invoice status is '{invoice.status}', so there is no captured payment to refund.")
    eligible = not reasons
    return {
        "order_number": order.order_number, "eligible": eligible, "reasons": reasons,
        "max_refund_amount": round(order.total_amount, 2) if eligible else 0.0, "currency": order.currency,
        "refund_window_days": window, "days_since_delivery": days_since,
        "requires_senior_review": eligible and order.total_amount > review_limit,
        "existing_refund": existing.refund_number if existing else None,
    }


def create_refund_request(db: Session, *, order: Order, user: User, reason: str, amount: float | None,
                          confirmed: bool, source: str = "web") -> RefundRequest:
    """Create a *pending* refund request. Requires explicit confirmation. Never moves money."""
    if not confirmed:
        raise AppError("Explicit confirmation is required to submit a refund request.", code="confirmation_required")
    reason = (reason or "").strip()
    if len(reason) < 5:
        raise AppError("Please describe the reason for the refund (at least 5 characters).", code="reason_required")
    elig = refund_eligibility(db, order)
    if not elig["eligible"]:
        raise AppError("This order is not eligible for a refund: " + " ".join(elig["reasons"]),
                       code="not_eligible", details=elig)
    amount = round(float(amount if amount is not None else order.total_amount), 2)
    if amount <= 0 or amount > elig["max_refund_amount"]:
        raise AppError(f"Refund amount must be between 0.01 and {elig['max_refund_amount']:.2f}.", code="invalid_amount")
    refund = RefundRequest(
        refund_number=unique_reference(db, RefundRequest, "refund_number", "RFD"), order_id=order.id,
        customer_id=order.customer_id, requested_by_id=user.id, amount=amount, reason=reason[:2000],
        status="pending", source=source, eligibility=elig, is_demo=order.is_demo,
    )
    db.add(refund)
    db.flush()
    notify_role(db, "admin", "refund_requested", f"Refund request {refund.refund_number}",
                f"{order.order_number}: {amount:.2f} {order.currency}", "/admin/refunds")
    notify_role(db, "agent", "refund_requested", f"Refund request {refund.refund_number}",
                f"{order.order_number}: {amount:.2f} {order.currency}", "/admin/refunds")
    db.commit()
    db.refresh(refund)
    audit(db, "refund.request", actor_id=user.id, actor_role=user.role_name, resource_type="refund",
          resource_id=refund.refund_number, details={"order": order.order_number, "amount": amount, "source": source})
    return refund


def decide_refund(db: Session, refund: RefundRequest, *, decision: str, note: str | None, staff: User,
                  confirmed: bool) -> RefundRequest:
    if not confirmed:
        raise AppError("Explicit confirmation is required for refund decisions.", code="confirmation_required")
    if decision not in ("approved", "rejected"):
        raise AppError("Decision must be 'approved' or 'rejected'.")
    if refund.status != "pending":
        raise AppError(f"Refund is already {refund.status}.", code="invalid_state")
    refund.status = decision
    refund.decision_note = (note or "").strip()[:2000] or None
    refund.decided_by_id = staff.id
    refund.decided_at = utcnow()
    customer = db.get(Customer, refund.customer_id)
    if customer:
        notify(db, customer.user_id, "refund_decision", f"Refund {refund.refund_number} {decision}",
               "Demo environment: no real payment was processed." if decision == "approved" else refund.decision_note,
               "/app/refunds")
    db.commit()
    audit(db, f"refund.{decision}", actor_id=staff.id, actor_role=staff.role_name, resource_type="refund",
          resource_id=refund.refund_number, details={"amount": refund.amount, "note": note})
    return refund
