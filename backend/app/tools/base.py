"""Secure tool registry for the AI agents.

Every tool has: a typed Pydantic input schema, an authentication check (a
``ToolContext`` derived from the verified JWT, never from model output), a
role-based authorization check, input validation, a timeout, structured output,
exception handling and audit/agent logging.

The language model never chooses user ids and never gets SQL, shell or
filesystem access: agents call tools with arguments taken from deterministic
parsing of the customer's message, and data scope always comes from the context.
"""
from __future__ import annotations

import asyncio
import inspect
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ValidationError

from app.core.config import get_settings
from app.core.errors import AppError, ForbiddenError, NotFoundError
from app.database.session import SessionLocal
from app.services.audit import agent_log, audit

log = logging.getLogger("app.tools")
ALL_ROLES = ("customer", "agent", "admin")
STAFF = ("agent", "admin")


@dataclass(frozen=True)
class ToolContext:
    user_id: int
    role: str
    customer_id: int | None = None
    conversation_id: int | None = None
    request_id: str | None = None
    agent_name: str = "system"

    @property
    def is_staff(self) -> bool:
        return self.role in STAFF


@dataclass
class ToolResult:
    ok: bool
    data: Any = None
    error: str | None = None
    code: str | None = None
    tool: str = ""
    latency_ms: int = 0

    def as_dict(self) -> dict:
        return {"ok": self.ok, "data": self.data, "error": self.error, "code": self.code, "tool": self.tool}


@dataclass
class ToolSpec:
    name: str
    description: str
    input_model: type[BaseModel]
    fn: Callable
    roles: tuple[str, ...] = ALL_ROLES
    mutating: bool = False
    timeout: float | None = None
    extra: dict = field(default_factory=dict)


REGISTRY: dict[str, ToolSpec] = {}


def tool(name: str, input_model: type[BaseModel], *, roles: tuple[str, ...] = ALL_ROLES, mutating: bool = False,
         timeout: float | None = None, description: str = ""):
    def deco(fn: Callable) -> Callable:
        REGISTRY[name] = ToolSpec(name=name, description=description or (fn.__doc__ or "").strip(),
                                  input_model=input_model, fn=fn, roles=roles, mutating=mutating, timeout=timeout)
        return fn

    return deco


def _summarize(data: Any) -> Any:
    if isinstance(data, dict):
        return {k: (v if not isinstance(v, (list, dict)) else f"<{type(v).__name__}:{len(v)}>") for k, v in list(data.items())[:15]}
    if isinstance(data, list):
        return {"items": len(data)}
    return data


def _run_sync(spec: ToolSpec, ctx: ToolContext, inp: BaseModel) -> Any:
    db = SessionLocal()
    try:
        return spec.fn(db, ctx, inp)
    finally:
        db.close()


async def invoke_tool(name: str, ctx: ToolContext | None, payload: dict | None = None) -> ToolResult:
    start = time.perf_counter()
    spec = REGISTRY.get(name)

    def finish(result: ToolResult, status: str) -> ToolResult:
        result.tool = name
        result.latency_ms = int((time.perf_counter() - start) * 1000)
        agent_log(agent_name=ctx.agent_name if ctx else "unknown", step="tool_call", tool_name=name,
                  request_id=ctx.request_id if ctx else None, conversation_id=ctx.conversation_id if ctx else None,
                  user_id=ctx.user_id if ctx else None, status=status, latency_ms=result.latency_ms,
                  input_summary=payload or {}, output_summary=_summarize(result.data) if result.ok else {"code": result.code},
                  error=result.error if not result.ok else None)
        if status == "denied" or (spec and spec.mutating and result.ok):
            audit(None, f"tool.{name}", actor_id=ctx.user_id if ctx else None, actor_role=ctx.role if ctx else None,
                  resource_type="tool", resource_id=name, status="success" if result.ok else "denied",
                  details={"input": payload or {}, "code": result.code}, request_id=ctx.request_id if ctx else None)
        return result

    if spec is None:
        return finish(ToolResult(False, error=f"Unknown tool '{name}'", code="unknown_tool"), "denied")
    if ctx is None or not ctx.user_id:
        return finish(ToolResult(False, error="Authentication required", code="unauthenticated"), "denied")
    if ctx.role not in spec.roles:
        return finish(ToolResult(False, error="Not permitted for this role", code="forbidden"), "denied")
    try:
        inp = spec.input_model.model_validate(payload or {})
    except ValidationError as exc:
        msg = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()[:5])
        return finish(ToolResult(False, error=f"Invalid input: {msg}", code="invalid_input"), "error")

    timeout = spec.timeout or get_settings().tool_timeout_seconds
    try:
        if inspect.iscoroutinefunction(spec.fn):
            data = await asyncio.wait_for(spec.fn(ctx, inp), timeout=timeout)
        else:
            data = await asyncio.wait_for(asyncio.to_thread(_run_sync, spec, ctx, inp), timeout=timeout)
        return finish(ToolResult(True, data=data), "success")
    except TimeoutError:
        return finish(ToolResult(False, error=f"Tool timed out after {timeout:.0f}s", code="timeout"), "error")
    except ForbiddenError as exc:
        return finish(ToolResult(False, error=exc.message, code="forbidden"), "denied")
    except NotFoundError as exc:
        return finish(ToolResult(False, error=exc.message, code="not_found"), "error")
    except AppError as exc:
        return finish(ToolResult(False, error=exc.message, code=exc.code, data=exc.details), "error")
    except Exception as exc:  # noqa: BLE001
        log.exception("tool %s crashed", name)
        return finish(ToolResult(False, error="Internal tool error", code="internal_error"), "error")


def list_tools() -> list[dict]:
    return [{"name": s.name, "description": s.description, "roles": list(s.roles), "mutating": s.mutating,
             "input_schema": s.input_model.model_json_schema()} for s in REGISTRY.values()]
