"""Administration & human-support endpoints."""
from __future__ import annotations

from datetime import date
from typing import Any, Literal

from fastapi import APIRouter, Query
from fastapi.responses import Response
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import func, or_, select

from app.agents.llm import LLMUnavailableError, get_llm
from app.api.deps import DB, AdminUser, InteractiveAdmin, Pagination, StaffUser
from app.core.errors import AppError, ForbiddenError, NotFoundError
from app.models import (
    AIAgentLog,
    ApiKey,
    AuditLog,
    Conversation,
    Customer,
    Message,
    Order,
    Role,
    SupportTicket,
    User,
)
from app.schemas.auth import UserOut, _password_policy
from app.schemas.common import Page
from app.services import analytics_service as analytics
from app.services import commerce_service as commerce
from app.services import api_key_service, auth_service, settings_service
from app.services import conversation_service as convs
from app.services import ticket_service
from app.services.audit import audit
from app.tools import list_tools

router = APIRouter(prefix="/admin", tags=["Administration"])

AI_AGENT_INFO = {
    "supervisor": "Classifies intent (rules first, LLM JSON fallback), routes to specialists, limits hops.",
    "faq": "Answers questions from the knowledge base with citations; refuses to guess.",
    "order": "Looks up the customer's orders, shipping and tracking. Never invents tracking data.",
    "billing": "Explains invoices and payment status; flags failed/overdue/duplicate payments.",
    "refund": "Checks refund eligibility and prepares refund requests that need explicit confirmation.",
    "technical": "Step-by-step troubleshooting grounded in help articles; offers tickets.",
    "sentiment": "Lexicon + LLM sentiment; recommends (never forces) human help.",
    "ticket": "Creates and reports support tickets with category, priority and summary.",
    "escalation": "Hands conversations to human agents with a summary and assignment.",
    "validation": "Checks grounding, privacy, tone and unauthorized-action claims before replying.",
    "general": "Greetings, small talk, out-of-scope requests and prompt-injection refusals.",
}


def _range(start: date | None, end: date | None):
    return analytics.resolve_range(start, end)


@router.get("/dashboard", summary="Overview metrics computed from the database")
def dashboard(user: StaffUser, db: DB, start: date | None = None, end: date | None = None) -> dict:
    s, e = _range(start, end)
    return analytics.dashboard(db, s, e)


@router.get("/analytics", summary="Detailed analytics: agents, knowledge retrieval, intents, sentiment")
def detailed(user: StaffUser, db: DB, start: date | None = None, end: date | None = None) -> dict:
    s, e = _range(start, end)
    return {**analytics.dashboard(db, s, e), "agent_performance": analytics.agent_performance(db, s, e),
            "knowledge": analytics.knowledge_stats(db, s, e), **analytics.intent_sentiment(db, s, e)}


