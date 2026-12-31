"""Authentication (PBKDF2 password hashes, opaque bearer tokens stored as SHA-256) and RBAC."""
from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import timedelta

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_session, utcnow
from .models import ApiToken, User

ROLE_LEVEL = {"viewer": 1, "operator": 2, "admin": 3}
_ITER = 200_000


def hash_password(pw: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, _ITER)
    return f"pbkdf2_sha256${_ITER}${salt.hex()}${dk.hex()}"


def verify_password(pw: str, stored: str) -> bool:
    try:
        algo, it, salt, dk = stored.split("$")
        calc = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), int(it))
        return algo == "pbkdf2_sha256" and hmac.compare_digest(calc.hex(), dk)
    except (ValueError, TypeError):
        return False


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def issue_token(db: Session, user: User) -> str:
    token = secrets.token_urlsafe(32)
    db.add(ApiToken(user_id=user.id, token_hash=_token_hash(token),
                    expires_at=utcnow() + timedelta(hours=get_settings().token_ttl_hours)))
    db.commit()
    return token


def revoke_token(db: Session, token: str):
    t = db.scalar(select(ApiToken).where(ApiToken.token_hash == _token_hash(token)))
    if t:
        db.delete(t)
        db.commit()


def _bearer(authorization: str | None) -> str | None:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return None


def current_user(authorization: str | None = Header(default=None), db: Session = Depends(get_session)) -> User:
    token = _bearer(authorization)
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "authentication required", headers={"WWW-Authenticate": "Bearer"})
    t = db.scalar(select(ApiToken).where(ApiToken.token_hash == _token_hash(token)))
    if not t or t.expires_at <= utcnow():
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid or expired token", headers={"WWW-Authenticate": "Bearer"})
    return t.user


def require(role: str):
    def dep(user: User = Depends(current_user)) -> User:
        if ROLE_LEVEL.get(user.role, 0) < ROLE_LEVEL[role]:
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"requires role '{role}' (you are '{user.role}')")
        return user
    return dep
