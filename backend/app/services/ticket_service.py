"""Support ticket lifecycle: creation, priority, assignment, comments and status transitions."""
from __future__ import annotations

import re

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError, ForbiddenError, NotFoundError
from app.core.security import utcnow
from app.models import Role, SupportTicket, TicketAssignment, TicketComment, User
from app.models.ticket import TICKET_CATEGORIES, TICKET_PRIORITIES, TICKET_STATUSES
from app.services import settings_service
from app.services.audit import audit
from app.services.notifications import notify, notify_role
from app.utils.identifiers import unique_reference

CUSTOMER_ALLOWED_STATUS = {"closed", "open"}
URGENT_WORDS = re.compile(r"(?i)\b(urgent|asap|immediately|emergency|fraud|stolen|hacked|unauthori[sz]ed charge|lawyer|legal)\b")


def suggest_priority(db: Session, category: str, sentiment: str | None, text: str) -> str:
    if URGENT_WORDS.search(text or ""):
        return "urgent" if category in ("billing", "account") else "high"
    if sentiment == "negative" and category in ("billing", "refund", "order"):
        return "high"
    if sentiment == "negative":
        return "medium"
    return str(settings_service.get(db, "tickets.default_priority"))


def pick_agent(db: Session) -> User | None:
    """Least-loaded active support agent (falls back to an admin)."""
    open_count = (select(SupportTicket.assigned_to_id, func.count().label("n"))
                  .where(SupportTicket.status.in_(("open", "in_progress", "pending")))
                  .group_by(SupportTicket.assigned_to_id).subquery())
    for role in ("agent", "admin"):
        stmt = (select(User).join(Role).outerjoin(open_count, open_count.c.assigned_to_id == User.id)
                .where(Role.name == role, User.is_active.is_(True))
                .order_by(func.coalesce(open_count.c.n, 0), User.id))
        user = db.scalars(stmt).first()
        if user:
            return user
    return None


def get_ticket(db: Session, *, ticket_id: int | None = None, ticket_number: str | None = None,
               user: User | None = None) -> SupportTicket:
    stmt = select(SupportTicket)
    if ticket_id is not None:
        stmt = stmt.where(SupportTicket.id == ticket_id)
    elif ticket_number:
        stmt = stmt.where(func.upper(SupportTicket.ticket_number) == ticket_number.strip().upper())
    else:
        raise AppError("ticket_id or ticket_number required")
    if user is not None and user.role_name == "customer":
        stmt = stmt.where(SupportTicket.customer_user_id == user.id)
    ticket = db.scalar(stmt)
    if ticket is None:
        raise NotFoundError("Ticket not found.")
    return ticket


def create_ticket(db: Session, *, customer_user_id: int, subject: str, description: str, category: str = "general",
                  priority: str | None = None, source: str = "web", conversation_id: int | None = None,
                  order_id: int | None = None, ai_summary: str | None = None, sentiment: str | None = None,
                  escalated: bool = False, actor: User | None = None, assign: bool = False) -> SupportTicket:
    category = category if category in TICKET_CATEGORIES else "general"
    priority = priority if priority in TICKET_PRIORITIES else suggest_priority(db, category, sentiment,
                                                                                f"{subject} {description}")
    ticket = SupportTicket(
        ticket_number=unique_reference(db, SupportTicket, "ticket_number", "TCK"), customer_user_id=customer_user_id,
        conversation_id=conversation_id, order_id=order_id, subject=subject.strip()[:200],
        description=description.strip()[:5000], category=category, priority=priority, status="open", source=source,
        ai_summary=ai_summary, sentiment=sentiment, is_escalated=escalated,
    )
    db.add(ticket)
    db.flush()
    if assign or escalated:
        agent = pick_agent(db)
        if agent:
            ticket.assigned_to_id = agent.id
            db.add(TicketAssignment(ticket_id=ticket.id, assigned_to_id=agent.id, assigned_by_id=None,
                                    note="Auto-assigned (least-loaded agent)"))
            notify(db, agent.id, "ticket_assigned", f"{'Escalation' if escalated else 'Ticket'} {ticket.ticket_number}",
                   ticket.subject, f"/admin/tickets/{ticket.id}")
    else:
        notify_role(db, "agent", "ticket_created", f"New ticket {ticket.ticket_number}", ticket.subject,
                    f"/admin/tickets/{ticket.id}")
    notify(db, customer_user_id, "ticket_created", f"Ticket {ticket.ticket_number} created",
           "We'll keep you updated here.", f"/app/tickets/{ticket.id}")
    db.commit()
    db.refresh(ticket)
    audit(db, "ticket.create", actor_id=actor.id if actor else customer_user_id,
          actor_role=actor.role_name if actor else "customer", resource_type="ticket", resource_id=ticket.ticket_number,
          details={"source": source, "category": category, "priority": priority, "escalated": escalated})
    return ticket


