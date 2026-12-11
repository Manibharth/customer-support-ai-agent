"""Long-lived API keys for integrations.

* Format: ``csa_`` + 43 random URL-safe characters (256 bits of entropy).
* Only the SHA-256 hash is stored; the full key is shown exactly once at creation.
* A key acts as its owner user (inheriting that user's role) and carries scopes:
  ``read`` (GET/HEAD only) or ``read`` + ``write`` (all methods).
* Keys can expire and can be revoked; every use updates ``last_used_at``.
"""
from __future__ import annotations

import secrets
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError, UnauthorizedError
from app.core.security import hash_token, utcnow
from app.models import ApiKey, User
from app.services.audit import audit

KEY_PREFIX = "csa_"
SCOPES = ("read", "write")
MAX_ACTIVE_KEYS_PER_USER = 10
LAST_USED_WRITE_INTERVAL = timedelta(seconds=60)


def generate_raw_key() -> str:
    return KEY_PREFIX + secrets.token_urlsafe(32)


def looks_like_key(raw: str | None) -> bool:
    return bool(raw) and raw.startswith(KEY_PREFIX) and 20 <= len(raw) <= 100


def create_key(db: Session, *, name: str, owner: User, created_by: User, scopes: list[str],
               expires_in_days: int | None) -> tuple[ApiKey, str]:
    name = (name or "").strip()
    if not 2 <= len(name) <= 100:
        raise AppError("Name must be between 2 and 100 characters.", code="invalid_name")
    scopes = sorted(set(scopes))
    if "read" not in scopes or any(s not in SCOPES for s in scopes):
        raise AppError("Scopes must be ['read'] or ['read', 'write'].", code="invalid_scopes")
    if not owner.is_active:
        raise AppError("The key owner account is disabled.", code="owner_disabled")
    active = db.scalar(select(func.count(ApiKey.id)).where(ApiKey.user_id == owner.id, ApiKey.revoked_at.is_(None))) or 0
    if active >= MAX_ACTIVE_KEYS_PER_USER:
        raise AppError(f"This user already has {MAX_ACTIVE_KEYS_PER_USER} active keys. Revoke one first.",
                       code="too_many_keys")
    raw = generate_raw_key()
    key = ApiKey(name=name, key_prefix=raw[:12], key_hash=hash_token(raw), user_id=owner.id,
                 created_by_id=created_by.id, scopes=scopes,
                 expires_at=utcnow() + timedelta(days=expires_in_days) if expires_in_days else None)
    db.add(key)
    db.commit()
    db.refresh(key)
    audit(db, "api_key.create", actor_id=created_by.id, actor_role=created_by.role_name, resource_type="api_key",
          resource_id=key.id, details={"name": name, "owner_id": owner.id, "scopes": scopes,
                                       "expires_in_days": expires_in_days})
    return key, raw


def authenticate(db: Session, raw: str, *, ip: str | None = None) -> tuple[User, ApiKey]:
    """Resolve a raw key to (user, key) or raise 401. Failures are audited."""
    def fail(reason: str, message: str, key_id: int | None = None):
        audit(db, "auth.api_key", status="failure", resource_type="api_key", resource_id=key_id,
              details={"reason": reason}, ip=ip)
        raise UnauthorizedError(message, code="invalid_api_key")

    if not looks_like_key(raw):
        fail("malformed", "Invalid API key.")
    key = db.scalar(select(ApiKey).where(ApiKey.key_hash == hash_token(raw)))
    if key is None:
        fail("unknown", "Invalid API key.")
    now = utcnow()
    if key.revoked_at is not None:
        fail("revoked", "This API key has been revoked.", key.id)
    if key.expires_at is not None and key.expires_at <= now:
        fail("expired", "This API key has expired.", key.id)
    user = key.user
    if user is None or not user.is_active:
        fail("owner_disabled", "The account behind this API key is disabled.", key.id)
    if key.last_used_at is None or now - key.last_used_at > LAST_USED_WRITE_INTERVAL or key.last_used_ip != ip:
        key.last_used_at, key.last_used_ip = now, ip
        db.commit()
    return user, key


def revoke(db: Session, key: ApiKey, actor: User) -> ApiKey:
    if key.revoked_at is None:
        key.revoked_at = utcnow()
        db.commit()
        audit(db, "api_key.revoke", actor_id=actor.id, actor_role=actor.role_name, resource_type="api_key",
              resource_id=key.id, details={"name": key.name})
    return key


def status_of(key: ApiKey) -> str:
    if key.revoked_at is not None:
        return "revoked"
    if key.expires_at is not None and key.expires_at <= utcnow():
        return "expired"
    return "active"


def to_dict(key: ApiKey) -> dict:
    iso = lambda d: d.isoformat() if d else None  # noqa: E731
    return {
        "id": key.id, "name": key.name, "key_preview": f"{key.key_prefix}…", "scopes": key.scopes,
        "status": status_of(key),
        "owner": {"id": key.user.id, "full_name": key.user.full_name, "email": key.user.email,
                  "role": key.user.role_name} if key.user else None,
        "created_by": key.created_by.full_name if key.created_by else None,
        "created_at": iso(key.created_at), "expires_at": iso(key.expires_at),
        "last_used_at": iso(key.last_used_at), "last_used_ip": key.last_used_ip, "revoked_at": iso(key.revoked_at),
    }