@router.get("/reports/export", summary="Export a CSV report")
def export(user: StaffUser, db: DB,
           report: Literal["tickets", "conversations", "daily_volume", "agent_performance", "feedback"] = "tickets",
           start: date | None = None, end: date | None = None) -> Response:
    s, e = _range(start, end)
    data = analytics.export_csv(db, report, s, e)
    audit(db, "report.export", actor_id=user.id, actor_role=user.role_name, details={"report": report})
    fname = f"{report}_{s.date().isoformat()}_{e.date().isoformat()}.csv"
    return Response(content=data, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{fname}"'})


@router.get("/customers", response_model=Page[dict], summary="Customers with activity counts")
def customers(user: StaffUser, db: DB, pg: Pagination, q: str | None = Query(None, max_length=100)) -> Page[dict]:
    stmt = select(User, Customer).join(Customer, Customer.user_id == User.id)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(User.full_name.ilike(like), User.email.ilike(like), Customer.customer_number.ilike(like)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.execute(stmt.order_by(User.created_at.desc()).offset(pg.offset).limit(pg.page_size)).all()
    uids = [u.id for u, _ in rows]
    cids = [c.id for _, c in rows]
    conv_n = dict(db.execute(select(Conversation.user_id, func.count()).where(Conversation.user_id.in_(uids)).group_by(Conversation.user_id)).all())
    tick_n = dict(db.execute(select(SupportTicket.customer_user_id, func.count()).where(SupportTicket.customer_user_id.in_(uids)).group_by(SupportTicket.customer_user_id)).all())
    ord_n = dict(db.execute(select(Order.customer_id, func.count()).where(Order.customer_id.in_(cids)).group_by(Order.customer_id)).all())
    items = [{"user_id": u.id, "customer_id": c.id, "customer_number": c.customer_number, "full_name": u.full_name,
              "email": u.email, "tier": c.tier, "city": c.city, "country": c.country, "is_active": u.is_active,
              "is_demo": c.is_demo, "created_at": u.created_at.isoformat() if u.created_at else None,
              "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None,
              "conversations": conv_n.get(u.id, 0), "tickets": tick_n.get(u.id, 0), "orders": ord_n.get(c.id, 0)}
             for u, c in rows]
    return Page.build(items, total, pg.page, pg.page_size)


@router.get("/customers/{user_id}", summary="Customer 360° view")
def customer_detail(user_id: int, user: StaffUser, db: DB) -> dict:
    u = db.get(User, user_id)
    if u is None or u.customer is None:
        raise NotFoundError("Customer not found.")
    c = u.customer
    tickets = db.scalars(select(SupportTicket).where(SupportTicket.customer_user_id == u.id).order_by(SupportTicket.id.desc()).limit(10)).unique().all()
    conversations = db.scalars(select(Conversation).where(Conversation.user_id == u.id).order_by(Conversation.id.desc()).limit(10)).all()
    orders, _ = commerce.list_orders(db, c.id, limit=10)
    return {"user": UserOut.from_user(u).model_dump(mode="json"),
            "tickets": [ticket_service.ticket_to_dict(t) for t in tickets],
            "conversations": [convs.conversation_to_dict(cv) for cv in conversations],
            "orders": [commerce.order_to_dict(o, commerce.invoice_for_order(db, o.id)) for o in orders]}


@router.get("/conversations", response_model=Page[dict], summary="Live conversations monitor")
def live_conversations(user: StaffUser, db: DB, pg: Pagination,
                       status: Literal["active", "escalated", "resolved", "closed"] | None = None,
                       human_requested: bool | None = None, q: str | None = Query(None, max_length=100)) -> Page[dict]:
    stmt = select(Conversation, User).join(User, User.id == Conversation.user_id)
    if status:
        stmt = stmt.where(Conversation.status == status)
    if human_requested is not None:
        stmt = stmt.where(Conversation.human_requested.is_(human_requested))
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Conversation.title.ilike(like), User.full_name.ilike(like), User.email.ilike(like)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.execute(stmt.order_by(func.coalesce(Conversation.last_message_at, Conversation.created_at).desc())
                      .offset(pg.offset).limit(pg.page_size)).all()
    items = []
    for conv, owner in rows:
        last = db.scalar(select(Message).where(Message.conversation_id == conv.id).order_by(Message.id.desc()))
        d = convs.conversation_to_dict(conv, owner=owner)
        d["last_message"] = {"role": last.role, "content": last.content[:160]} if last else None
        items.append(d)
    return Page.build(items, total, pg.page, pg.page_size)


@router.get("/inbox", summary="Human support inbox: escalations and assigned work")
def inbox(user: StaffUser, db: DB) -> dict:
    open_states = ("open", "in_progress", "pending")
    mine = db.scalars(select(SupportTicket).where(SupportTicket.assigned_to_id == user.id, SupportTicket.status.in_(open_states))
                      .order_by(SupportTicket.updated_at.desc()).limit(50)).unique().all()
    unassigned = db.scalars(select(SupportTicket).where(SupportTicket.assigned_to_id.is_(None), SupportTicket.status.in_(open_states))
                            .order_by(SupportTicket.created_at.desc()).limit(50)).unique().all()
    escalated = db.scalars(select(SupportTicket).where(SupportTicket.is_escalated.is_(True), SupportTicket.status.in_(open_states))
                           .order_by(SupportTicket.created_at.desc()).limit(50)).unique().all()
    waiting = db.execute(select(Conversation, User).join(User, User.id == Conversation.user_id)
                         .where(Conversation.status == "escalated").order_by(Conversation.last_message_at.desc()).limit(50)).all()
    return {"assigned_to_me": [ticket_service.ticket_to_dict(t) for t in mine],
            "unassigned": [ticket_service.ticket_to_dict(t) for t in unassigned],
            "escalated": [ticket_service.ticket_to_dict(t) for t in escalated],
            "waiting_conversations": [convs.conversation_to_dict(c, owner=u) for c, u in waiting]}


@router.get("/staff", summary="Support staff with current workload")
def staff(user: StaffUser, db: DB) -> list[dict]:
    load = dict(db.execute(select(SupportTicket.assigned_to_id, func.count()).where(
        SupportTicket.status.in_(("open", "in_progress", "pending"))).group_by(SupportTicket.assigned_to_id)).all())
    rows = db.scalars(select(User).join(Role).where(Role.name.in_(("agent", "admin")), User.is_active.is_(True)).order_by(User.full_name)).all()
    return [{"id": u.id, "full_name": u.full_name, "email": u.email, "role": u.role_name, "open_tickets": load.get(u.id, 0)} for u in rows]


@router.get("/agents", summary="AI agents: configuration + performance")
def ai_agents(user: StaffUser, db: DB, start: date | None = None, end: date | None = None) -> dict:
    s, e = _range(start, end)
    cfg = settings_service.get_all(db)
    perf = {p["agent"]: p for p in analytics.agent_performance(db, s, e)}
    return {
        "agents": [{"name": n, "description": d, "enabled": cfg["agents.enabled"].get(n, True),
                    "locked": n in ("supervisor", "validation"), "performance": perf.get(n)} for n, d in AI_AGENT_INFO.items()],
        "max_iterations": cfg["agents.max_iterations"],
        "escalate_on_repeated_frustration": cfg["agents.escalate_on_repeated_frustration"],
        "tools": list_tools(),
    }


@router.get("/settings", summary="All runtime settings with defaults and constraints")
def get_settings_(user: StaffUser, db: DB) -> dict:
    return {"settings": settings_service.describe(db)}


class SettingsPatch(BaseModel):
    changes: dict[str, Any] = Field(min_length=1)


@router.patch("/settings", summary="Update runtime settings (admin)")
async def patch_settings(body: SettingsPatch, user: InteractiveAdmin, db: DB) -> dict:
    if "ai.model" in body.changes:
        try:
            names = {m["name"] for m in await get_llm().list_models()}
        except Exception:  # noqa: BLE001
            names = set()
        if names and body.changes["ai.model"] not in names:
            raise AppError(f"Model '{body.changes['ai.model']}' is not installed in Ollama. Run: ollama pull "
                           f"{body.changes['ai.model']}", code="model_not_installed")
    applied = settings_service.update(db, body.changes, user.id)
    audit(db, "settings.update", actor_id=user.id, actor_role=user.role_name, details={"changes": applied})
    return {"applied": applied, "settings": settings_service.describe(db)}


@router.get("/logs", response_model=Page[dict], summary="System logs: audit trail or AI agent steps (admin)")
def logs(user: AdminUser, db: DB, pg: Pagination, type: Literal["audit", "agent"] = "audit",
         q: str | None = Query(None, max_length=100), status: str | None = None) -> Page[dict]:
    if type == "audit":
        stmt = select(AuditLog)
        if q:
            stmt = stmt.where(or_(AuditLog.action.ilike(f"%{q}%"), AuditLog.resource_id.ilike(f"%{q}%")))
        if status:
            stmt = stmt.where(AuditLog.status == status)
        total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        rows = db.scalars(stmt.order_by(AuditLog.id.desc()).offset(pg.offset).limit(pg.page_size)).all()
        items = [{"id": r.id, "action": r.action, "actor_id": r.actor_id, "actor_role": r.actor_role,
                  "resource_type": r.resource_type, "resource_id": r.resource_id, "status": r.status,
                  "ip_address": r.ip_address, "details": r.details, "created_at": r.created_at.isoformat()} for r in rows]
    else:
        stmt = select(AIAgentLog)
        if q:
            stmt = stmt.where(or_(AIAgentLog.agent_name.ilike(f"%{q}%"), AIAgentLog.step.ilike(f"%{q}%"),
                                  AIAgentLog.tool_name.ilike(f"%{q}%")))
        if status:
            stmt = stmt.where(AIAgentLog.status == status)
        total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        rows = db.scalars(stmt.order_by(AIAgentLog.id.desc()).offset(pg.offset).limit(pg.page_size)).all()
        items = [{"id": r.id, "agent": r.agent_name, "step": r.step, "tool": r.tool_name, "intent": r.intent,
                  "status": r.status, "latency_ms": r.latency_ms, "conversation_id": r.conversation_id,
                  "input": r.input_summary, "output": r.output_summary, "error": r.error,
                  "created_at": r.created_at.isoformat()} for r in rows]
    return Page.build(items, total, pg.page, pg.page_size)


@router.get("/users", response_model=Page[dict], summary="All users and roles (admin)")
def users(user: AdminUser, db: DB, pg: Pagination, role: Literal["customer", "agent", "admin"] | None = None,
          q: str | None = Query(None, max_length=100)) -> Page[dict]:
    stmt = select(User).join(Role)
    if role:
        stmt = stmt.where(Role.name == role)
    if q:
        stmt = stmt.where(or_(User.full_name.ilike(f"%{q}%"), User.email.ilike(f"%{q}%")))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(User.id).offset(pg.offset).limit(pg.page_size)).all()
    return Page.build([UserOut.from_user(u).model_dump(mode="json") for u in rows], total, pg.page, pg.page_size)


class StaffCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=120)
    password: str
    role: Literal["agent", "admin"] = "agent"

    @field_validator("password")
    @classmethod
    def check_password(cls, v: str) -> str:
        return _password_policy(v)