def assign_ticket(db: Session, ticket: SupportTicket, assignee_id: int | None, by: User, note: str | None = None) -> SupportTicket:
    if assignee_id is not None:
        assignee = db.get(User, assignee_id)
        if assignee is None or assignee.role_name not in ("agent", "admin") or not assignee.is_active:
            raise AppError("Assignee must be an active support agent or administrator.", code="invalid_assignee")
    ticket.assigned_to_id = assignee_id
    if ticket.status == "open" and assignee_id:
        ticket.status = "in_progress"
    db.add(TicketAssignment(ticket_id=ticket.id, assigned_to_id=assignee_id, assigned_by_id=by.id, note=note))
    if assignee_id and assignee_id != by.id:
        notify(db, assignee_id, "ticket_assigned", f"Ticket {ticket.ticket_number} assigned to you", ticket.subject,
               f"/admin/tickets/{ticket.id}")
    db.commit()
    audit(db, "ticket.assign", actor_id=by.id, actor_role=by.role_name, resource_type="ticket",
          resource_id=ticket.ticket_number, details={"assignee_id": assignee_id})
    db.refresh(ticket)
    return ticket


def add_comment(db: Session, ticket: SupportTicket, author: User, body: str, is_internal: bool = False) -> TicketComment:
    body = (body or "").strip()
    if not body:
        raise AppError("Comment cannot be empty.")
    staff = author.role_name in ("agent", "admin")
    if is_internal and not staff:
        raise ForbiddenError("Customers cannot post internal notes.")
    c = TicketComment(ticket_id=ticket.id, author_id=author.id, body=body[:5000], is_internal=is_internal)
    db.add(c)
    if staff and not is_internal:
        if ticket.first_response_at is None:
            ticket.first_response_at = utcnow()
        if ticket.status == "open":
            ticket.status = "in_progress"
        notify(db, ticket.customer_user_id, "ticket_reply", f"New reply on {ticket.ticket_number}", body[:140],
               f"/app/tickets/{ticket.id}")
    elif not staff:
        if ticket.status in ("pending", "resolved"):
            ticket.status = "open"
        if ticket.assigned_to_id:
            notify(db, ticket.assigned_to_id, "ticket_reply", f"Customer replied on {ticket.ticket_number}",
                   body[:140], f"/admin/tickets/{ticket.id}")
    db.commit()
    db.refresh(c)
    audit(db, "ticket.comment", actor_id=author.id, actor_role=author.role_name, resource_type="ticket",
          resource_id=ticket.ticket_number, details={"internal": is_internal})
    return c


