from contextlib import contextmanager
from datetime import datetime, timezone

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker


class Base(DeclarativeBase):
    pass


SessionLocal = sessionmaker(expire_on_commit=False)
_engine = None
INIT_LOCK_ID = 7_203_001       # pg advisory lock: schema creation + seeding
EVIDENCE_LOCK_ID = 7_203_002   # pg advisory lock: evidence hash-chain appends


def utcnow() -> datetime:
    """Naive UTC timestamp (stored as timestamp without time zone)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def dialect() -> str:
    return _engine.dialect.name if _engine is not None else "unconfigured"


def configure(url: str):
    global _engine
    from . import models  # noqa: F401  (register tables)

    is_sqlite = url.startswith("sqlite")
    _engine = create_engine(url, pool_pre_ping=True,
                            connect_args={"check_same_thread": False} if is_sqlite else {})
    if is_sqlite:
        @event.listens_for(_engine, "connect")
        def _fk_on(dbapi_conn, _):
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.execute("PRAGMA journal_mode=WAL")
            cur.close()

    SessionLocal.configure(bind=_engine)
    with init_lock():
        Base.metadata.create_all(_engine)
    return _engine


@contextmanager
def init_lock():
    """Serialize schema creation/seeding when several processes (API, worker) start together."""
    if _engine.dialect.name != "postgresql":
        yield
        return
    with _engine.connect() as conn:
        conn.execute(text("SELECT pg_advisory_lock(:k)"), {"k": INIT_LOCK_ID})
        try:
            yield
        finally:
            conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": INIT_LOCK_ID})
            conn.commit()


def get_session():
    with SessionLocal() as s:
        yield s
