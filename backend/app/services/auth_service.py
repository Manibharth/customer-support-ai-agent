"""Registration, login, refresh-token rotation (with reuse detection) and logout."""
from __future__ import annotations

import secrets
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError, ConflictError, UnauthorizedError
from app.core.security import (
    create_access_token,
    hash_password,
    hash_token,
    needs_rehash,
    new_refresh_token,
    utcnow,
    verify_password,
)
from app.models import Customer, PasswordResetToken, RefreshToken, Role, User
from app.services import settings_service
from app.services.audit import audit
from app.services.demo_data import create_demo_orders
from app.utils.identifiers import unique_reference

ROTATION_GRACE_SECONDS = 15
MAX_FAILED_LOGINS = 5
LOCKOUT_MINUTES = 15
# Dummy hash so unknown e-mails take as long as wrong passwords (prevents user enumeration by timing).
_DUMMY_HASH = hash_password(secrets.token_urlsafe(16))


def get_role(db: Session, name: str) -> Role:
    role = db.scalar(select(Role).where(Role.name == name))
    if role is None:
        role = Role(name=name, description={"customer": "Customer", "agent": "Support agent",
                                            "admin": "Administrator"}.get(name, name))
        db.add(role)
        db.flush()
    return role


def create_user(db: Session, *, email: str, password: str, full_name: str, role: str = "customer",
                is_demo: bool = False, demo_orders: bool | None = None, profile: dict | None = None) -> User:
    email = email.strip().lower()
    if db.scalar(select(User.id).where(User.email == email)):
        raise ConflictError("An account with this e-mail already exists.", code="email_taken")
    user = User(email=email, password_hash=hash_password(password), full_name=full_name,
                role_id=get_role(db, role).id, is_demo=is_demo)
    db.add(user)
    db.flush()
    if role == "customer":
        customer = Customer(user_id=user.id, customer_number=unique_reference(db, Customer, "customer_number", "CUS"),
                            is_demo=is_demo, **(profile or {}))
        db.add(customer)
        db.flush()
        if demo_orders is None:
            demo_orders = bool(settings_service.get(db, "app.demo_orders_on_signup"))
        if demo_orders:
            create_demo_orders(db, customer)
    db.refresh(user)
    return user


def authenticate(db: Session, email: str, password: str, *, ip: str | None = None, ua: str | None = None) -> User:
    user = db.scalar(select(User).where(User.email == email.strip().lower()))
    now = utcnow()
    if user is None:
        verify_password(password, _DUMMY_HASH)
        audit(db, "auth.login", status="failure", details={"reason": "unknown_email"}, ip=ip, user_agent=ua)
        raise UnauthorizedError("Invalid e-mail or password.", code="invalid_credentials")
    if user.locked_until and user.locked_until > now:
        audit(db, "auth.login", actor_id=user.id, status="failure", details={"reason": "locked"}, ip=ip, user_agent=ua)
        raise UnauthorizedError("Too many failed attempts. Try again in a few minutes.", code="account_locked")
    if not verify_password(password, user.password_hash):
        user.failed_login_count += 1
        if user.failed_login_count >= MAX_FAILED_LOGINS:
            user.locked_until = now + timedelta(minutes=LOCKOUT_MINUTES)
            user.failed_login_count = 0
        db.commit()
        audit(db, "auth.login", actor_id=user.id, status="failure", details={"reason": "bad_password"}, ip=ip, user_agent=ua)
        raise UnauthorizedError("Invalid e-mail or password.", code="invalid_credentials")
    if not user.is_active:
        audit(db, "auth.login", actor_id=user.id, status="failure", details={"reason": "inactive"}, ip=ip, user_agent=ua)
        raise UnauthorizedError("This account is disabled.", code="account_disabled")
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
    user.failed_login_count = 0
    user.locked_until = None
    user.last_login_at = now
    db.commit()
    audit(db, "auth.login", actor_id=user.id, actor_role=user.role_name, ip=ip, user_agent=ua)
    return user


def issue_tokens(db: Session, user: User, *, family_id: str | None = None, ip: str | None = None,
                 ua: str | None = None) -> tuple[str, int, str]:
    s = get_settings()
    access, expires_in = create_access_token(user.id, user.role_name)
    refresh = new_refresh_token()
    db.add(RefreshToken(
        user_id=user.id, token_hash=hash_token(refresh), family_id=family_id or secrets.token_hex(8),
        expires_at=utcnow() + timedelta(days=s.refresh_token_days), ip_address=ip, user_agent=(ua or "")[:255],
    ))
    db.commit()
    return access, expires_in, refresh


