"""Authentication (PBKDF2 password hashes, opaque bearer tokens stored as SHA-256) and RBAC."""
from __future__ import annotations

import hashlib
import hmac
import math
import secrets
import threading
import time
from collections import deque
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


class LoginLimiter:
    """Failed-login limiter keyed by (username, client IP): at most `max_failures` failures in a sliding window of
    `window_s` seconds, then further attempts are refused until the oldest counted failure leaves the window.

    In memory and thread-safe, but per process: each API worker process keeps its own counters, and counters are
    lost on restart. `max_failures=0` disables the limiter.
    """

    MAX_KEYS = 10_000  # bound memory under a spray of usernames / addresses

    def __init__(self, max_failures: int = 5, window_s: float = 300, clock=time.monotonic):
        self.max_failures, self.window_s, self._clock = max_failures, window_s, clock
        self._failures: dict[tuple[str, str], deque] = {}
        self._lock = threading.Lock()

    def _prune(self, key, now) -> deque | None:
        q = self._failures.get(key)
        if q is not None:
            while q and q[0] <= now - self.window_s:
                q.popleft()
            if not q:
                del self._failures[key]
                return None
        return q

    def _wait(self, q: deque | None, now) -> int | None:
        if not self.max_failures or not q or len(q) < self.max_failures:
            return None
        return max(1, math.ceil(q[-self.max_failures] + self.window_s - now))

    def retry_after(self, key) -> int | None:
        """Seconds until `key` may try again, or None if it is not locked out."""
        with self._lock:
            now = self._clock()
            return self._wait(self._prune(key, now), now)

    def failure(self, key) -> int | None:
        """Record a failed attempt. Returns the lockout in seconds if this failure triggered one."""
        if not self.max_failures:
            return None
        with self._lock:
            now = self._clock()
            q = self._prune(key, now)
            if q is None:
                if len(self._failures) >= self.MAX_KEYS:
                    for k in list(self._failures):
                        self._prune(k, now)
                    while len(self._failures) >= self.MAX_KEYS:  # still full: forget the oldest key
                        del self._failures[next(iter(self._failures))]
                q = self._failures[key] = deque(maxlen=self.max_failures)
            q.append(now)
            return self._wait(q, now)

    def reset(self, key):
        with self._lock:
            self._failures.pop(key, None)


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
