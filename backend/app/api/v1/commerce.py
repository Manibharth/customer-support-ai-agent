"""Orders, invoices and refund requests (demo data)."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.api.deps import DB, CurrentUser, Pagination, StaffUser, is_staff
from app.core.errors import NotFoundError
from app.core.security import utcnow
from app.models import Customer, Invoice, Order, RefundRequest, User
from app.schemas.common import Page
from app.services import commerce_service as svc
from app.services.audit import audit

router = APIRouter(tags=["Orders & Billing"])


def _scope(db, user) -> int | None:
    """Customer → their customer id; staff → None (all)."""
    return None if is_staff(user) else svc.require_customer(db, user).id


def _with_customer(db, d: dict, customer_id: int) -> dict:
    c = db.get(Customer, customer_id)
    u = db.get(User, c.user_id) if c else None
    d["customer"] = {"id": c.id, "user_id": c.user_id, "customer_number": c.customer_number,
                     "full_name": u.full_name if u else None, "email": u.email if u else None} if c else None
    return d


@router.get("/orders", response_model=Page[dict], summary="List orders (customers: own; staff: all)")
def list_orders(user: CurrentUser, db: DB, pg: Pagination,
                status: Literal["processing", "shipped", "delivered", "cancelled", "returned"] | None = None,
                q: str | None = Query(None, max_length=50), customer_user_id: int | None = None) -> Page[dict]:
    cid = _scope(db, user)
    if cid is None and customer_user_id is not None:
        c = db.scalar(select(Customer).where(Customer.user_id == customer_user_id))
        cid = c.id if c else -1
    orders, total = svc.list_orders(db, cid, status=status, q=q, offset=pg.offset, limit=pg.page_size)
    items = []
    for o in orders:
        d = svc.order_to_dict(o, svc.invoice_for_order(db, o.id))
        items.append(_with_customer(db, d, o.customer_id) if is_staff(user) else d)
    return Page.build(items, total, pg.page, pg.page_size)


@router.get("/orders/{order_id}", summary="Order details")
def get_order(order_id: int, user: CurrentUser, db: DB) -> dict:
    o = svc.get_order(db, order_id=order_id, customer_id=_scope(db, user))
    d = svc.order_to_dict(o, svc.invoice_for_order(db, o.id))
    d["refund_eligibility"] = svc.refund_eligibility(db, o)
    d["refunds"] = [svc.refund_to_dict(r) for r in db.scalars(select(RefundRequest).where(RefundRequest.order_id == o.id))]
    return _with_customer(db, d, o.customer_id) if is_staff(user) else d


class OrderStatusUpdate(BaseModel):
    status: Literal["processing", "shipped", "delivered", "cancelled", "returned"]


@router.patch("/orders/{order_id}", summary="Update a demo order's status (staff)")
def update_order(order_id: int, body: OrderStatusUpdate, user: StaffUser, db: DB) -> dict:
    o = svc.get_order(db, order_id=order_id)
    before = o.status
    o.status = body.status
    if body.status == "delivered" and o.delivered_at is None:
        o.delivered_at = utcnow()
    db.commit()
    audit(db, "order.status_update", actor_id=user.id, actor_role=user.role_name, resource_type="order",
          resource_id=o.order_number, details={"before": before, "after": body.status})
    return svc.order_to_dict(o, svc.invoice_for_order(db, o.id))


@router.get("/invoices", summary="List invoices (with detected billing issues)")
def list_invoices(user: CurrentUser, db: DB, pg: Pagination,
                  status: Literal["paid", "pending", "failed", "refunded"] | None = None) -> dict:
    stmt = select(Invoice, Order.order_number).join(Order, Order.id == Invoice.order_id)
    cid = _scope(db, user)
    if cid is not None:
        stmt = stmt.where(Invoice.customer_id == cid)
    if status:
        stmt = stmt.where(Invoice.status == status)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.execute(stmt.order_by(Invoice.issued_at.desc()).offset(pg.offset).limit(pg.page_size)).all()
    issues = svc.billing_issues([r[0] for r in rows])
    page = Page.build([dict(svc.invoice_to_dict(i), order_number=num) for i, num in rows], total, pg.page, pg.page_size)
    page_dict = page.model_dump()
    page_dict["issues"] = issues
    return page_dict


class RefundCreate(BaseModel):
    order_id: int | None = None
    order_number: str | None = Field(None, pattern=r"(?i)^ORD-\d{4,8}$")
    reason: str = Field(min_length=5, max_length=2000)
    amount: float | None = Field(None, gt=0)
    confirm: bool = Field(False, description="Must be true. Creates a PENDING request only; no money moves.")


@router.post("/refunds", status_code=201, summary="Request a refund (requires confirm=true)")
def create_refund(body: RefundCreate, user: CurrentUser, db: DB) -> dict:
    customer = svc.require_customer(db, user)
    order = svc.get_order(db, order_id=body.order_id, order_number=body.order_number, customer_id=customer.id)
    r = svc.create_refund_request(db, order=order, user=user, reason=body.reason, amount=body.amount,
                                  confirmed=body.confirm, source="web")
    return svc.refund_to_dict(r)


@router.get("/refunds", response_model=Page[dict], summary="List refund requests")
def list_refunds(user: CurrentUser, db: DB, pg: Pagination,
                 status: Literal["pending", "approved", "rejected", "cancelled"] | None = None) -> Page[dict]:
    stmt = select(RefundRequest)
    cid = _scope(db, user)
    if cid is not None:
        stmt = stmt.where(RefundRequest.customer_id == cid)
    if status:
        stmt = stmt.where(RefundRequest.status == status)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(RefundRequest.created_at.desc()).offset(pg.offset).limit(pg.page_size)).unique().all()
    items = [svc.refund_to_dict(r) for r in rows]
    if is_staff(user):
        items = [_with_customer(db, d, r.customer_id) for d, r in zip(items, rows, strict=True)]
    return Page.build(items, total, pg.page, pg.page_size)


class RefundDecision(BaseModel):
    decision: Literal["approved", "rejected"]
    note: str | None = Field(None, max_length=2000)
    confirm: bool = Field(False, description="Must be true. Approval only changes a status; no money moves.")


@router.patch("/refunds/{refund_id}", summary="Approve or reject a refund request (staff, requires confirm=true)")
def decide_refund(refund_id: int, body: RefundDecision, user: StaffUser, db: DB) -> dict:
    r = db.get(RefundRequest, refund_id)
    if r is None:
        raise NotFoundError("Refund request not found.")
    return svc.refund_to_dict(svc.decide_refund(db, r, decision=body.decision, note=body.note, staff=user,
                                                confirmed=body.confirm))
