"""Conversation memory: isolation, context windows and rolling summaries."""
from __future__ import annotations

import logging
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.llm import LLMUnavailableError, get_llm
from app.core.errors import NotFoundError
from app.database.session import SessionLocal
from app.models import Conversation, Message, User

log = logging.getLogger("app.memory")
SUMMARY_EVERY = 10


def get_conversation_for_user(db: Session, conversation_id: int, user: User) -> Conversation:
    conv = db.get(Conversation, conversation_id)
    # Customers can only ever see their own conversations; a foreign id is reported as "not found".
    if conv is None or (user.role_name == "customer" and conv.user_id != user.id):
        raise NotFoundError("Conversation not found.")
    return conv


def recent_messages(db: Session, conversation_id: int, limit: int, before_id: int | None = None) -> list[Message]:
    stmt = select(Message).where(Message.conversation_id == conversation_id)
    if before_id is not None:
        stmt = stmt.where(Message.id < before_id)
    rows = db.scalars(stmt.order_by(Message.id.desc()).limit(limit)).all()
    return list(reversed(rows))


def context_window(db: Session, conversation: Conversation, limit: int, before_id: int | None = None) -> list[dict]:
    """Only the last ``limit`` turns (trimmed) — never the whole history — are sent to the model."""
    out = []
    for m in recent_messages(db, conversation.id, limit, before_id):
        if m.role not in ("user", "assistant", "agent"):
            continue
        content = m.content if len(m.content) <= 1200 else m.content[:1200] + " …"
        out.append({"role": "assistant" if m.role in ("assistant", "agent") else "user", "content": content})
    return out


def extractive_summary(messages: list[Message], max_chars: int = 700) -> str:
    user_lines = [re.sub(r"\s+", " ", m.content).strip() for m in messages if m.role == "user"]
    intents = [m.intent for m in messages if m.intent]
    parts = []
    if intents:
        parts.append("Topics: " + ", ".join(dict.fromkeys(intents)) + ".")
    if user_lines:
        parts.append("Customer said: " + " | ".join(line[:160] for line in user_lines[-4:]))
    return " ".join(parts)[:max_chars] or "No customer messages yet."


def title_from(text: str) -> str:
    t = re.sub(r"\s+", " ", text).strip()
    return (t[:60] + "…") if len(t) > 60 else (t or "New conversation")


async def refresh_summary(conversation_id: int) -> None:
    """Rolling LLM summary (falls back to extractive). Runs in the background every N messages."""
    db = SessionLocal()
    try:
        conv = db.get(Conversation, conversation_id)
        if conv is None or conv.message_count - conv.summary_message_count < SUMMARY_EVERY:
            return
        msgs = recent_messages(db, conv.id, 24)
        transcript = "\n".join(f"{m.role}: {m.content[:400]}" for m in msgs)
        summary = extractive_summary(msgs)
        try:
            summary = (await get_llm().chat([
                {"role": "system", "content": "Summarise this customer-support conversation in at most 4 short "
                                              "sentences. Keep order/ticket numbers exactly. No new facts."},
                {"role": "user", "content": (conv.summary or "") + "\n" + transcript},
            ], temperature=0.1, max_tokens=180)).strip() or summary
        except LLMUnavailableError:
            pass
        conv.summary = summary[:2000]
        conv.summary_message_count = conv.message_count
        db.commit()
    except Exception:  # noqa: BLE001
        log.exception("summary refresh failed")
    finally:
        db.close()


def message_to_dict(m: Message) -> dict:
    return {
        "id": m.id, "conversation_id": m.conversation_id, "role": m.role, "content": m.content,
        "agent_name": m.agent_name, "intent": m.intent, "sentiment": m.sentiment, "latency_ms": m.latency_ms,
        "citations": m.citations or [], "actions": m.actions or [],
        "meta": {k: v for k, v in (m.meta or {}).items() if k in ("validation", "trace", "llm_used", "sender_name",
                                                                   "degraded", "ticket_number", "stopped")},
        "attachments": [{"id": a.id, "filename": a.filename, "content_type": a.content_type, "size_bytes": a.size_bytes}
                        for a in m.attachments],
        "created_at": m.created_at.isoformat() if m.created_at else None,
    }


def conversation_to_dict(c: Conversation, *, owner: User | None = None) -> dict:
    d = {
        "id": c.id, "title": c.title, "status": c.status, "summary": c.summary, "message_count": c.message_count,
        "last_intent": c.last_intent, "last_sentiment": c.last_sentiment, "human_requested": c.human_requested,
        "assigned_agent_id": c.assigned_agent_id,
        "last_message_at": c.last_message_at.isoformat() if c.last_message_at else None,
        "created_at": c.created_at.isoformat() if c.created_at else None, "is_demo": c.is_demo,
    }
    if owner is not None:
        d["customer"] = {"id": owner.id, "full_name": owner.full_name, "email": owner.email}
    return d