def update_ticket(db: Session, ticket: SupportTicket, changes: dict, actor: User) -> SupportTicket:
    staff = actor.role_name in ("agent", "admin")
    changes = {k: v for k, v in changes.items() if v is not None}
    if not staff:
        illegal = set(changes) - {"status"}
        if illegal:
            raise ForbiddenError(f"Customers cannot change: {', '.join(sorted(illegal))}")
        if "status" in changes and changes["status"] not in CUSTOMER_ALLOWED_STATUS:
            raise ForbiddenError("Customers can only close or reopen their own tickets.")
    if "status" in changes:
        if changes["status"] not in TICKET_STATUSES:
            raise AppError(f"Invalid status. Allowed: {', '.join(TICKET_STATUSES)}")
        if changes["status"] in ("resolved", "closed") and ticket.resolved_at is None:
            ticket.resolved_at = utcnow()
        if changes["status"] in ("open", "in_progress", "pending"):
            ticket.resolved_at = None
        if changes["status"] != ticket.status and staff:
            notify(db, ticket.customer_user_id, "ticket_status",
                   f"{ticket.ticket_number} is now {changes['status'].replace('_', ' ')}", ticket.subject,
                   f"/app/tickets/{ticket.id}")
    if "priority" in changes and changes["priority"] not in TICKET_PRIORITIES:
        raise AppError(f"Invalid priority. Allowed: {', '.join(TICKET_PRIORITIES)}")
    if "category" in changes and changes["category"] not in TICKET_CATEGORIES:
        raise AppError(f"Invalid category. Allowed: {', '.join(TICKET_CATEGORIES)}")
    before = {k: getattr(ticket, k) for k in changes}
    if changes.get("is_escalated") is True and not ticket.is_escalated:
        if ticket.priority in ("low", "medium") and "priority" not in changes:
            changes["priority"] = "high"  # escalations jump the queue
        if ticket.assigned_to_id is None:
            agent = pick_agent(db)
            if agent:
                ticket.assigned_to_id = agent.id
                db.add(TicketAssignment(ticket_id=ticket.id, assigned_to_id=agent.id, assigned_by_id=actor.id,
                                        note="Auto-assigned on escalation"))
        if ticket.assigned_to_id and ticket.assigned_to_id != actor.id:
            notify(db, ticket.assigned_to_id, "ticket_assigned", f"Escalated: {ticket.ticket_number}", ticket.subject,
                   f"/admin/tickets/{ticket.id}")
    for k, v in changes.items():
        if k in ("status", "priority", "category", "subject", "is_escalated"):
            setattr(ticket, k, v)
    db.commit()
    db.refresh(ticket)
    audit(db, "ticket.update", actor_id=actor.id, actor_role=actor.role_name, resource_type="ticket",
          resource_id=ticket.ticket_number, details={"before": {k: str(v) for k, v in before.items()}, "after": changes})
    return ticket


def ticket_to_dict(t: SupportTicket, *, include_comments: bool = False, include_internal: bool = False) -> dict:
    d = {
        "id": t.id, "ticket_number": t.ticket_number, "subject": t.subject, "description": t.description,
        "category": t.category, "priority": t.priority, "status": t.status, "source": t.source,
        "is_escalated": t.is_escalated, "conversation_id": t.conversation_id, "order_id": t.order_id,
        "ai_summary": t.ai_summary, "sentiment": t.sentiment,
        "customer": {"id": t.customer.id, "full_name": t.customer.full_name, "email": t.customer.email} if t.customer else None,
        "assignee": {"id": t.assignee.id, "full_name": t.assignee.full_name} if t.assignee else None,
        "first_response_at": t.first_response_at.isoformat() if t.first_response_at else None,
        "resolved_at": t.resolved_at.isoformat() if t.resolved_at else None,
        "created_at": t.created_at.isoformat() if t.created_at else None,
        "updated_at": t.updated_at.isoformat() if t.updated_at else None,
        "is_demo": t.is_demo,
    }
    if include_comments:
        d["comments"] = [
            {"id": c.id, "body": c.body, "is_internal": c.is_internal,
             "created_at": c.created_at.isoformat() if c.created_at else None,
             "author": {"id": c.author.id, "full_name": c.author.full_name, "role": c.author.role_name} if c.author else None}
            for c in t.comments if include_internal or not c.is_internal
        ]
    return d