def rotate_refresh_token(db: Session, raw_token: str, *, ip: str | None = None, ua: str | None = None
                         ) -> tuple[User, str, int, str]:
    token = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw_token)))
    now = utcnow()
    if token is None:
        raise UnauthorizedError("Invalid refresh token.", code="invalid_refresh_token")
    if token.revoked_at is not None and token.replaced_by_hash and (now - token.revoked_at).total_seconds() < ROTATION_GRACE_SECONDS:
        # A second browser tab raced the rotation; reject without treating it as theft.
        raise UnauthorizedError("Refresh token was just rotated; retry with the latest cookie.", code="refresh_token_rotated")
    if token.revoked_at is not None:
        # Reuse of a rotated token => likely theft. Revoke the whole family.
        db.execute(update(RefreshToken).where(RefreshToken.family_id == token.family_id,
                                              RefreshToken.revoked_at.is_(None)).values(revoked_at=now))
        db.commit()
        audit(db, "auth.refresh_reuse_detected", actor_id=token.user_id, status="failure", ip=ip, user_agent=ua)
        raise UnauthorizedError("Refresh token reuse detected; please sign in again.", code="refresh_token_reused")
    if token.expires_at < now:
        raise UnauthorizedError("Refresh token expired.", code="refresh_token_expired")
    user = db.get(User, token.user_id)
    if user is None or not user.is_active:
        raise UnauthorizedError("Account unavailable.", code="account_disabled")
    access, expires_in, new_raw = issue_tokens(db, user, family_id=token.family_id, ip=ip, ua=ua)
    token.revoked_at = now
    token.replaced_by_hash = hash_token(new_raw)
    db.commit()
    return user, access, expires_in, new_raw


def revoke_refresh_token(db: Session, raw_token: str | None) -> None:
    if not raw_token:
        return
    token = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_token(raw_token)))
    if token and token.revoked_at is None:
        db.execute(update(RefreshToken).where(RefreshToken.family_id == token.family_id,
                                              RefreshToken.revoked_at.is_(None)).values(revoked_at=utcnow()))
        db.commit()


def revoke_all_for_user(db: Session, user_id: int) -> None:
    db.execute(update(RefreshToken).where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
               .values(revoked_at=utcnow()))
    db.commit()


# --- Password reset -----------------------------------------------------------------------------------
def create_reset_token(db: Session, user: User, created_by: User | None = None) -> tuple[str, object]:
    """Create a one-time reset token (older unused tokens for the user are invalidated)."""
    now = utcnow()
    db.execute(update(PasswordResetToken).where(PasswordResetToken.user_id == user.id,
                                                PasswordResetToken.used_at.is_(None)).values(used_at=now))
    raw = secrets.token_urlsafe(32)
    expires = now + timedelta(minutes=get_settings().password_reset_minutes)
    db.add(PasswordResetToken(user_id=user.id, token_hash=hash_token(raw), created_by_id=created_by.id if created_by else None,
                              expires_at=expires))
    db.commit()
    audit(db, "auth.password_reset_link", actor_id=created_by.id if created_by else user.id,
          actor_role=created_by.role_name if created_by else user.role_name, resource_type="user", resource_id=user.id,
          details={"by_admin": created_by is not None})
    return raw, expires


def reset_url(raw: str) -> str:
    return f"{get_settings().public_app_url.rstrip('/')}/reset-password?token={raw}"


def reset_password(db: Session, raw: str, new_password: str, *, ip: str | None = None) -> User:
    now = utcnow()
    tok = db.scalar(select(PasswordResetToken).where(PasswordResetToken.token_hash == hash_token(raw or "")))
    if tok is None or tok.used_at is not None or tok.expires_at <= now:
        audit(db, "auth.password_reset", status="failure", details={"reason": "invalid_or_expired"}, ip=ip)
        raise AppError("This reset link is invalid or has expired. Request a new one.", code="invalid_reset_token")
    user = db.get(User, tok.user_id)
    if user is None or not user.is_active:
        raise AppError("This account is disabled.", code="account_disabled")
    user.password_hash = hash_password(new_password)
    user.failed_login_count, user.locked_until = 0, None
    tok.used_at = now
    db.commit()
    revoke_all_for_user(db, user.id)  # sign out everywhere
    audit(db, "auth.password_reset", actor_id=user.id, actor_role=user.role_name, ip=ip)
    return user
