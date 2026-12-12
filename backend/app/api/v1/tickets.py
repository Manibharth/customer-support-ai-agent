"""Support tickets: customers see their own; staff see all and can assign/comment/resolve."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select

from app.api.deps import DB, CurrentUser, Pagination, StaffUser, is_staff
from app.core.errors import ForbiddenError
from app.models import SupportTicket, TicketAssignment, User
from app.schemas.common import Page
from app.services import commerce_service as commerce
from app.services import ticket_service as svc
from app.services.conversation_service import get_conversation_for_user

router = APIRouter(prefix="/tickets", tags=["Tickets"])

Category = Literal["general", "order", "billing", "refund", "technical", "account"]
Priority = Literal["low", "medium", "high", "urgent"]
Status = Literal["open", "in_progress", "pending", "resolved", "closed"]


class TicketCreate(BaseModel):
    subject: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=10, max_length=5000)
    category: Category = "general"
    priority: Priority | None = None
    order_number: str | None = Field(None, pattern=r"(?i)^ORD-\d{4,8}$")
    conversation_id: int | None = None
    customer_user_id: int | None = Field(None, description="Staff only: create on behalf of a customer")


class TicketUpdate(BaseModel):
    status: Status | None = None
    priority: Priority | None = None
    category: Category | None = None
    subject: str | None = Field(None, min_length=3, max_length=200)
    is_escalated: bool | None = Field(None, description="Staff only: escalate to / de-escalate from human priority handling")


class CommentCreate(BaseModel):
    body: str = Field(min_length=1, max_length=5000)
    is_internal: bool = False


class AssignBody(BaseModel):
    assignee_id: int | None = None
    note: str | None = Field(None, max_length=255)


@router.post("", status_code=201, summary="Create a ticket")
def create_ticket(body: TicketCreate, user: CurrentUser, db: DB) -> dict:
    owner_id = user.id
    if is_staff(user):
        if body.customer_user_id is None:
            raise ForbiddenError("Staff must specify customer_user_id.")
        owner_id = body.customer_user_id
    elif body.customer_user_id not in (None, user.id):
        raise ForbiddenError("Customers can only create tickets for themselves.")
    owner = db.get(User, owner_id)
    customer = commerce.customer_for_user(db, owner) if owner else None
    if customer is None:
        raise ForbiddenError("Tickets must belong to a customer account.")
    order_id = None
    if body.order_number:
        order_id = commerce.get_order(db, order_number=body.order_number, customer_id=customer.id).id
    if body.conversation_id is not None:
        get_conversation_for_user(db, body.conversation_id, owner)
    t = svc.create_ticket(db, customer_user_id=owner_id, subject=body.subject, description=body.description,
                          category=body.category, priority=body.priority, source="web" if not is_staff(user) else "agent",
                          order_id=order_id, conversation_id=body.conversation_id, actor=user)
    return svc.ticket_to_dict(t, include_comments=True)


@router.get("", response_model=Page[dict], summary="List tickets (filter, search, sort)")
def list_tickets(
    user: CurrentUser, db: DB, pg: Pagination,
    status: Status | None = None, priority: Priority | None = None, category: Category | None = None,
    assigned_to: str | None = Query(None, description="'me', 'unassigned' or a user id (staff only)"),
    escalated: bool | None = None, q: str | None = Query(None, max_length=200),
    sort: Literal["created_at", "-created_at", "priority", "-updated_at", "updated_at"] = "-created_at",
) -> Page[dict]:
    stmt = select(SupportTicket)
    if not is_staff(user):
        stmt = stmt.where(SupportTicket.customer_user_id == user.id)
    elif assigned_to == "me":
        stmt = stmt.where(SupportTicket.assigned_to_id == user.id)
    elif assigned_to == "unassigned":
        stmt = stmt.where(SupportTicket.assigned_to_id.is_(None))
    elif assigned_to and assigned_to.isdigit():
        stmt = stmt.where(SupportTicket.assigned_to_id == int(assigned_to))
    if status:
        stmt = stmt.where(SupportTicket.status == status)
    if priority:
        stmt = stmt.where(SupportTicket.priority == priority)
    if category:
        stmt = stmt.where(SupportTicket.category == category)
    if escalated is not None:
        stmt = stmt.where(SupportTicket.is_escalated.is_(escalated))
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(SupportTicket.subject.ilike(like), SupportTicket.ticket_number.ilike(like),
                              SupportTicket.description.ilike(like)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    prio_order = func.instr("urgenthighmediumlow", SupportTicket.priority)
    order = {"created_at": SupportTicket.created_at.asc(), "-created_at": SupportTicket.created_at.desc(),
             "updated_at": SupportTicket.updated_at.asc(), "-updated_at": SupportTicket.updated_at.desc(),
             "priority": prio_order.asc()}[sort]
    rows = db.scalars(stmt.order_by(order, SupportTicket.id.desc()).offset(pg.offset).limit(pg.page_size)).unique().all()
    return Page.build([svc.ticket_to_dict(t) for t in rows], total, pg.page, pg.page_size)


@router.get("/{ticket_id}", summary="Ticket with comments")
def get_ticket(ticket_id: int, user: CurrentUser, db: DB) -> dict:
    t = svc.get_ticket(db, ticket_id=ticket_id, user=user)
    d = svc.ticket_to_dict(t, include_comments=True, include_internal=is_staff(user))
    if is_staff(user):
        names = {u.id: u.full_name for u in db.scalars(select(User).where(User.role_id.isnot(None)))}
        d["assignments"] = [
            {"assigned_to": names.get(a.assigned_to_id), "assigned_by": names.get(a.assigned_by_id) or "System",
             "note": a.note, "created_at": a.created_at.isoformat() if a.created_at else None}
            for a in db.scalars(select(TicketAssignment).where(TicketAssignment.ticket_id == t.id)
                                .order_by(TicketAssignment.id))
        ]
    return d


@router.patch("/{ticket_id}", summary="Update status/priority (customers may only close or reopen)")
def update_ticket(ticket_id: int, body: TicketUpdate, user: CurrentUser, db: DB) -> dict:
    t = svc.get_ticket(db, ticket_id=ticket_id, user=user)
    return svc.ticket_to_dict(svc.update_ticket(db, t, body.model_dump(exclude_unset=True), user), include_comments=True,
                              include_internal=is_staff(user))


@router.post("/{ticket_id}/comments", status_code=201, summary="Reply on a ticket (staff may post internal notes)")
def add_comment(ticket_id: int, body: CommentCreate, user: CurrentUser, db: DB) -> dict:
    t = svc.get_ticket(db, ticket_id=ticket_id, user=user)
    c = svc.add_comment(db, t, user, body.body, body.is_internal)
    return {"id": c.id, "body": c.body, "is_internal": c.is_internal,
            "created_at": c.created_at.isoformat() if c.created_at else None,
            "author": {"id": user.id, "full_name": user.full_name, "role": user.role_name}}


@router.post("/{ticket_id}/assign", summary="Assign a ticket to a support agent (staff)")
def assign(ticket_id: int, body: AssignBody, user: StaffUser, db: DB) -> dict:
    t = svc.get_ticket(db, ticket_id=ticket_id)
    return svc.ticket_to_dict(svc.assign_ticket(db, t, body.assignee_id, user, body.note), include_comments=True,
                              include_internal=True)
