"""Experiment-only application topologies for the H7 generalisation experiment.

The definitions live in experiments/apps/*.json and are NEVER seeded into the product database. Each one is an
ApplicationIn payload and is turned into an AppState with the same code path seed.py uses for Banking API
(registry.register_application, then services.load_state), inside a throw-away in-memory SQLite database, so the
engine sees exactly what it would see for a registered application: default provider attributes, default strategies
and a real initial backup file per data component.
"""
from __future__ import annotations

import hashlib
import json
from datetime import timedelta
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from . import config
from . import models  # noqa: F401  (register tables on Base)
from .db import Base
from .engine.state import AppState
from .registry import register_application
from .schemas import ApplicationIn
from .services import load_state

APPS_DIR = Path(__file__).resolve().parents[2] / "experiments" / "apps"


def load_definitions(directory: Path = APPS_DIR) -> list[dict]:
    """Every experiment application definition, in file-name order, with the file name and its SHA-256."""
    out = []
    for p in sorted(Path(directory).glob("*.json")):
        raw = p.read_bytes()
        d = json.loads(raw.decode("utf-8"))
        if not d.get("experiment_only"):
            raise ValueError(f"{p.name}: experiment application definitions must set experiment_only=true")
        ApplicationIn.model_validate(d["application"])  # fail early on an invalid definition
        out.append({**d, "file": p.name, "sha256": hashlib.sha256(raw).hexdigest()})
    return out


def build_state(definition: dict, data_dir: Path) -> AppState:
    """Register the application in a private in-memory database and load it as the engine would.

    Backup files are written under `data_dir`/backups (the global settings are swapped for the duration of the call,
    so nothing is written to the product data directory). The reference time is 'latest backup + initial backup age',
    the same convention scripts/run_experiments.py uses for Banking API."""
    payload = ApplicationIn.model_validate(definition["application"])
    previous = config._settings
    config.set_settings(config.Settings(data_dir=Path(data_dir), database_url="sqlite://", redis_url=None))
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    try:
        Base.metadata.create_all(engine)
        with Session(engine, expire_on_commit=False) as db:
            app = register_application(db, payload)
            st = load_state(db, app)
    finally:
        engine.dispose()
        config.set_settings(previous)
    if st.backups:
        st.now = max(b.created_at for b in st.backups) + timedelta(minutes=payload.initial_backup_age_min)
    return st
