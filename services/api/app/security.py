"""Login: bcrypt password hashes, lockout, signed session tokens (JWT, HS256), role checks.

The signing key comes from the JWT_SIGNING_KEY secret (keys mode) or from Key Vault (identity mode).
It is read once per container start, never logged or returned.
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass
from functools import lru_cache

import bcrypt
import jwt
from fastapi import Depends, Header, HTTPException, status

from .db import Repo, get_repo

ISSUER = "uc3-ap-api"
ALGORITHM = "HS256"
MIN_PASSWORD = 12
ROLES = ("staff", "accountant", "owner", "admin")
# A real bcrypt hash of a random value: checked for unknown e-mails so the reply takes the same time.
_DUMMY_HASH = bcrypt.hashpw(os.urandom(16), bcrypt.gensalt(12))


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(12)).decode()


def password_ok(password: str, password_hash: str | None) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), (password_hash or "").encode() or _DUMMY_HASH)
    except ValueError:  # malformed hash
        return False


def password_problem(password: str) -> str | None:
    if len(password) < MIN_PASSWORD:
        return f"Use at least {MIN_PASSWORD} characters."
    if len(password) > 128:
        return "Use at most 128 characters."
    if password.strip() != password:
        return "No spaces at the start or end."
    return None


@lru_cache(maxsize=1)
def signing_key() -> str:
    from uc3common import auth

    if auth.keys_mode():
        key = os.environ.get("JWT_SIGNING_KEY", "")
    else:
        from azure.keyvault.secrets import SecretClient
        from uc3common.identity import credential
        from uc3common.settings import get_settings

        key = SecretClient(get_settings().key_vault_uri, credential()).get_secret("jwt-signing-key").value or ""
    if len(key) < 40:
        raise RuntimeError("login signing key missing or too short")
    return key


@dataclass(frozen=True)
class CurrentUser:
    user_id: int
    email: str
    full_name: str
    role: str
    outlet_id: str | None

    def public(self) -> dict:
        return {"user_id": self.user_id, "email": self.email, "full_name": self.full_name, "role": self.role,
                "outlet_id": self.outlet_id}


def issue_token(user: dict, hours: float) -> tuple[str, int]:
    now = int(time.time())
    exp = now + int(hours * 3600)
    claims = {"iss": ISSUER, "sub": str(user["user_id"]), "role": user["role"], "iat": now, "exp": exp}
    return jwt.encode(claims, signing_key(), algorithm=ALGORITHM), exp


def _unauthorized(detail: str = "Please sign in again.") -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, detail, headers={"WWW-Authenticate": "Bearer"})


def current_user(authorization: str = Header(default=""), repo: Repo = Depends(get_repo)) -> CurrentUser:
    """Every protected route depends on this. The user is re-read each time, so deactivation and
    role changes take effect at once, not when the token expires."""
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise _unauthorized("Not signed in.")
    try:
        claims = jwt.decode(token, signing_key(), algorithms=[ALGORITHM], issuer=ISSUER,
                            options={"require": ["exp", "iat", "sub", "iss"]})
    except jwt.PyJWTError:
        raise _unauthorized() from None
    user = repo.user_by_id(int(claims["sub"]))
    if not user or not user["is_active"] or user["role"] != claims.get("role"):
        raise _unauthorized()
    return CurrentUser(user["user_id"], user["email"], user["full_name"], user["role"], user["outlet_id"])


def require(*roles: str):
    """Route dependency: only these roles may call the route."""
    def check(user: CurrentUser = Depends(current_user)) -> CurrentUser:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role cannot do this.")
        return user
    return check
