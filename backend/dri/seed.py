"""Demo data: users and the 'Banking API' reference application from the PRD."""
from __future__ import annotations

import os
import threading

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import Application, User
from .registry import register_application
from .schemas import ApplicationIn
from .security import hash_password, verify_password

DEMO_APP = {
    "name": "Banking API",
    "owner": "Payments Platform Team",
    "description": "Reference workload from the PRD: Frontend -> Backend API -> Database, plus Auth and Payment API.",
    "primary": {"provider": "aws", "region": "ap-south-1", "account_reference": "sim-aws-111122223333"},
    "recovery": {"provider": "azure", "region": "centralindia", "account_reference": "sim-azure-sub-0001"},
    "policy": {"max_rto_min": 15, "max_rpo_min": 5, "budget": 500, "max_risk": 60, "currency": "INR"},
    "components": [
        {"key": "frontend", "name": "Frontend", "type": "compute", "required_config": ["API_URL"], "recovery_vcpu": 2},
        {"key": "api", "name": "Backend API", "type": "compute",
         "required_config": ["DB_URL", "AUTH_ISSUER", "PAYMENT_URL", "JWT_SECRET_REF"], "recovery_vcpu": 4},
        {"key": "database", "name": "Accounts Database", "type": "database", "required_config": ["DB_ENGINE"],
         "recovery_vcpu": 2, "data_size_gb": 40},
        {"key": "auth", "name": "Authentication Service", "type": "identity", "required_config": ["ISSUER"], "recovery_vcpu": 1},
        {"key": "payment", "name": "Payment API (3rd party)", "type": "external_api", "required_config": [], "recovery_vcpu": 0},
    ],
    "dependencies": [
        {"source": "frontend", "target": "api", "criticality": "critical"},
        {"source": "api", "target": "database", "criticality": "critical"},
        {"source": "api", "target": "auth", "criticality": "critical"},
        {"source": "api", "target": "payment", "criticality": "optional"},
    ],
    "create_initial_backups": True,
    "initial_backup_age_min": 60,
}

DEFAULT_USERS = [("admin", "admin"), ("operator", "operator"), ("viewer", "viewer")]


def seed_users(db: Session):
    if db.scalar(select(func.count()).select_from(User)):
        return
    for username, role in DEFAULT_USERS:
        pw = os.environ.get(f"DRI_{username.upper()}_PASSWORD", demo_password(username))
        db.add(User(username=username, email=f"{username}@dri.local", password_hash=hash_password(pw), role=role))
    db.commit()


def demo_password(username: str) -> str:
    """The documented demo password of a seeded account (used when DRI_<USER>_PASSWORD was not set)."""
    return f"{username}123"


# (username, stored hash) -> still the demo password? PBKDF2 is slow on purpose; a new hash means a new answer.
_demo_pw_cache: dict[tuple[str, str], bool] = {}
_demo_pw_lock = threading.Lock()


def default_passwords_in_use(db: Session) -> list[str]:
    """Seeded accounts whose password still verifies against the documented demo password.

    Checked with the real PBKDF2 verification against the stored hash; no plain-text password is stored.
    """
    out = []
    for username, _ in DEFAULT_USERS:
        u = db.scalar(select(User).where(User.username == username))
        if not u:
            continue
        key = (username, u.password_hash)
        with _demo_pw_lock:
            hit = _demo_pw_cache.get(key)
        if hit is None:
            hit = verify_password(demo_password(username), u.password_hash)
            with _demo_pw_lock:
                if len(_demo_pw_cache) > 100:
                    _demo_pw_cache.clear()
                _demo_pw_cache[key] = hit
        if hit:
            out.append(username)
    return out


def seed_demo_app(db: Session) -> Application | None:
    if db.scalar(select(Application).where(Application.name == DEMO_APP["name"])):
        return None
    return register_application(db, ApplicationIn.model_validate(DEMO_APP))
