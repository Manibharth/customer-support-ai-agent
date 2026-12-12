from __future__ import annotations

import re
from datetime import datetime

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.schemas.common import ORMModel


def _password_policy(v: str) -> str:
    if len(v) < 10:
        raise ValueError("Password must be at least 10 characters long")
    if len(v) > 128:
        raise ValueError("Password is too long")
    classes = sum(bool(re.search(p, v)) for p in (r"[a-z]", r"[A-Z]", r"\d", r"[^A-Za-z0-9]"))
    if classes < 3:
        raise ValueError("Password must contain at least three of: lowercase, uppercase, digit, symbol")
    return v


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str
    full_name: str = Field(min_length=2, max_length=120)

    @field_validator("password")
    @classmethod
    def check_password(cls, v: str) -> str:
        return _password_policy(v)

    @field_validator("full_name")
    @classmethod
    def check_name(cls, v: str) -> str:
        v = re.sub(r"[<>\x00-\x1f]", "", v).strip()
        if len(v) < 2:
            raise ValueError("Name is too short")
        return v


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class RefreshRequest(BaseModel):
    refresh_token: str | None = None


class CustomerOut(ORMModel):
    id: int
    customer_number: str
    phone: str | None = None
    company: str | None = None
    address_line: str | None = None
    city: str | None = None
    country: str | None = None
    tier: str
    is_demo: bool


class UserOut(ORMModel):
    id: int
    email: str
    full_name: str
    role: str
    is_active: bool
    is_demo: bool = False
    created_at: datetime | None = None
    last_login_at: datetime | None = None
    customer: CustomerOut | None = None

    @classmethod
    def from_user(cls, user) -> UserOut:
        return cls(
            id=user.id, email=user.email, full_name=user.full_name, role=user.role_name, is_active=user.is_active,
            is_demo=user.is_demo, created_at=user.created_at, last_login_at=user.last_login_at,
            customer=CustomerOut.model_validate(user.customer) if user.customer else None,
        )


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    refresh_token: str | None = Field(None, description="Only returned when the client asks for body tokens")
    user: UserOut


class ProfileUpdate(BaseModel):
    full_name: str | None = Field(None, min_length=2, max_length=120)
    phone: str | None = Field(None, max_length=32)
    company: str | None = Field(None, max_length=120)
    address_line: str | None = Field(None, max_length=255)
    city: str | None = Field(None, max_length=80)
    country: str | None = Field(None, max_length=80)

    @field_validator("phone")
    @classmethod
    def check_phone(cls, v: str | None) -> str | None:
        if v and not re.fullmatch(r"[0-9+()\-. ]{5,32}", v):
            raise ValueError("Invalid phone number")
        return v


class PasswordChange(BaseModel):
    current_password: str
    new_password: str

    @field_validator("new_password")
    @classmethod
    def check_password(cls, v: str) -> str:
        return _password_policy(v)


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    new_password: str

    @field_validator("new_password")
    @classmethod
    def check_password(cls, v: str) -> str:
        return _password_policy(v)


class NotificationPrefsUpdate(BaseModel):
    prefs: dict[str, bool] = Field(description="Notification type -> enabled")
