"""Audit logging and AI agent step logging (always redacted)."""
from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.orm import Session

from app.database.session import SessionLocal
from app.models import AIAgentLog, AuditLog
from app.utils.security_text import redact_for_logs

log = logging.getLogger("app.audit")


def audit(
    db: Session | None,
    action: str,
    *,
    actor_id: int | None = None,
    actor_role: str | None = None,
    resource_type: str | None = None,
    resource_id: Any = None,
    status: str = "success",
    details: dict | None = None,
    ip: str | None = None,
    user_agent: str | None = None,
    request_id: str | None = None,
    commit: bool = True,
) -> None:
    """Write an audit record. Uses its own session if ``db`` is None so failures never break callers."""
    own = db is None
    session = db or SessionLocal()
    try:
        session.add(AuditLog(
            actor_id=actor_id, actor_role=actor_role, action=action, resource_type=resource_type,
            resource_id=str(resource_id) if resource_id is not None else None, status=status,
            details=redact_for_logs(details or {}), ip_address=ip, user_agent=(user_agent or "")[:255] or None,
            request_id=request_id,
        ))
        if commit or own:
            session.commit()
    except Exception:  # pragma: no cover - logging must never take the request down
        log.exception("failed to write audit log for %s", action)
        session.rollback()
    finally:
        if own:
            session.close()


def agent_log(
    *,
    agent_name: str,
    step: str,
    request_id: str | None = None,
    conversation_id: int | None = None,
    user_id: int | None = None,
    tool_name: str | None = None,
    intent: str | None = None,
    status: str = "success",
    latency_ms: int | None = None,
    input_summary: dict | None = None,
    output_summary: dict | None = None,
    error: str | None = None,
) -> None:
    session = SessionLocal()
    try:
        session.add(AIAgentLog(
            agent_name=agent_name, step=step, request_id=request_id, conversation_id=conversation_id,
            user_id=user_id, tool_name=tool_name, intent=intent, status=status, latency_ms=latency_ms,
            input_summary=redact_for_logs(input_summary or {}), output_summary=redact_for_logs(output_summary or {}),
            error=(error or None) and str(error)[:1000],
        ))
        session.commit()
    except Exception:  # pragma: no cover
        log.exception("failed to write agent log")
        session.rollback()
    finally:
        session.close()
