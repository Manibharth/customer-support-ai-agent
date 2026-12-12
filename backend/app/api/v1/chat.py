"""Chat (sync + SSE streaming), conversations, attachments, feedback and human hand-off."""
from __future__ import annotations

import hashlib
import json
import re
import uuid
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, File, Query, Request, UploadFile
from fastapi.responses import FileResponse, Response, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, or_, select

from app.api.deps import DB, CurrentUser, Pagination, is_staff
from app.core.config import get_settings
from app.core.errors import AppError, ForbiddenError, NotFoundError
from app.core.security import utcnow
from app.models import Attachment, Conversation, Message, User
from app.schemas.common import Page
from app.services import chat_service
from app.services import conversation_service as convs
from app.services.audit import audit
from app.services.notifications import notify
from app.tools import ToolContext, invoke_tool

router = APIRouter(tags=["Chat & Conversations"])

ATTACHMENT_TYPES = {
    "png": ("image/png", b"\x89PNG"), "jpg": ("image/jpeg", b"\xff\xd8\xff"), "jpeg": ("image/jpeg", b"\xff\xd8\xff"),
    "webp": ("image/webp", b"RIFF"), "pdf": ("application/pdf", b"%PDF"), "txt": ("text/plain", None),
}


def _ctx(user: User, request: Request, conversation_id: int | None = None) -> ToolContext:
    return ToolContext(user_id=user.id, role=user.role_name, customer_id=user.customer.id if user.customer else None,
                       conversation_id=conversation_id, request_id=getattr(request.state, "request_id", None),
                       agent_name="api")


@router.post("/chat/messages", summary="Send a message and wait for the full AI response")
async def send_message(body: chat_service.ChatRequest, user: CurrentUser) -> dict:
    return await chat_service.respond(user.id, body)


@router.post("/chat/stream", summary="Send a message and stream the AI response (Server-Sent Events)",
             response_description="text/event-stream with events: meta, status, token, replace, done, error")
