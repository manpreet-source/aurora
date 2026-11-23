"""core_auth contract."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import EmailStr, Field

from .common import RequestSchema, Schema


class TenantOut(Schema):
    id: uuid.UUID
    name: str
    slug: str


class UserOut(Schema):
    id: uuid.UUID
    tenant_id: uuid.UUID
    email: str
    display_name: str
    roles: list[str]
    is_active: bool
    last_login_at: datetime | None = None
    created_at: datetime


class RegisterIn(RequestSchema):
    email: EmailStr
    password: str = Field(min_length=10, max_length=256)
    display_name: str = Field(min_length=1, max_length=120)
    tenant_name: str = Field(min_length=2, max_length=120)  # creates a new tenant; caller becomes its owner


class LoginIn(RequestSchema):
    email: EmailStr
    password: str = Field(max_length=256)
    mfa_code: str | None = Field(default=None, max_length=32)  # TOTP code or a recovery code (only when MFA is enrolled)


class SessionOut(Schema):
    user: UserOut
    tenant: TenantOut
    permissions: list[str]
    expires_at: datetime
    csrf_token: str  # also set as readable cookie; client echoes in X-CSRF-Token on unsafe requests


class MeOut(SessionOut):
    pass


class PasswordChangeIn(RequestSchema):
    current_password: str
    new_password: str = Field(min_length=10, max_length=256)


class UserCreate(RequestSchema):
    email: EmailStr
    password: str = Field(min_length=10, max_length=256)
    display_name: str = Field(min_length=1, max_length=120)
    roles: list[str] = Field(default_factory=lambda: ["viewer"])


class UserUpdate(RequestSchema):
    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    is_active: bool | None = None


# ---- Phase 9 (auth_ext): MFA, password reset, sessions, lockouts ------------------------------------------------
# Login with MFA enrolled and no/incorrect `mfa_code` -> 401 `mfa_required` / `mfa_invalid` (no cookies set).
class MfaEnrollOut(Schema):
    secret: str  # shown once at enrolment; stored encrypted; MFA is NOT active until verified
    otpauth_uri: str
    issuer: str = "Aurora"


class MfaVerifyIn(RequestSchema):
    code: str = Field(min_length=6, max_length=8)


class MfaVerifyOut(Schema):
    enabled: bool
    recovery_codes: list[str]  # shown ONCE; only salted hashes are stored; single-use


class MfaDisableIn(RequestSchema):
    password: str = Field(max_length=256)
    code: str = Field(min_length=6, max_length=32)


class MfaStatusOut(Schema):
    enabled: bool
    recovery_codes_remaining: int
    enrolled_at: datetime | None = None


class RecoveryCodesOut(Schema):
    recovery_codes: list[str]


class ForgotPasswordIn(RequestSchema):
    email: EmailStr  # response is ALWAYS 202 {"ok": true} (no user enumeration)


class ResetPasswordIn(RequestSchema):
    token: str = Field(min_length=20, max_length=200)
    new_password: str = Field(min_length=10, max_length=256)


class SessionInfoOut(Schema):
    id: uuid.UUID
    created_at: datetime
    last_used_at: datetime | None = None
    expires_at: datetime
    user_agent: str | None = None
    ip: str | None = None
    current: bool = False
    revoked: bool = False


class LockoutOut(Schema):
    id: str  # opaque id for (email-hash, ip)
    email: str | None  # masked (j***@example.com)
    ip: str | None
    failures: int
    locked_until: datetime | None
    last_failure_at: datetime | None
