"""The 13 support tools available to the agents (all scoped by ToolContext)."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError, ForbiddenError, NotFoundError
from app.database.session import SessionLocal
from app.models import Conversation, Customer, CustomerFeedback, Invoice, Message, Order, SupportTicket, User
from app.rag import retriever
from app.services import commerce_service as commerce
from app.services import conversation_service as convs
from app.services import ticket_service as tickets
from app.services.notifications import notify
from app.tools.base import ToolContext, tool

ORDER_PATTERN = r"(?i)^ORD-\d{4,8}$"
TICKET_PATTERN = r"(?i)^TCK-\d{4,8}$"


def _scope_customer(db: Session, ctx: ToolContext, customer_user_id: int | None) -> Customer | None:
    """Customers are always scoped to themselves; staff may target a specific customer."""
    if not ctx.is_staff:
        if customer_user_id is not None and customer_user_id != ctx.user_id:
            raise ForbiddenError("Customers can only access their own data.")
        c = db.scalar(select(Customer).where(Customer.user_id == ctx.user_id))
        if c is None:
            raise ForbiddenError("No customer profile for this account.")
        return c
    if customer_user_id is None:
        return None
    c = db.scalar(select(Customer).where(Customer.user_id == customer_user_id))
    if c is None:
        raise NotFoundError("Customer not found.")
    return c


def _user(db: Session, ctx: ToolContext) -> User:
    u = db.get(User, ctx.user_id)
    if u is None or not u.is_active:
        raise ForbiddenError("Account unavailable.")
    return u


# --- Inputs ------------------------------------------------------------------------------------------
class CustomerScopeInput(BaseModel):
    customer_user_id: int | None = Field(None, description="Staff only: target customer user id")


class SearchKnowledgeInput(BaseModel):
    query: str = Field(min_length=2, max_length=500)
    top_k: int | None = Field(None, ge=1, le=8)


class OrdersInput(CustomerScopeInput):
    status: Literal["processing", "shipped", "delivered", "cancelled", "returned"] | None = None
    limit: int = Field(10, ge=1, le=25)


class OrderNumberInput(BaseModel):
    order_number: str = Field(pattern=ORDER_PATTERN)

    @field_validator("order_number")
    @classmethod
    def upper(cls, v: str) -> str:
        return v.upper()


class InvoiceInput(CustomerScopeInput):
    order_number: str | None = Field(None, pattern=ORDER_PATTERN)
    invoice_number: str | None = Field(None, pattern=r"(?i)^INV-\d{4,8}$")


class RefundRequestInput(OrderNumberInput):
    reason: str = Field(min_length=5, max_length=2000)
    amount: float | None = Field(None, gt=0, le=100000)
    confirmed: bool = Field(False, description="Must be true: explicit customer confirmation")


class CreateTicketInput(BaseModel):
    subject: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=5, max_length=5000)
    category: Literal["general", "order", "billing", "refund", "technical", "account"] = "general"
    priority: Literal["low", "medium", "high", "urgent"] | None = None
    conversation_id: int | None = None
    order_number: str | None = Field(None, pattern=ORDER_PATTERN)
    sentiment: str | None = Field(None, max_length=20)
    ai_summary: str | None = Field(None, max_length=3000)


class TicketNumberInput(BaseModel):
    ticket_number: str = Field(pattern=TICKET_PATTERN)


class UpdateTicketStatusInput(TicketNumberInput):
    status: Literal["open", "in_progress", "pending", "resolved", "closed"]


class EscalateInput(BaseModel):
    conversation_id: int
    reason: str = Field(min_length=3, max_length=500)
    priority: Literal["low", "medium", "high", "urgent"] | None = None
    category: Literal["general", "order", "billing", "refund", "technical", "account"] = "general"
    sentiment: str | None = Field(None, max_length=20)


class ConversationInput(BaseModel):
    conversation_id: int


class FeedbackInput(BaseModel):
    message_id: int | None = None
    conversation_id: int | None = None
    ticket_id: int | None = None
    rating: int | None = Field(None, ge=1, le=5)
    helpful: bool | None = None
    comment: str | None = Field(None, max_length=1000)


# --- Tools -------------------------------------------------------------------------------------------
@tool("get_customer_profile", CustomerScopeInput, description="Profile of the authenticated customer.")
def get_customer_profile(db: Session, ctx: ToolContext, inp: CustomerScopeInput) -> dict:
    c = _scope_customer(db, ctx, inp.customer_user_id if ctx.is_staff else None)
    if c is None:
        raise AppError("customer_user_id is required for staff lookups.")
    u = db.get(User, c.user_id)
    return {"customer_number": c.customer_number, "full_name": u.full_name if u else None, "tier": c.tier,
            "city": c.city, "country": c.country, "member_since": c.created_at.date().isoformat() if c.created_at else None}


@tool("search_knowledge_base", SearchKnowledgeInput, timeout=45,
      description="Hybrid semantic + keyword search of published knowledge-base documents.")
async def search_knowledge_base(ctx: ToolContext, inp: SearchKnowledgeInput) -> dict:
    db = SessionLocal()
    try:
        hits, stats = await retriever.search(db, inp.query, k=inp.top_k, published_only=not ctx.is_staff)
        return {"hits": [h.to_dict() for h in hits], "stats": stats, "hit_count": len(hits),
                "top_score": stats.get("top_score", 0.0), "mode": stats.get("mode")}
    finally:
        db.close()


@tool("get_customer_orders", OrdersInput, description="List the authenticated customer's (demo) orders.")
def get_customer_orders(db: Session, ctx: ToolContext, inp: OrdersInput) -> dict:
    c = _scope_customer(db, ctx, inp.customer_user_id)
    orders, total = commerce.list_orders(db, c.id if c else None, status=inp.status, limit=inp.limit)
    return {"total": total, "orders": [commerce.order_to_dict(o, commerce.invoice_for_order(db, o.id)) for o in orders]}


@tool("get_order_status", OrderNumberInput, description="Status, shipping and tracking for one order.")
def get_order_status(db: Session, ctx: ToolContext, inp: OrderNumberInput) -> dict:
    c = _scope_customer(db, ctx, None) if not ctx.is_staff else None
    order = commerce.get_order(db, order_number=inp.order_number, customer_id=c.id if c else None)
    return commerce.order_to_dict(order, commerce.invoice_for_order(db, order.id))


@tool("get_invoice_details", InvoiceInput, description="Invoices and payment status, with detected billing issues.")
def get_invoice_details(db: Session, ctx: ToolContext, inp: InvoiceInput) -> dict:
    c = _scope_customer(db, ctx, inp.customer_user_id)
    stmt = select(Invoice)
    if c is not None:
        stmt = stmt.where(Invoice.customer_id == c.id)
    if inp.order_number:
        order = commerce.get_order(db, order_number=inp.order_number, customer_id=c.id if c else None)
        stmt = stmt.where(Invoice.order_id == order.id)
    if inp.invoice_number:
        stmt = stmt.where(Invoice.invoice_number == inp.invoice_number.upper())
    invoices = list(db.scalars(stmt.order_by(Invoice.issued_at.desc()).limit(20)))
    numbers = {o.id: o.order_number for o in db.scalars(select(Order).where(Order.id.in_([i.order_id for i in invoices])))}
    return {"invoices": [dict(commerce.invoice_to_dict(i), order_number=numbers.get(i.order_id)) for i in invoices],
            "issues": commerce.billing_issues(invoices)}


@tool("check_refund_eligibility", OrderNumberInput, description="Check an order against the refund policy.")
def check_refund_eligibility(db: Session, ctx: ToolContext, inp: OrderNumberInput) -> dict:
    c = _scope_customer(db, ctx, None) if not ctx.is_staff else None
    order = commerce.get_order(db, order_number=inp.order_number, customer_id=c.id if c else None)
    return commerce.refund_eligibility(db, order)


@tool("create_refund_request", RefundRequestInput, roles=("customer",), mutating=True,
      description="Submit a PENDING refund request. Requires explicit confirmation. Never moves money.")
def create_refund_request(db: Session, ctx: ToolContext, inp: RefundRequestInput) -> dict:
    c = _scope_customer(db, ctx, None)
    order = commerce.get_order(db, order_number=inp.order_number, customer_id=c.id)
    refund = commerce.create_refund_request(db, order=order, user=_user(db, ctx), reason=inp.reason,
                                            amount=inp.amount, confirmed=inp.confirmed, source="chat")
    return commerce.refund_to_dict(refund)


@tool("create_support_ticket", CreateTicketInput, mutating=True, description="Create a support ticket.")
def create_support_ticket(db: Session, ctx: ToolContext, inp: CreateTicketInput) -> dict:
    if ctx.is_staff:
        raise ForbiddenError("Staff create tickets on behalf of customers through the admin API.")
    c = _scope_customer(db, ctx, None)
    order_id = None
    if inp.order_number:
        order_id = commerce.get_order(db, order_number=inp.order_number, customer_id=c.id).id
    if inp.conversation_id is not None:
        convs.get_conversation_for_user(db, inp.conversation_id, _user(db, ctx))
    t = tickets.create_ticket(db, customer_user_id=ctx.user_id, subject=inp.subject, description=inp.description,
                              category=inp.category, priority=inp.priority, source="chat",
                              conversation_id=inp.conversation_id, order_id=order_id, ai_summary=inp.ai_summary,
                              sentiment=inp.sentiment, actor=_user(db, ctx))
    return tickets.ticket_to_dict(t)


class TicketStatusInput(BaseModel):
    ticket_number: str | None = Field(None, pattern=TICKET_PATTERN)


@tool("get_ticket_status", TicketStatusInput,
      description="Status of one ticket, or the caller's five most recent tickets when no number is given.")
def get_ticket_status(db: Session, ctx: ToolContext, inp: TicketStatusInput) -> dict:
    user = _user(db, ctx)
    if inp.ticket_number:
        return {"tickets": [tickets.ticket_to_dict(tickets.get_ticket(db, ticket_number=inp.ticket_number, user=user))]}
    rows = db.scalars(select(SupportTicket).where(SupportTicket.customer_user_id == user.id)
                      .order_by(SupportTicket.id.desc()).limit(5)).all()
    return {"tickets": [tickets.ticket_to_dict(t) for t in rows]}


@tool("update_ticket_status", UpdateTicketStatusInput, mutating=True,
      description="Update ticket status (customers may only close/reopen their own tickets).")
def update_ticket_status(db: Session, ctx: ToolContext, inp: UpdateTicketStatusInput) -> dict:
    user = _user(db, ctx)
    t = tickets.get_ticket(db, ticket_number=inp.ticket_number, user=user)
    return tickets.ticket_to_dict(tickets.update_ticket(db, t, {"status": inp.status}, user))


@tool("escalate_to_human", EscalateInput, roles=("customer",), mutating=True,
      description="Hand the conversation to a human agent with a summary and ticket.")
def escalate_to_human(db: Session, ctx: ToolContext, inp: EscalateInput) -> dict:
    user = _user(db, ctx)
    conv = convs.get_conversation_for_user(db, inp.conversation_id, user)
    msgs = convs.recent_messages(db, conv.id, 20)
    summary = convs.extractive_summary(msgs)
    ticket = db.scalar(select(SupportTicket).where(SupportTicket.conversation_id == conv.id,
                                                   SupportTicket.status.notin_(("resolved", "closed")))
                       .order_by(SupportTicket.id.desc()))
    if ticket is None:
        first_user = next((m.content for m in msgs if m.role == "user"), inp.reason)
        ticket = tickets.create_ticket(
            db, customer_user_id=user.id, subject=f"Human assistance requested: {convs.title_from(first_user)}",
            description=f"Escalated from AI chat. Reason: {inp.reason}\n\nConversation summary: {summary}",
            category=inp.category, priority=inp.priority, source="chat", conversation_id=conv.id,
            ai_summary=summary, sentiment=inp.sentiment, escalated=True, actor=user,
        )
    else:
        ticket.is_escalated = True
        ticket.ai_summary = summary
        if ticket.assigned_to_id is None:
            agent = tickets.pick_agent(db)
            if agent:
                ticket.assigned_to_id = agent.id
                notify(db, agent.id, "ticket_assigned", f"Escalation {ticket.ticket_number}", ticket.subject,
                       f"/admin/tickets/{ticket.id}")
        db.commit()
    conv = db.get(Conversation, conv.id)
    conv.status = "escalated"
    conv.human_requested = True
    conv.assigned_agent_id = ticket.assigned_to_id
    db.commit()
    db.refresh(ticket)
    return {"ticket_number": ticket.ticket_number, "ticket_id": ticket.id, "status": ticket.status,
            "priority": ticket.priority, "assigned_to": ticket.assignee.full_name if ticket.assignee else None,
            "summary": summary}


@tool("summarize_conversation", ConversationInput, description="Extractive summary of a conversation.")
def summarize_conversation(db: Session, ctx: ToolContext, inp: ConversationInput) -> dict:
    conv = convs.get_conversation_for_user(db, inp.conversation_id, _user(db, ctx))
    msgs = convs.recent_messages(db, conv.id, 30)
    return {"conversation_id": conv.id, "summary": conv.summary or convs.extractive_summary(msgs),
            "message_count": conv.message_count}


@tool("save_customer_feedback", FeedbackInput, roles=("customer",), mutating=True,
      description="Store a rating / helpful flag for a message, conversation or ticket.")
def save_customer_feedback(db: Session, ctx: ToolContext, inp: FeedbackInput) -> dict:
    if inp.rating is None and inp.helpful is None and not inp.comment:
        raise AppError("Provide a rating, a helpful flag or a comment.")
    user = _user(db, ctx)
    agent_name = None
    conv_id = inp.conversation_id
    if inp.message_id is not None:
        msg = db.get(Message, inp.message_id)
        if msg is None:
            raise NotFoundError("Message not found.")
        convs.get_conversation_for_user(db, msg.conversation_id, user)
        conv_id, agent_name = msg.conversation_id, msg.agent_name
    elif conv_id is not None:
        convs.get_conversation_for_user(db, conv_id, user)
    if inp.ticket_id is not None:
        tickets.get_ticket(db, ticket_id=inp.ticket_id, user=user)
    fb = None
    if inp.message_id is not None:
        fb = db.scalar(select(CustomerFeedback).where(CustomerFeedback.user_id == user.id,
                                                      CustomerFeedback.message_id == inp.message_id))
    if fb is None:
        fb = CustomerFeedback(user_id=user.id, message_id=inp.message_id)
        db.add(fb)
    fb.conversation_id, fb.ticket_id, fb.agent_name = conv_id, inp.ticket_id, agent_name
    fb.rating, fb.helpful, fb.comment = inp.rating, inp.helpful, inp.comment
    db.commit()
    return {"feedback_id": fb.id, "saved": True}