@router.post("/users", status_code=201, summary="Create a support agent or administrator (admin)")
def create_staff(body: StaffCreate, user: InteractiveAdmin, db: DB) -> dict:
    u = auth_service.create_user(db, email=body.email, password=body.password, full_name=body.full_name, role=body.role)
    db.commit()
    audit(db, "user.create", actor_id=user.id, actor_role=user.role_name, resource_type="user", resource_id=u.id,
          details={"role": body.role})
    return UserOut.from_user(u).model_dump(mode="json")


class UserPatch(BaseModel):
    role: Literal["customer", "agent", "admin"] | None = None
    is_active: bool | None = None
    confirm: bool = False


@router.patch("/users/{user_id}", summary="Change role or activation (admin, requires confirm=true)")
def patch_user(user_id: int, body: UserPatch, user: InteractiveAdmin, db: DB) -> dict:
    target = db.get(User, user_id)
    if target is None:
        raise NotFoundError("User not found.")
    if not body.confirm:
        raise AppError("Role and activation changes require confirm=true.", code="confirmation_required")
    if target.id == user.id:
        raise ForbiddenError("You cannot change your own role or deactivate yourself.")
    before = {"role": target.role_name, "is_active": target.is_active}
    if body.role and body.role != target.role_name:
        if body.role == "customer" or target.role_name == "customer":
            raise AppError("Customer accounts cannot be converted to or from staff roles; create a staff account instead.")
        target.role_id = auth_service.get_role(db, body.role).id
    if body.is_active is not None:
        target.is_active = body.is_active
        if not body.is_active:
            auth_service.revoke_all_for_user(db, target.id)
    db.commit()
    db.refresh(target)
    audit(db, "user.update", actor_id=user.id, actor_role=user.role_name, resource_type="user", resource_id=target.id,
          details={"before": before, "after": {"role": target.role_name, "is_active": target.is_active}})
    return UserOut.from_user(target).model_dump(mode="json")


