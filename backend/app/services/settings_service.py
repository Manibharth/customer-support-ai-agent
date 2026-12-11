"""Runtime-editable system settings stored in the ``system_settings`` table.

Defaults live here; the DB only stores overrides. Values are validated by type on
update so an administrator cannot break the agent pipeline with a typo.
"""
from __future__ import annotations

import threading
import time
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models import SystemSetting

AGENT_NAMES = ["supervisor", "faq", "order", "billing", "refund", "technical", "sentiment", "ticket",
               "escalation", "validation", "general"]

# key: (default, category, description, constraints)
DEFAULTS: dict[str, tuple[Any, str, str, dict]] = {
    "app.company_name": ("Lumora Electronics (Demo)", "general", "Company name shown to customers.", {}),
    "app.support_email": ("support@example.com", "general", "Public support e-mail address.", {}),
    "app.brand_palette": ("dark-tech-violet", "general",
                          "Website colour palette (from the Premium Website Colour Combos guide).",
                          {"choices": ['midnight-gold', 'ivory-espresso', 'monochrome-noir', 'navy-champagne', 'emerald-brass', 'sage-sand', 'blush-charcoal', 'dark-tech-violet', 'burgundy-cream', 'slate-terracotta']}),
    "app.demo_orders_on_signup": (True, "general", "Generate clearly labelled demo orders for new customers.", {}),
    "ai.model": ("qwen2.5:3b", "model", "Ollama chat model used for responses.", {}),
    "ai.temperature": (0.2, "model", "Sampling temperature (0-1).", {"min": 0.0, "max": 1.0}),
    "ai.max_tokens": (450, "model", "Maximum tokens generated per response.", {"min": 64, "max": 2048}),
    "ai.context_messages": (6, "model", "Recent messages sent to the model as context.", {"min": 2, "max": 20}),
    "ai.llm_intent_fallback": (True, "model", "Use the LLM for intent classification when rules are unsure.", {}),
    "ai.system_persona": (
        "You are a friendly, concise and professional customer support assistant.",
        "model", "Persona line prepended to the system prompt.", {"max_len": 400},
    ),
    "rag.chunk_size_tokens": (700, "rag", "Approximate chunk size in tokens.", {"min": 200, "max": 1500}),
    "rag.chunk_overlap_tokens": (100, "rag", "Approximate chunk overlap in tokens.", {"min": 0, "max": 400}),
    "rag.top_k": (4, "rag", "Number of chunks retrieved per query.", {"min": 1, "max": 8}),
    "rag.relevance_threshold": (0.6, "rag", "Minimum cosine similarity for a semantic hit.", {"min": 0.0, "max": 1.0}),
    "rag.hybrid_search": (True, "rag", "Combine semantic search with FTS5 keyword search.", {}),
    "agents.enabled": ({name: True for name in AGENT_NAMES}, "agents", "Enable/disable individual agents.", {}),
    "agents.max_iterations": (3, "agents", "Maximum supervisor routing hops per message.", {"min": 1, "max": 6}),
    "agents.escalate_on_repeated_frustration": (
        True, "agents", "Offer a human when the customer is frustrated twice in a row (never automatic on sentiment alone).", {}),
    "refund.window_days": (30, "refund", "Days after delivery during which refunds are eligible.", {"min": 1, "max": 365}),
    "refund.max_auto_eligible_amount": (500.0, "refund", "Above this amount a refund needs senior review.", {"min": 0, "max": 100000}),
    "tickets.default_priority": ("medium", "tickets", "Default ticket priority.", {"choices": ["low", "medium", "high", "urgent"]}),
}

_cache: dict[str, Any] = {}
_cache_at = 0.0
_lock = threading.Lock()
_TTL = 5.0


def _load(db: Session) -> dict[str, Any]:
    global _cache, _cache_at
    with _lock:
        if time.monotonic() - _cache_at < _TTL and _cache:
            return _cache
        values = {k: v[0] for k, v in DEFAULTS.items()}
        for row in db.scalars(select(SystemSetting)):
            if row.key in DEFAULTS:
                values[row.key] = row.value
        if isinstance(values.get("agents.enabled"), dict):
            merged = {name: True for name in AGENT_NAMES}
            merged.update(values["agents.enabled"])
            values["agents.enabled"] = merged
        _cache, _cache_at = values, time.monotonic()
        return values


def invalidate_cache() -> None:
    global _cache_at
    with _lock:
        _cache_at = 0.0


def get_all(db: Session) -> dict[str, Any]:
    return dict(_load(db))


def get(db: Session, key: str) -> Any:
    return _load(db).get(key, DEFAULTS.get(key, (None,))[0])


def describe(db: Session) -> list[dict]:
    values = _load(db)
    return [
        {"key": k, "value": values[k], "default": d[0], "category": d[1], "description": d[2], "constraints": d[3]}
        for k, d in DEFAULTS.items()
    ]


def _validate(key: str, value: Any) -> Any:
    if key not in DEFAULTS:
        raise AppError(f"Unknown setting '{key}'", code="unknown_setting")
    default, _, _, cons = DEFAULTS[key]
    if isinstance(default, bool):
        if not isinstance(value, bool):
            raise AppError(f"Setting '{key}' must be a boolean")
    elif isinstance(default, (int, float)):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise AppError(f"Setting '{key}' must be a number")
        if "min" in cons and value < cons["min"] or "max" in cons and value > cons["max"]:
            raise AppError(f"Setting '{key}' must be between {cons.get('min')} and {cons.get('max')}")
        value = int(value) if isinstance(default, int) else float(value)
    elif isinstance(default, str):
        if not isinstance(value, str) or not value.strip():
            raise AppError(f"Setting '{key}' must be a non-empty string")
        if "choices" in cons and value not in cons["choices"]:
            raise AppError(f"Setting '{key}' must be one of {cons['choices']}")
        if len(value) > cons.get("max_len", 200):
            raise AppError(f"Setting '{key}' is too long")
        value = value.strip()
    elif isinstance(default, dict):
        if not isinstance(value, dict) or any(k not in AGENT_NAMES or not isinstance(v, bool) for k, v in value.items()):
            raise AppError(f"Setting '{key}' must map agent names to booleans")
        for required in ("supervisor", "validation"):
            if value.get(required) is False:
                raise AppError(f"The '{required}' agent cannot be disabled (safety requirement)")
    return value


def update(db: Session, changes: dict[str, Any], user_id: int | None) -> dict[str, Any]:
    validated = {k: _validate(k, v) for k, v in changes.items()}
    for key, value in validated.items():
        row = db.scalar(select(SystemSetting).where(SystemSetting.key == key))
        if row is None:
            row = SystemSetting(key=key, category=DEFAULTS[key][1], description=DEFAULTS[key][2])
            db.add(row)
        row.value = value
        row.updated_by_id = user_id
    db.commit()
    invalidate_cache()
    return validated