async def stream_message(body: chat_service.ChatRequest, user: CurrentUser) -> StreamingResponse:
    gen = chat_service.stream(user.id, body)
    first = await gen.__anext__()  # surfaces validation errors (404/422) before the stream starts
    async def body_iter():
        yield first
        async for chunk in gen:
            yield chunk

    return StreamingResponse(body_iter(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/chat/attachments", status_code=201, summary="Upload a chat attachment (PNG, JPG, WEBP, PDF, TXT)")
async def upload_attachment(user: CurrentUser, db: DB, file: UploadFile = File(...)) -> dict:
    s = get_settings()
    name = Path(file.filename or "file").name[:200]
    ext = Path(name).suffix.lower().lstrip(".")
    if ext not in ATTACHMENT_TYPES:
        raise AppError("Unsupported attachment type. Allowed: PNG, JPG, WEBP, PDF, TXT.", code="unsupported_type")
    data = await file.read(s.max_attachment_mb * 1024 * 1024 + 1)
    if len(data) > s.max_attachment_mb * 1024 * 1024:
        raise AppError(f"Attachment exceeds {s.max_attachment_mb} MB.", status_code=413, code="file_too_large")
    if not data:
        raise AppError("Attachment is empty.", code="empty_file")
    ctype, magic = ATTACHMENT_TYPES[ext]
    if magic and not data.startswith(magic):
        raise AppError("File content does not match its extension.", code="invalid_file")
    if ext == "txt" and b"\x00" in data[:2048]:
        raise AppError("Text attachment contains binary data.", code="invalid_file")
    stored = f"att_{uuid.uuid4().hex}.{ext}"
    (s.upload_path / "attachments").mkdir(parents=True, exist_ok=True)
    (s.upload_path / "attachments" / stored).write_bytes(data)
    att = Attachment(user_id=user.id, filename=name, stored_name=stored, content_type=ctype, size_bytes=len(data),
                     sha256=hashlib.sha256(data).hexdigest())
    db.add(att)
    db.commit()
    return {"id": att.id, "filename": att.filename, "content_type": att.content_type, "size_bytes": att.size_bytes}


@router.get("/chat/attachments/{attachment_id}", summary="Download an attachment you can access")
def download_attachment(attachment_id: int, user: CurrentUser, db: DB) -> FileResponse:
    att = db.get(Attachment, attachment_id)
    if att is None:
        raise NotFoundError("Attachment not found.")
    if not is_staff(user) and att.user_id != user.id:
        raise NotFoundError("Attachment not found.")
    path = get_settings().upload_path / "attachments" / att.stored_name
    return FileResponse(path, media_type=att.content_type, filename=att.filename,
                        headers={"Content-Disposition": f'attachment; filename="{att.filename}"'})


class FeedbackBody(BaseModel):
    message_id: int
    helpful: bool | None = None
    rating: int | None = Field(None, ge=1, le=5)
    comment: str | None = Field(None, max_length=1000)


@router.post("/chat/feedback", summary="Rate an AI response (thumbs up/down)")
async def feedback(body: FeedbackBody, request: Request, user: CurrentUser) -> dict:
    r = await invoke_tool("save_customer_feedback", _ctx(user, request), body.model_dump())
    if not r.ok:
        raise AppError(r.error or "Could not save feedback", code=r.code or "feedback_failed",
                       status_code=404 if r.code == "not_found" else 403 if r.code == "forbidden" else 400)
    return r.data


class EscalateBody(BaseModel):
    conversation_id: int
    reason: str = Field("Customer requested human assistance", min_length=3, max_length=500)


@router.post("/chat/escalate", summary="Request a human agent for a conversation")
async def escalate(body: EscalateBody, request: Request, user: CurrentUser, db: DB) -> dict:
    conv = convs.get_conversation_for_user(db, body.conversation_id, user)
    r = await invoke_tool("escalate_to_human", _ctx(user, request, conv.id),
                          {"conversation_id": conv.id, "reason": body.reason, "sentiment": conv.last_sentiment})
    if not r.ok:
        raise AppError(r.error or "Escalation failed", code=r.code or "escalation_failed",
                       status_code=403 if r.code == "forbidden" else 400)
    d = r.data
    text = (f"You're now connected to our human support queue. Ticket **{d['ticket_number']}** (priority {d['priority']}, "
            f"status {d['status'].replace('_', ' ')}) has been created" + (f" and assigned to {d['assigned_to']}" if d.get("assigned_to") else "")
            + ". An agent will reply here in this conversation.")
    db.expire_all()
    conv = db.get(Conversation, conv.id)
    msg = Message(conversation_id=conv.id, role="assistant", content=text, agent_name="escalation", intent="human",
                  actions=[{"type": "link", "label": f"View {d['ticket_number']}", "href": f"/app/tickets/{d['ticket_id']}"}],
                  meta={"ticket_number": d["ticket_number"]})
    db.add(msg)
    conv.message_count += 1
    conv.last_message_at = utcnow()
    db.commit()
    db.refresh(msg)
    return {"escalation": d, "message": convs.message_to_dict(msg)}


@router.get("/conversations", response_model=Page[dict], summary="List your conversations (search with q)")
def list_conversations(user: CurrentUser, db: DB, pg: Pagination, q: str | None = Query(None, max_length=200),
                       status: str | None = None) -> Page[dict]:
    stmt = select(Conversation).where(Conversation.user_id == user.id)
    if status:
        stmt = stmt.where(Conversation.status == status)
    if q:
        like = f"%{q.strip()}%"
        sub = select(Message.conversation_id).where(Message.content.ilike(like))
        stmt = stmt.where(or_(Conversation.title.ilike(like), Conversation.id.in_(sub)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(func.coalesce(Conversation.last_message_at, Conversation.created_at).desc())
                      .offset(pg.offset).limit(pg.page_size)).all()
    return Page.build([convs.conversation_to_dict(c) for c in rows], total, pg.page, pg.page_size)


@router.get("/conversations/{conversation_id}", summary="Conversation with messages")
def get_conversation(conversation_id: int, user: CurrentUser, db: DB) -> dict:
    conv = convs.get_conversation_for_user(db, conversation_id, user)
    owner = db.get(User, conv.user_id)
    d = convs.conversation_to_dict(conv, owner=owner if is_staff(user) else None)
    msgs = db.scalars(select(Message).where(Message.conversation_id == conv.id).order_by(Message.id)).all()
    d["messages"] = [convs.message_to_dict(m) for m in msgs]
    if is_staff(user):
        from app.models import SupportTicket

        d["tickets"] = [{"id": t.id, "ticket_number": t.ticket_number, "status": t.status, "priority": t.priority}
                        for t in db.scalars(select(SupportTicket).where(SupportTicket.conversation_id == conv.id))]
    return d


@router.delete("/conversations/{conversation_id}", status_code=204, summary="Delete one of your conversations")
def delete_conversation(conversation_id: int, user: CurrentUser, db: DB, confirm: bool = Query(False)):
    conv = convs.get_conversation_for_user(db, conversation_id, user)
    if conv.user_id != user.id and user.role_name != "admin":
        raise ForbiddenError("You can only delete your own conversations.")
    if not confirm:
        raise AppError("Add ?confirm=true to permanently delete this conversation.", code="confirmation_required")
    db.delete(conv)
    db.commit()
    audit(db, "conversation.delete", actor_id=user.id, actor_role=user.role_name, resource_type="conversation",
          resource_id=conversation_id)


class AgentReply(BaseModel):
    content: str = Field(min_length=1, max_length=4000)
    close: bool = False


@router.post("/conversations/{conversation_id}/agent-reply", summary="Human agent replies inside a conversation")
def agent_reply(conversation_id: int, body: AgentReply, user: CurrentUser, db: DB) -> dict:
    if not is_staff(user):
        raise ForbiddenError("Only support staff can reply as an agent.")
    conv = db.get(Conversation, conversation_id)
    if conv is None:
        raise NotFoundError("Conversation not found.")
    msg = Message(conversation_id=conv.id, role="agent", content=body.content.strip(), sender_user_id=user.id,
                  agent_name="human", meta={"sender_name": user.full_name})
    db.add(msg)
    conv.message_count += 1
    conv.last_message_at = utcnow()
    conv.assigned_agent_id = conv.assigned_agent_id or user.id
    if body.close:
        conv.status = "resolved"
    notify(db, conv.user_id, "agent_reply", f"{user.full_name} replied to your conversation", body.content[:140],
           f"/app/chat/{conv.id}")
    db.commit()
    db.refresh(msg)
    audit(db, "conversation.agent_reply", actor_id=user.id, actor_role=user.role_name, resource_type="conversation",
          resource_id=conv.id)
    return convs.message_to_dict(msg)


# --- Conversation management: stop, rename, clear, download --------------------------------------
class StopBody(BaseModel):
    conversation_id: int


@router.post("/chat/stop", summary="Stop the AI response that is being generated for a conversation")
def stop_generation(body: StopBody, user: CurrentUser, db: DB) -> dict:
    conv = convs.get_conversation_for_user(db, body.conversation_id, user)
    if conv.user_id != user.id:
        raise ForbiddenError("You can only stop your own conversations.")
    return {"stopped": chat_service.cancel_generation(conv.id)}


class ConversationRename(BaseModel):
    title: str = Field(min_length=1, max_length=200)


def _own_conversation(db, conversation_id: int, user: User) -> Conversation:
    conv = convs.get_conversation_for_user(db, conversation_id, user)
    if conv.user_id != user.id:
        raise ForbiddenError("Only the conversation's owner can change it.")
    return conv


@router.patch("/conversations/{conversation_id}", summary="Rename one of your conversations")
def rename_conversation(conversation_id: int, body: ConversationRename, user: CurrentUser, db: DB) -> dict:
    conv = _own_conversation(db, conversation_id, user)
    title = re.sub(r"\s+", " ", body.title).strip()
    if not title:
        raise AppError("Title cannot be empty.", code="invalid_title")
    conv.title = title[:200]
    db.commit()
    return convs.conversation_to_dict(conv)


@router.delete("/conversations/{conversation_id}/messages", summary="Clear all messages but keep the conversation (confirm=true)")
def clear_conversation(conversation_id: int, user: CurrentUser, db: DB, confirm: bool = Query(False)) -> dict:
    conv = _own_conversation(db, conversation_id, user)
    if not confirm:
        raise AppError("Add ?confirm=true to permanently clear this conversation's messages.", code="confirmation_required")
    chat_service.cancel_generation(conv.id)
    removed = db.execute(delete(Message).where(Message.conversation_id == conv.id)).rowcount or 0
    conv.message_count, conv.summary, conv.summary_message_count = 0, None, 0
    conv.last_intent = conv.last_sentiment = None
    db.commit()
    audit(db, "conversation.clear", actor_id=user.id, actor_role=user.role_name, resource_type="conversation",
          resource_id=conv.id, details={"messages_removed": removed})
    return convs.conversation_to_dict(conv)


@router.get("/conversations/{conversation_id}/export", summary="Download a conversation (Markdown, text or JSON)")
def export_conversation(conversation_id: int, user: CurrentUser, db: DB,
                        format: Literal["md", "txt", "json"] = "md") -> Response:
    conv = convs.get_conversation_for_user(db, conversation_id, user)
    msgs = db.scalars(select(Message).where(Message.conversation_id == conv.id).order_by(Message.id)).all()
    who = {"user": "You" if conv.user_id == user.id else "Customer", "assistant": "Assistant", "agent": "Support agent",
           "system": "System"}
    safe_title = re.sub(r"[^A-Za-z0-9 _-]", "", conv.title).strip().replace(" ", "_")[:60] or f"conversation_{conv.id}"
    if format == "json":
        body = json.dumps({"conversation": convs.conversation_to_dict(conv),
                           "messages": [convs.message_to_dict(m) for m in msgs]}, indent=2, default=str)
        media = "application/json"
    else:
        lines = [f"# {conv.title}" if format == "md" else conv.title,
                 f"Conversation #{conv.id} · exported {utcnow().strftime('%Y-%m-%d %H:%M')} UTC", ""]
        for m in msgs:
            name = (m.meta or {}).get("sender_name") or who.get(m.role, m.role)
            stamp = m.created_at.strftime("%Y-%m-%d %H:%M") if m.created_at else ""
            lines.append(f"**{name}** ({stamp})" if format == "md" else f"[{stamp}] {name}:")
            lines.append(m.content)
            for c in m.citations or []:
                lines.append(f"  - Source: {c.get('title')}")
            lines.append("")
        body = "\n".join(lines)
        media = "text/markdown; charset=utf-8" if format == "md" else "text/plain; charset=utf-8"
    audit(db, "conversation.export", actor_id=user.id, actor_role=user.role_name, resource_type="conversation",
          resource_id=conv.id, details={"format": format})
    return Response(content=body, media_type=media,
                    headers={"Content-Disposition": f'attachment; filename="{safe_title}.{format}"'})
