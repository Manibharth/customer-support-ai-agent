"""Run Alembic migrations programmatically (used at startup, by seed.py and by tests)."""
from __future__ import annotations

from alembic import command
from alembic.config import Config

from app.core.config import BACKEND_DIR, get_settings


def alembic_config(database_url: str | None = None) -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    cfg.attributes["database_url"] = database_url or get_settings().database_url
    cfg.attributes["configure_logger"] = False
    return cfg


def upgrade_db(database_url: str | None = None) -> None:
    get_settings().ensure_dirs()
    command.upgrade(alembic_config(database_url), "head")
