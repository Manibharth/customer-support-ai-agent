"""FastAPI application factory."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from logging.handlers import RotatingFileHandler

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.agents.llm import get_llm
from app.api.v1 import admin, auth, chat, commerce, knowledge, system, tickets
from app.core.config import get_settings
from app.core.errors import install_error_handlers
from app.database.init_db import upgrade_db
from app.middleware.security import RateLimitMiddleware, RequestContextMiddleware

log = logging.getLogger("app")


def configure_logging() -> None:
    s = get_settings()
    s.ensure_dirs()
    root = logging.getLogger("app")
    if root.handlers:
        return
    root.setLevel(logging.DEBUG if s.debug else logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    fh = RotatingFileHandler(s.log_path / "backend.log", maxBytes=5_000_000, backupCount=3)
    fh.setFormatter(fmt)
    sh = logging.StreamHandler()
    sh.setFormatter(fmt)
    root.addHandler(fh)
    root.addHandler(sh)


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()
    upgrade_db()  # idempotent: applies any pending Alembic migrations
    health = await get_llm().health()
    if health.get("available") and health.get("model_available"):
        log.info("Local AI ready: %s via %s", health.get("model"), health.get("base_url"))
    else:
        log.warning("Local AI unavailable (%s). Non-AI features keep working.", health.get("error"))
    yield


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(
        title="Customer Support AI Agent API",
        version="1.0.0",
        description=(
            "Local, privacy-preserving customer support platform: multi-agent LangGraph orchestration on Ollama "
            "(qwen2.5:3b), hybrid RAG on ChromaDB + SQLite FTS5, tickets, orders/refunds (demo data), analytics.\n\n"
            "**To use the Execute buttons, click _Authorize_ first.** The easiest option is *OAuth2PasswordBearer*: "
            "enter your e-mail as the username plus your password. You can also paste an access token (HTTPBearer) or a "
            "long-lived API key from Admin → API Keys (APIKeyHeader). Without this, protected endpoints return 401."
        ),
        lifespan=lifespan,
        swagger_ui_parameters={"persistAuthorization": True, "tryItOutEnabled": True},
        openapi_tags=[{"name": n} for n in ("Authentication", "Chat & Conversations", "Tickets", "Knowledge Base",
                                            "Orders & Billing", "Administration", "Notifications", "System")],
    )
    install_error_handlers(app)
    app.add_middleware(RateLimitMiddleware)
    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(
        CORSMiddleware, allow_origins=s.cors_origin_list, allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-CSRF-Token", "X-Request-ID", "X-API-Key"],
        expose_headers=["X-Request-ID", "Content-Disposition"],
    )
    for r in (auth.router, chat.router, tickets.router, knowledge.router, commerce.router, admin.router, system.router):
        app.include_router(r, prefix=s.api_prefix)

    @app.get("/", include_in_schema=False)
    def root() -> dict:
        return {"service": s.app_name, "docs": "/docs", "api": s.api_prefix}

    return app


app = create_app()
