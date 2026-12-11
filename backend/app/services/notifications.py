from __future__ import annotations

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models import Notification, Role, User


def notify(db: Session, user_id: int, type_: str, title: str, body: str | None = None, link: str | None = None) -> Notification:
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
