"""FastAPI dependencies: DB session, authentication, role-based access control."""
from __future__ import annotations

from typing import Annotated

import jwt
from fastapi import Depends, Query, Request
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer, OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.core.errors import ForbiddenError, UnauthorizedError
from app.core.security import decode_access_token
from app.database.session import get_db
from app.models import User
from app.schemas.common import PageParams
from app.services import api_key_service

bearer = HTTPBearer(auto_error=False, description="JWT access token from /api/v1/auth/login")
# Lets Swagger's "Authorize" dialog sign in with e-mail + password (same Bearer header underneath).
oauth2_password = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/token", auto_error=False,
                                       description="Sign in with your e-mail (as username) and password")
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False,
                              description="Long-lived API key created by an administrator (Admin → API Keys)")

DB = Annotated[Session, Depends(get_db)]

STAFF_ROLES = ("agent", "admin")
READ_ONLY_METHODS = ("GET", "HEAD", "OPTIONS")


def get_current_user(
    request: Request,
    db: DB,
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    api_key: Annotated[str | None, Depends(api_key_header)],
    _oauth_token: Annotated[str | None, Depends(oauth2_password)] = None,
) -> User:
    if api_key:
        user, key = api_key_service.authenticate(db, api_key.strip(), ip=request.client.host if request.client else None)
        if request.method not in READ_ONLY_METHODS and "write" not in (key.scopes or []):
            raise ForbiddenError("This API key is read-only.", code="insufficient_scope")
        request.state.user_id = user.id
        request.state.user_role = user.role_name
        request.state.auth_method = "api_key"
        request.state.api_key_id = key.id
        return user
    if creds is None or creds.scheme.lower() != "bearer":
        raise UnauthorizedError(
            "Authentication required: sign in and send 'Authorization: Bearer <token>', or send an 'X-API-Key' "
            "header. In the API docs (/docs), click 'Authorize' first.")
    try:
        payload = decode_access_token(creds.credentials)
    except jwt.ExpiredSignatureError as exc:
        raise UnauthorizedError("Access token expired.", code="token_expired") from exc
    except jwt.PyJWTError as exc:
        raise UnauthorizedError("Invalid access token.", code="invalid_token") from exc
    user = db.get(User, int(payload["sub"]))
    if user is None or not user.is_active:
        raise UnauthorizedError("Account unavailable.", code="account_disabled")
    request.state.user_id = user.id
    request.state.user_role = user.role_name
    request.state.auth_method = "session"
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_interactive(request: Request, user: CurrentUser) -> User:
    """Sensitive account/security operations need a real login, never an API key
    (so a leaked key cannot mint more keys, change passwords, roles or settings)."""
    if getattr(request.state, "auth_method", None) == "api_key":
        raise ForbiddenError("This action requires an interactive login, not an API key.", code="api_key_not_allowed")
    return user


InteractiveUser = Annotated[User, Depends(require_interactive)]


def require_interactive_admin(user: InteractiveUser) -> User:
    if user.role_name != "admin":
        raise ForbiddenError("You do not have permission to perform this action.")
    return user


InteractiveAdmin = Annotated[User, Depends(require_interactive_admin)]


def require_roles(*roles: str):
    def _dep(user: CurrentUser) -> User:
        if user.role_name not in roles:
            raise ForbiddenError("You do not have permission to perform this action.")
        return user

    return _dep


StaffUser = Annotated[User, Depends(require_roles(*STAFF_ROLES))]
AdminUser = Annotated[User, Depends(require_roles("admin"))]
CustomerUser = Annotated[User, Depends(require_roles("customer"))]


def page_params(page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100)) -> PageParams:
    return PageParams(page=page, page_size=page_size)


Pagination = Annotated[PageParams, Depends(page_params)]


def client_meta(request: Request) -> dict:
    return {
        "ip": request.client.host if request.client else None,
        "ua": request.headers.get("user-agent"),
        "request_id": getattr(request.state, "request_id", None),
    }


def is_staff(user: User) -> bool:
    return user.role_name in STAFF_ROLES
