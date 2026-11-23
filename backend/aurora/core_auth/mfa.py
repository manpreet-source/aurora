"""TOTP MFA primitives (RFC 6238 via pyotp) and hashed single-use recovery codes. No dependency on service.py."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import uuid
from typing import Any

import pyotp
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..clock import utcnow
from ..config import Settings
from .models import UserMfa

ISSUER = "Aurora"
STEP = 30
RECOVERY_COUNT = 10
_PBKDF2_ITERATIONS = 20_000


def _fernet(settings: Settings) -> Fernet:
    if settings.encryption_key:
        return Fernet(settings.encryption_key.encode())
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(f"aurora-mfa-secrets|{settings.secret_key}".encode()).digest()))


def encrypt_secret(settings: Settings, secret: str) -> str:
    return _fernet(settings).encrypt(secret.encode()).decode()


def decrypt_secret(settings: Settings, token: str) -> str | None:
    try:
        return _fernet(settings).decrypt(token.encode()).decode()
    except (InvalidToken, ValueError):
        return None


def get(db: Session, user_id: uuid.UUID) -> UserMfa | None:
    return db.execute(select(UserMfa).where(UserMfa.user_id == user_id)).scalar_one_or_none()


def is_enabled(db: Session, user_id: uuid.UUID) -> bool:
    row = get(db, user_id)
    return bool(row and row.enabled)


def new_secret() -> str:
    return pyotp.random_base32()


def otpauth_uri(secret: str, email: str) -> str:
    return pyotp.TOTP(secret, interval=STEP).provisioning_uri(name=email, issuer_name=ISSUER)


def normalize(code: str) -> str:
    return code.strip().replace(" ", "").replace("-", "").lower()


def _hash_code(salt: str, code: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", code.encode(), bytes.fromhex(salt), _PBKDF2_ITERATIONS).hex()


def generate_recovery_codes(row: UserMfa) -> list[str]:
    """Replace the stored recovery set; returns the plaintext codes (shown once by the caller)."""
    codes, stored = [], []
    for _ in range(RECOVERY_COUNT):
        raw = secrets.token_hex(6)  # 48 bits
        salt = secrets.token_hex(16)
        codes.append(f"{raw[:4]}-{raw[4:8]}-{raw[8:]}")
        stored.append({"salt": salt, "hash": _hash_code(salt, raw), "used": False})
    row.recovery = stored
    return codes


def recovery_remaining(row: UserMfa | None) -> int:
    return 0 if row is None else sum(1 for r in row.recovery if not r.get("used"))


def verify_totp(settings: Settings, row: UserMfa, code: str) -> bool:
    """Accept +-1 step; a step already used (or older) is rejected (replay guard). Mutates `last_used_step`."""
    code = normalize(code)
    if not (code.isdigit() and len(code) == 6):
        return False
    secret = decrypt_secret(settings, row.secret_enc)
    if secret is None:
        return False
    totp = pyotp.TOTP(secret, interval=STEP)
    now_step = int(utcnow().timestamp()) // STEP
    for step in (now_step, now_step - 1, now_step + 1):
        if step > row.last_used_step and hmac.compare_digest(totp.at(step * STEP), code):
            row.last_used_step = step
            return True
    return False


def consume_recovery(row: UserMfa, code: str) -> bool:
    code = normalize(code)
    if len(code) != 12:
        return False
    items: list[dict[str, Any]] = [dict(r) for r in row.recovery]
    hit = False
    for item in items:  # check every entry (no early exit) so timing does not reveal the position
        if not item.get("used") and hmac.compare_digest(_hash_code(str(item["salt"]), code), str(item["hash"])):
            item["used"] = True
            hit = True
    if hit:
        row.recovery = items  # reassign so SQLAlchemy sees the JSON change
    return hit


def verify_any(settings: Settings, row: UserMfa, code: str) -> str | None:
    """Returns 'totp' / 'recovery' on success, else None."""
    if verify_totp(settings, row, code):
        return "totp"
    if consume_recovery(row, code):
        return "recovery"
    return None
