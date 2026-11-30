# ----------------------------------------------------------------------
# app/core/security.py
# Owner:   Shared (Member 1 owns; ask before changing)
# Purpose: Password hashing and JWT helpers.
# ----------------------------------------------------------------------
"""Password hashing and JWT helpers. Owner: Member 1.

Needs: pip install bcrypt "python-jose[cryptography]"
"""

from datetime import datetime, timedelta, timezone
from typing import Optional

import bcrypt
from jose import JWTError, jwt

from app.core.config import settings
from app.core.exceptions import BusinessRuleError, Unauthorized

ALGORITHM = "HS256"


def hash_password(plain: str) -> str:
    password = plain.encode("utf-8")
    # bcrypt only considers the first 72 bytes; reject longer passwords rather
    # than silently allowing two different passwords to produce the same hash.
    if len(password) > 72:
        raise BusinessRuleError("Password must be no longer than 72 UTF-8 bytes")
    return bcrypt.hashpw(password, bcrypt.gensalt()).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    try:
        password = plain.encode("utf-8")
        if len(password) > 72:
            return False
        return bcrypt.checkpw(password, hashed.encode("utf-8"))
    except (AttributeError, TypeError, ValueError):
        return False


def create_access_token(user_id: int, role, organization_id: Optional[int] = None) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "role": getattr(role, "value", str(role)),
        "organization_id": organization_id,
        "iat": now,
        "exp": now + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES),
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=ALGORITHM)


def decode_token(token: str) -> dict:
    try:
        return jwt.decode(token, settings.SECRET_KEY, algorithms=[ALGORITHM])
    except JWTError as exc:
        raise Unauthorized("Invalid or expired authentication token") from exc


def create_password_reset_token(user_id: int) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "purpose": "password_reset",
        "iat": now,
        "exp": now + timedelta(minutes=15),
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=ALGORITHM)


def verify_password_reset_token(token: str) -> int:
    payload = decode_token(token)
    if payload.get("purpose") != "password_reset":
        raise Unauthorized("Invalid password reset token")
    try:
        return int(payload["sub"])
    except (KeyError, TypeError, ValueError) as exc:
        raise Unauthorized("Invalid password reset token") from exc
