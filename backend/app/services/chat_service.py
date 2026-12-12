"""Chat orchestration: persistence around the LangGraph run + Server-Sent Events streaming.

Flow: authenticated user → validate input → store user message → run graph
(memory, classification, routing, tools/RAG, generation, validation) → store
assistant message + agent metadata → update conversation → stream events.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from collections.abc import AsyncIterator

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, select

from app.agents.graph import build_graph
from app.agents.llm import get_llm
from app.core.config import get_settings
from app.core.errors import AppError, NotFoundError, ServiceUnavailableError
from app.core.security import utcnow
from app.database.session import SessionLocal
from app.models import Attachment, Conversation, Message, User
from app.services import conversation_service as convs
from app.services import settings_service
from app.utils.security_text import clean_user_input, redact_sensitive

log = logging.getLogger("app.chat")
FALLBACK_ERROR = ("Sorry — something went wrong while I was working on that. Your message is saved. You can try again, "
                  "or ask for a human agent.")

STOPPED_TEXT = "_Response stopped. Ask again whenever you're ready._"
_chat_sems: dict[int, asyncio.Semaphore] = {}
# conversation_id -> running AI task, so "Stop generation" can cancel it server-side.
_running: dict[int, asyncio.Task] = {}


def cancel_generation(conversation_id: int) -> bool:
    task = _running.get(conversation_id)
    if task is not None and not task.done():
        task.cancel()
        return True
    return False


async def _run_cancellable(prep: dict, emit) -> tuple[dict, int]:
    """Run the agent graph as a registered task; a user stop returns a 'stopped' reply instead of raising."""
    cid = prep["conversation_id"]
    run_task = asyncio.create_task(_run(prep, emit))
    _running[cid] = run_task
    try:
        return await run_task
    except asyncio.CancelledError:
        current = asyncio.current_task()
        if current is not None and current.cancelling():
            raise  # the request itself is being cancelled, not a user stop
        await emit({"type": "replace", "text": STOPPED_TEXT})
        # Partial model output is discarded on purpose: it has not passed the validation agent.
        return {"response": STOPPED_TEXT, "agent": "system", "stopped": True, "actions": [],
                "validation": {"passed": True, "action": "none", "violations": []}}, 0
    finally:
        if _running.get(cid) is run_task:
            _running.pop(cid, None)


def _chat_semaphore() -> asyncio.Semaphore:
    loop_id = id(asyncio.get_running_loop())
    if loop_id not in _chat_sems:
        _chat_sems[loop_id] = asyncio.Semaphore(max(1, get_settings().chat_max_concurrency))
    return _chat_sems[loop_id]


class ChatRequest(BaseModel):
    message: str = Field("", max_length=4000)
    conversation_id: int | None = None
    attachment_ids: list[int] = Field(default_factory=list, max_length=3)
    regenerate: bool = False

    @field_validator("message")
    @classmethod
    def strip(cls, v: str) -> str:
        return v.strip()


def _prepare(user_id: int, req: ChatRequest) -> dict:
    """Synchronous DB work before the graph runs (runs in a worker thread)."""
    db = SessionLocal()
    try:
        user = db.get(User, user_id)
        if user is None:
            raise NotFoundError("User not found.")
        if req.conversation_id:
            conv = convs.get_conversation_for_user(db, req.conversation_id, user)
            if conv.user_id != user.id:
                raise AppError("Staff reply to customer conversations from the support inbox.", status_code=403,
                               code="forbidden")
        else:
            if req.regenerate:
                raise AppError("conversation_id is required to regenerate a response.")
            conv = Conversation(user_id=user.id, title="New conversation")
            db.add(conv)
            db.flush()

        if req.regenerate:
            last_user = db.scalar(select(Message).where(Message.conversation_id == conv.id, Message.role == "user")
                                  .order_by(Message.id.desc()))
            if last_user is None:
                raise AppError("Nothing to regenerate yet.")
            removed = db.execute(delete(Message).where(Message.conversation_id == conv.id, Message.id > last_user.id,
                                                       Message.role == "assistant"))
            conv.message_count = max(0, conv.message_count - (removed.rowcount or 0))
            user_msg = last_user
        else:
            text = redact_sensitive(clean_user_input(req.message))
            if not text and not req.attachment_ids:
                raise AppError("Message cannot be empty.", code="empty_message")
            atts = []
            if req.attachment_ids:
                atts = list(db.scalars(select(Attachment).where(Attachment.id.in_(req.attachment_ids),
                                                                Attachment.user_id == user.id,
                                                                Attachment.message_id.is_(None))))
                if len(atts) != len(set(req.attachment_ids)):
                    raise AppError("One or more attachments are invalid.", code="invalid_attachment")
            if not text:
                text = "I've attached a file: " + ", ".join(a.filename for a in atts)
            user_msg = Message(conversation_id=conv.id, role="user", content=text, sender_user_id=user.id)
            db.add(user_msg)
            db.flush()
            for a in atts:
                a.message_id = user_msg.id
            if conv.message_count == 0 or conv.title == "New conversation":
                conv.title = convs.title_from(text)
            conv.message_count += 1
            conv.last_message_at = utcnow()
        db.commit()
        settings = settings_service.get_all(db)
        return {
            "conversation_id": conv.id, "user_message_id": user_msg.id, "message": user_msg.content,
            "conversation_status": conv.status, "settings": settings,
            "user": {"id": user.id, "role": user.role_name, "name": user.full_name, "email": user.email,
                     "customer_id": user.customer.id if user.customer else None},
        }
    finally:
        db.close()


def _persist(prep: dict, final: dict, latency_ms: int) -> dict:
    db = SessionLocal()
    try:
        conv = db.get(Conversation, prep["conversation_id"])
        meta = {"validation": final.get("validation"), "llm_used": final.get("llm_used", False),
                "degraded": final.get("degraded", False), "intent_confidence": final.get("intent_confidence"),
                "intent_source": final.get("intent_source"), "trace": final.get("trace", [])[-14:],
                "request_id": final.get("request_id"), "stopped": final.get("stopped", False)}
        if final.get("ticket"):
            meta["ticket_number"] = final["ticket"].get("ticket_number")
        msg = Message(conversation_id=conv.id, role="assistant", content=final.get("response") or FALLBACK_ERROR,
                      agent_name=final.get("agent"), intent=final.get("intent"), sentiment=final.get("sentiment"),
                      latency_ms=latency_ms, citations=final.get("citations") or [], actions=final.get("actions") or [],
                      meta=meta)
        db.add(msg)
        user_msg = db.get(Message, prep["user_message_id"])
        if user_msg is not None:
            user_msg.intent, user_msg.sentiment = final.get("intent"), final.get("sentiment")
        conv.message_count += 1
        conv.last_message_at = utcnow()
        conv.last_intent = final.get("intent")
        conv.last_sentiment = final.get("sentiment")
        if conv.status == "resolved":
            conv.status = "active"
        db.commit()
        db.refresh(msg)
        return {"message": convs.message_to_dict(msg), "conversation": convs.conversation_to_dict(conv)}
    finally:
        db.close()


async def _run(prep: dict, emit) -> tuple[dict, int]:
    llm_health = await get_llm().health()
    u = prep["user"]
    state = {
        "user_id": u["id"], "role": u["role"], "customer_id": u["customer_id"], "user_name": u["name"],
        "user_email": u["email"], "conversation_id": prep["conversation_id"], "current_message_id": prep["user_message_id"],
        "request_id": uuid.uuid4().hex[:16], "message": prep["message"], "settings": prep["settings"],
        "llm_available": bool(llm_health.get("available") and llm_health.get("model_available")),
        "hops": 0, "visited": [], "trace": [], "actions": [],
    }
    started = time.perf_counter()
    config = {"configurable": {"emit": emit}, "recursion_limit": 30}
    final = await asyncio.wait_for(build_graph().ainvoke(state, config=config),
                                   timeout=get_settings().agent_timeout_seconds)
    final["request_id"] = state["request_id"]
    return final, int((time.perf_counter() - started) * 1000)


async def _acquire() -> asyncio.Semaphore:
    sem = _chat_semaphore()
    try:
        await asyncio.wait_for(sem.acquire(), timeout=30)
    except TimeoutError as exc:
        raise ServiceUnavailableError("The assistant is busy right now. Please try again in a moment.",
                                      code="assistant_busy") from exc
    return sem


async def respond(user_id: int, req: ChatRequest) -> dict:
    """Non-streaming variant (POST /chat/messages)."""
    prep = await asyncio.to_thread(_prepare, user_id, req)
    sem = await _acquire()
    try:
        async def _noop(_event):
            return None

        try:
            final, latency = await _run_cancellable(prep, _noop)
        except Exception:  # noqa: BLE001
            log.exception("chat run failed")
            final, latency = {"response": FALLBACK_ERROR, "agent": "system", "actions": [
                {"type": "request_human", "label": "Talk to a human agent"}]}, 0
        result = await asyncio.to_thread(_persist, prep, final, latency)
    finally:
        sem.release()
    asyncio.create_task(convs.refresh_summary(prep["conversation_id"]))
    result["user_message_id"] = prep["user_message_id"]
    return result


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


async def stream(user_id: int, req: ChatRequest) -> AsyncIterator[str]:
    """SSE stream. The graph runs in its own task, so a client disconnect never loses the reply."""
    prep = await asyncio.to_thread(_prepare, user_id, req)
    queue: asyncio.Queue = asyncio.Queue()

    async def emit(event: dict) -> None:
        await queue.put(event)

    async def worker() -> None:
        sem = None
        try:
            sem = await _acquire()
            try:
                final, latency = await _run_cancellable(prep, emit)
            except Exception as exc:  # noqa: BLE001
                log.exception("chat stream run failed")
                await queue.put({"type": "replace", "text": FALLBACK_ERROR})
                final, latency = {"response": FALLBACK_ERROR, "agent": "system", "validation": {"error": type(exc).__name__},
                                  "actions": [{"type": "request_human", "label": "Talk to a human agent"}]}, 0
            result = await asyncio.to_thread(_persist, prep, final, latency)
            await queue.put({"type": "done", **result})
        except Exception as exc:  # noqa: BLE001
            await queue.put({"type": "error", "message": getattr(exc, "message", "Unexpected error")})
        finally:
            if sem is not None:
                sem.release()
            await queue.put(None)
            asyncio.create_task(convs.refresh_summary(prep["conversation_id"]))

    task = asyncio.create_task(worker())
    yield _sse("meta", {"conversation_id": prep["conversation_id"], "user_message_id": prep["user_message_id"],
                        "conversation_status": prep["conversation_status"]})
    try:
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), timeout=15)
            except TimeoutError:
                yield ": keep-alive\n\n"
                continue
            if event is None:
                break
            etype = event.pop("type")
            yield _sse(etype, event)
    finally:
        if not task.done():
            # Client went away: let the worker finish and persist in the background.
            task.add_done_callback(lambda t: t.exception() if not t.cancelled() else None)
