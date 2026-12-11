"""Authentication: register, login, refresh (rotation), logout, me, profile, password."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.security import OAuth2PasswordRequestForm

from app.api.deps import DB, CurrentUser, InteractiveUser, client_meta
from app.core.config import get_settings
from app.core.errors import ForbiddenError, UnauthorizedError
from app.core.security import create_access_token, hash_password, new_csrf_token, verify_password
from app.schemas.auth import (
    LoginRequest,
    PasswordChange,
    ProfileUpdate,
    RefreshRequest,
    RegisterRequest,
    TokenResponse,
    UserOut,
)
from app.services import auth_service
from app.services.audit import audit

router = APIRouter(prefix="/auth", tags=["Authentication"])
REFRESH_COOKIE = "refresh_token"
CSRF_COOKIE = "csrf_token"


def _set_session_cookies(response: Response, refresh: str) -> None:
    s = get_settings()
    max_age = s.refresh_token_days * 86400
    response.set_cookie(REFRESH_COOKIE, refresh, max_age=max_age, httponly=True, secure=s.cookie_secure,
                        samesite="strict", path=f"{s.api_prefix}/auth")
    # Double-submit CSRF token: readable by our JS, must be echoed in X-CSRF-Token for cookie-based refresh/logout.
    response.set_cookie(CSRF_COOKIE, new_csrf_token(), max_age=max_age, httponly=False, secure=s.cookie_secure,
                        samesite="strict", path="/")


def _clear_session_cookies(response: Response) -> None:
    s = get_settings()
    response.delete_cookie(REFRESH_COOKIE, path=f"{s.api_prefix}/auth")
    response.delete_cookie(CSRF_COOKIE, path="/")


def _refresh_from_request(request: Request, body: RefreshRequest | None) -> tuple[str | None, bool]:
    if body and body.refresh_token:
        return body.refresh_token, False
    cookie = request.cookies.get(REFRESH_COOKIE)
    return cookie, cookie is not None


def _check_csrf(request: Request) -> None:
    header = request.headers.get("x-csrf-token")
    cookie = request.cookies.get(CSRF_COOKIE)
    if not header or not cookie or header != cookie:
        raise ForbiddenError("CSRF token missing or invalid.", code="csrf_failed")


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED,
             summary="Register a new customer account")
def register(body: RegisterRequest, request: Request, response: Response, db: DB) -> TokenResponse:
    meta = client_meta(request)
    user = auth_service.create_user(db, email=body.email, password=body.password, full_name=body.full_name)
    db.commit()
    audit(db, "auth.register", actor_id=user.id, actor_role="customer", ip=meta["ip"], user_agent=meta["ua"])
    access, expires, refresh = auth_service.issue_tokens(db, user, ip=meta["ip"], ua=meta["ua"])
    _set_session_cookies(response, refresh)
    return TokenResponse(access_token=access, expires_in=expires, user=UserOut.from_user(user))


@router.post("/login", response_model=TokenResponse, summary="Log in with e-mail and password")
def login(body: LoginRequest, request: Request, response: Response, db: DB, body_tokens: bool = False) -> TokenResponse:
    meta = client_meta(request)
    user = auth_service.authenticate(db, body.email, body.password, ip=meta["ip"], ua=meta["ua"])
    access, expires, refresh = auth_service.issue_tokens(db, user, ip=meta["ip"], ua=meta["ua"])
    _set_session_cookies(response, refresh)
    return TokenResponse(access_token=access, expires_in=expires, refresh_token=refresh if body_tokens else None,
                         user=UserOut.from_user(user))


@router.post("/token", summary="OAuth2 password login (used by the Authorize button in /docs)")
def token(form: Annotated[OAuth2PasswordRequestForm, Depends()], request: Request, db: DB) -> dict:
    """Form-encoded login for tools like Swagger UI: `username` = your e-mail. Returns an access token only."""
    meta = client_meta(request)
    user = auth_service.authenticate(db, form.username, form.password, ip=meta["ip"], ua=meta["ua"])
    access, expires = create_access_token(user.id, user.role_name)
    return {"access_token": access, "token_type": "bearer", "expires_in": expires}


@router.post("/refresh", response_model=TokenResponse, summary="Rotate the refresh token and get a new access token")
def refresh(request: Request, response: Response, db: DB, body: RefreshRequest | None = None) -> TokenResponse:
    raw, from_cookie = _refresh_from_request(request, body)
    if not raw:
        raise UnauthorizedError("No refresh token supplied.", code="no_refresh_token")
    if from_cookie:
        _check_csrf(request)
    meta = client_meta(request)
    try:
        user, access, expires, new_raw = auth_service.rotate_refresh_token(db, raw, ip=meta["ip"], ua=meta["ua"])
    except UnauthorizedError:
        _clear_session_cookies(response)
        raise
    _set_session_cookies(response, new_raw)
    return TokenResponse(access_token=access, expires_in=expires, refresh_token=None if from_cookie else new_raw,
                         user=UserOut.from_user(user))


@router.post("/logout", status_code=204, summary="Revoke the refresh token family")
def logout(request: Request, response: Response, db: DB, body: RefreshRequest | None = None) -> Response:
    raw, from_cookie = _refresh_from_request(request, body)
    if from_cookie:
        _check_csrf(request)
    auth_service.revoke_refresh_token(db, raw)
    audit(db, "auth.logout", ip=client_meta(request)["ip"])
    resp = Response(status_code=204)
    _clear_session_cookies(resp)
    return resp


@router.get("/me", response_model=UserOut, summary="Current user")
def me(user: CurrentUser) -> UserOut:
    return UserOut.from_user(user)


@router.patch("/me", response_model=UserOut, summary="Update profile")
def update_me(body: ProfileUpdate, user: InteractiveUser, db: DB) -> UserOut:
    data = body.model_dump(exclude_unset=True)
    if "full_name" in data and data["full_name"]:
        user.full_name = data.pop("full_name").strip()
    else:
        data.pop("full_name", None)
    if user.customer is not None:
        for k, v in data.items():
            setattr(user.customer, k, (v or None) if isinstance(v, str) else v)
    db.commit()
    db.refresh(user)
    audit(db, "user.profile_update", actor_id=user.id, actor_role=user.role_name, details={"fields": list(data)})
    return UserOut.from_user(user)


@router.post("/change-password", status_code=204, summary="Change password (revokes other sessions)")
def change_password(body: PasswordChange, request: Request, user: InteractiveUser, db: DB) -> Response:
    if not verify_password(body.current_password, user.password_hash):
        audit(db, "user.password_change", actor_id=user.id, status="failure", ip=client_meta(request)["ip"])
        raise UnauthorizedError("Current password is incorrect.", code="invalid_credentials")
    user.password_hash = hash_password(body.new_password)
    db.commit()
    auth_service.revoke_all_for_user(db, user.id)
    audit(db, "user.password_change", actor_id=user.id, actor_role=user.role_name, ip=client_meta(request)["ip"])
    resp = Response(status_code=204)
    _clear_session_cookies(resp)
    return resp