# --- API keys ---------------------------------------------------------------------------------------
class ApiKeyCreate(BaseModel):
    name: str = Field(min_length=2, max_length=100, description="What the key is for, e.g. 'CRM integration'")
    user_id: int | None = Field(None, description="Account the key acts as (defaults to you). The key inherits its role.")
    access: Literal["read", "read_write"] = Field("read", description="read = GET only; read_write = all methods")
    expires_in_days: int | None = Field(90, ge=1, le=730, description="null = never expires")


@router.get("/api-keys", response_model=Page[dict], summary="List API keys (secrets are never returned)")
def list_api_keys(user: InteractiveAdmin, db: DB, pg: Pagination,
                  status: Literal["active", "revoked", "all"] = "all") -> Page[dict]:
    stmt = select(ApiKey)
    if status == "active":
        stmt = stmt.where(ApiKey.revoked_at.is_(None))
    elif status == "revoked":
        stmt = stmt.where(ApiKey.revoked_at.isnot(None))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(ApiKey.id.desc()).offset(pg.offset).limit(pg.page_size)).unique().all()
    return Page.build([api_key_service.to_dict(k) for k in rows], total, pg.page, pg.page_size)


@router.post("/api-keys", status_code=201, summary="Create an API key (the full key is returned only once)")
def create_api_key(body: ApiKeyCreate, user: InteractiveAdmin, db: DB) -> dict:
    owner = db.get(User, body.user_id) if body.user_id else user
    if owner is None:
        raise NotFoundError("User not found.")
    scopes = ["read", "write"] if body.access == "read_write" else ["read"]
    key, raw = api_key_service.create_key(db, name=body.name, owner=owner, created_by=user, scopes=scopes,
                                          expires_in_days=body.expires_in_days)
    return {**api_key_service.to_dict(key), "key": raw,
            "warning": "Copy this key now. It is stored hashed and will never be shown again."}


