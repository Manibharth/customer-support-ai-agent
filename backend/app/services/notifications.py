from __future__ import annotations

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models import Notification, Role, User


# Notification types users can switch off in their notification preferences.
NOTIFICATION_TYPES: dict[str, str] = {
    "ticket_created": "A ticket is created",
    "ticket_reply": "New replies on tickets",
    "ticket_status": "Ticket status changes",
    "ticket_assigned": "A ticket is assigned to me",
    "agent_reply": "A support agent replies in chat",
    "refund_requested": "New refund requests (staff)",
    "refund_decision": "Refund decisions",
    "password_reset_requested": "Password reset requests (admins)",
}


def wants(user: User | None, type_: str) -> bool:
    return user is not None and (user.notification_prefs or {}).get(type_, True) is not False


def notify(db: Session, user_id: int, type_: str, title: str, body: str | None = None, link: str | None = None) -> Notification | None:
    """Create an in-app notification unless the user switched this type off."""
    if not wants(db.get(User, user_id), type_):
        return None
    n = Notification(user_id=user_id, type=type_, title=title[:200], body=body, link=link)
    db.add(n)
    return n


def notify_role(db: Session, role: str, type_: str, title: str, body: str | None = None, link: str | None = None) -> None:
    ids = db.scalars(select(User.id).join(Role).where(Role.name == role, User.is_active.is_(True))).all()
    for uid in ids:
        notify(db, uid, type_, title, body, link)


def mark_read(db: Session, user_id: int, notification_id: int | None = None) -> int:
    stmt = update(Notification).where(Notification.user_id == user_id, Notification.is_read.is_(False))
    if notification_id is not None:
        stmt = stmt.where(Notification.id == notification_id)
    res = db.execute(stmt.values(is_read=True))
    db.commit()
    return res.rowcount or 0
