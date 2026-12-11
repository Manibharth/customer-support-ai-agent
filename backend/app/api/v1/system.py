"""Health, readiness, models, notifications and global search."""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, Query
from sqlalchemy import func, or_, select, text

from app.agents.llm import LLMUnavailableError, get_llm
from app.api.deps import DB, CurrentUser, Pagination, is_staff
from app.core.config import get_settings
from app.models import Conversation, KnowledgeDocument, Notification, Order, SupportTicket
from app.rag import vector_store
from app.schemas.common import Page
from app.services import commerce_service as commerce
from app.services import notifications as notif_svc
from app.services import settings_service

router = APIRouter(tags=["System"])


@router.get("/health", summary="Liveness probe")
def health() -> dict:
    return {"status": "ok", "service": get_settings().app_name}


@router.get("/branding", summary="Public branding: company name and active colour palette")
def branding(db: DB) -> dict:
    return {"company_name": settings_service.get(db, "app.company_name"),
            "brand_palette": settings_service.get(db, "app.brand_palette")}


@router.get("/ready", summary="Readiness: database, vector store and local AI status")
async def ready(db: DB) -> dict:
    checks: dict = {}
    try:
        db.execute(text("SELECT 1"))
        checks["database"] = {"ok": True}
    except Exception as exc:  # noqa: BLE001
        checks["database"] = {"ok": False, "error": str(exc)}
    n = await asyncio.to_thread(vector_store.count)
    checks["vector_store"] = {"ok": n >= 0, "vectors": max(n, 0)}
    ai = await get_llm().health()
    checks["ai"] = {"ok": bool(ai.get("available") and ai.get("model_available")), **ai}
    core_ok = checks["database"]["ok"]
    return {"status": "ready" if core_ok and checks["ai"]["ok"] else "degraded" if core_ok else "unavailable",
            "ai_available": checks["ai"]["ok"], "checks": checks}


@router.get("/models", summary="Local Ollama models and the configured chat/embedding models")
async def models(db: DB) -> dict:
    configured = {"chat_model": settings_service.get(db, "ai.model"), "embedding_model": get_settings().embedding_model}
    try:
        return {"available": True, "models": await get_llm().list_models(), **configured}
    except LLMUnavailableError as exc:
        return {"available": False, "models": [], "error": str(exc), **configured}


@router.get("/notifications", response_model=Page[dict], tags=["Notifications"], summary="Your notifications")
def notifications(user: CurrentUser, db: DB, pg: Pagination, unread_only: bool = False) -> Page[dict]:
    stmt = select(Notification).where(Notification.user_id == user.id)
    if unread_only:
        stmt = stmt.where(Notification.is_read.is_(False))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(Notification.id.desc()).offset(pg.offset).limit(pg.page_size)).all()
    items = [{"id": n.id, "type": n.type, "title": n.title, "body": n.body, "link": n.link, "is_read": n.is_read,
              "created_at": n.created_at.isoformat() if n.created_at else None} for n in rows]
    page = Page.build(items, total, pg.page, pg.page_size)
    return page


@router.get("/notifications/unread-count", tags=["Notifications"])
def unread_count(user: CurrentUser, db: DB) -> dict:
    return {"unread": db.scalar(select(func.count(Notification.id)).where(Notification.user_id == user.id,
                                                                          Notification.is_read.is_(False))) or 0}


@router.post("/notifications/{notification_id}/read", tags=["Notifications"])
def mark_one(notification_id: int, user: CurrentUser, db: DB) -> dict:
    return {"updated": notif_svc.mark_read(db, user.id, notification_id)}


@router.post("/notifications/read-all", tags=["Notifications"])
def mark_all(user: CurrentUser, db: DB) -> dict:
    return {"updated": notif_svc.mark_read(db, user.id)}


@router.get("/search", summary="Global search (role-scoped)")
def global_search(user: CurrentUser, db: DB, q: str = Query(..., min_length=2, max_length=100)) -> dict:
    like = f"%{q.strip()}%"
    staff = is_staff(user)
    t_stmt = select(SupportTicket).where(or_(SupportTicket.ticket_number.ilike(like), SupportTicket.subject.ilike(like)))
    c_stmt = select(Conversation).where(Conversation.title.ilike(like))
    o_stmt = select(Order).where(Order.order_number.ilike(like))
    if not staff:
        t_stmt = t_stmt.where(SupportTicket.customer_user_id == user.id)
        c_stmt = c_stmt.where(Conversation.user_id == user.id)
        cust = commerce.customer_for_user(db, user)
        o_stmt = o_stmt.where(Order.customer_id == (cust.id if cust else -1))
    d_stmt = select(KnowledgeDocument).where(KnowledgeDocument.title.ilike(like))
    if not staff:
        d_stmt = d_stmt.where(KnowledgeDocument.is_published.is_(True))
    base = "/admin" if staff else "/app"
    results = []
    for t in db.scalars(t_stmt.limit(5)).unique():
        results.append({"type": "ticket", "title": f"{t.ticket_number} · {t.subject}", "link": f"{base}/tickets/{t.id}"})
    for o in db.scalars(o_stmt.limit(5)):
        results.append({"type": "order", "title": f"{o.order_number} · {o.status}", "link": f"{base}/orders/{o.id}" if not staff else f"/admin/orders?q={o.order_number}"})
    for c in db.scalars(c_stmt.limit(5)):
        results.append({"type": "conversation", "title": c.title, "link": f"/admin/conversations/{c.id}" if staff else f"/app/chat/{c.id}"})
    for d in db.scalars(d_stmt.limit(5)):
        results.append({"type": "article", "title": d.title, "link": f"/admin/knowledge?doc={d.id}" if staff else f"/app/help/{d.id}"})
    return {"query": q, "results": results}