@router.delete("/api-keys/{key_id}", summary="Revoke an API key (requires confirm=true)")
def revoke_api_key(key_id: int, user: InteractiveAdmin, db: DB, confirm: bool = Query(False)) -> dict:
    key = db.get(ApiKey, key_id)
    if key is None:
        raise NotFoundError("API key not found.")
    if not confirm:
        raise AppError("Add ?confirm=true to revoke this key. Integrations using it will stop working immediately.",
                       code="confirmation_required")
    return api_key_service.to_dict(api_key_service.revoke(db, key, user))


# --- Password reset links (no mail server needed) -----------------------------------------------------
@router.post("/users/{user_id}/reset-link", summary="Create a one-time password reset link for a user (admin)")
def create_reset_link(user_id: int, user: InteractiveAdmin, db: DB) -> dict:
    target = db.get(User, user_id)
    if target is None:
        raise NotFoundError("User not found.")
    if not target.is_active:
        raise AppError("Activate the account before creating a reset link.", code="account_disabled")
    raw, expires = auth_service.create_reset_token(db, target, created_by=user)
    return {"reset_url": auth_service.reset_url(raw), "expires_at": expires.isoformat(),
            "note": "Share this link privately. It works once and expires soon."}


# --- AI connection test -------------------------------------------------------------------------------
@router.post("/ai/test", summary="Test the local AI: health, a tiny generation and an embedding")
async def test_ai(user: StaffUser, db: DB) -> dict:
    import time

    llm = get_llm()
    health = await llm.health()
    model = settings_service.get(db, "ai.model")
    result: dict = {"model": model, "embedding_model": health.get("embedding_model"), "server": health}
    t0 = time.perf_counter()
    try:
        sample = await llm.chat([{"role": "system", "content": "Reply with exactly: OK"},
                                 {"role": "user", "content": "Connection test"}],
                                model=model, temperature=0.0, max_tokens=8)
        result["chat"] = {"ok": True, "ms": int((time.perf_counter() - t0) * 1000), "sample": sample.strip()[:60]}
    except LLMUnavailableError as exc:
        result["chat"] = {"ok": False, "ms": int((time.perf_counter() - t0) * 1000), "error": str(exc)[:300]}
    t1 = time.perf_counter()
    try:
        vec = (await llm.embed(["search_query: connection test"]))[0]
        result["embeddings"] = {"ok": True, "ms": int((time.perf_counter() - t1) * 1000), "dimensions": len(vec)}
    except LLMUnavailableError as exc:
        result["embeddings"] = {"ok": False, "ms": int((time.perf_counter() - t1) * 1000), "error": str(exc)[:300]}
    result["ok"] = bool(result["chat"]["ok"] and result["embeddings"]["ok"])
    audit(db, "ai.connection_test", actor_id=user.id, actor_role=user.role_name, status="success" if result["ok"] else "failure",
          details={"chat_ms": result["chat"]["ms"], "embed_ms": result["embeddings"]["ms"]})
    return result
