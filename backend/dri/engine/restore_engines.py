"""Databases that a backup restore test can run in.

SQLiteEngine     in-memory SQLite: always available, fast, used for bulk what-if computations and as the fallback.
PostgresEngine   a scratch database on a PostgreSQL server, owned by a scratch login role created for that one test.

Safety rules for PostgresEngine (the main application database must never be touched):
- scratch names must match SCRATCH_RE exactly and must not be a protected name; checked before any SQL is sent;
- identifiers and the password are composed client-side with psycopg.sql (no string formatting of SQL);
- DDL runs on an admin connection to the maintenance database ("postgres"), never to the main database;
- restore SQL runs as the scratch role, which has no superuser/createdb/createrole/replication rights and owns only the
  scratch database; CONNECT on the scratch database is revoked from PUBLIC;
- the database and the role are dropped in a finally block; a sweeper removes leftovers older than SWEEP_AFTER_S.
"""
from __future__ import annotations

import re
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager

SCRATCH_PREFIX = "dri_rt_"
SCRATCH_RE = re.compile(r"^dri_rt_[0-9]{10}_[0-9a-f]{16}$")
ALWAYS_PROTECTED = frozenset({"dri", "postgres", "template0", "template1", "dri_test"})
MAINTENANCE_DB = "postgres"
SWEEP_AFTER_S = 1800
SWEEP_EVERY_S = 600
MAX_CONCURRENT = 2
STATEMENT_TIMEOUT_MS = 30000
LOCK_TIMEOUT_MS = 5000
CONNECT_TIMEOUT_S = 5
PROBE_TTL_S = 30


class RestoreEngineError(RuntimeError):
    """The engine could not provide a database (server down, no permission, ...). Not a finding about the backup."""


class RestoreDBError(RuntimeError):
    """A statement failed inside the restore database. This IS a finding about the backup (constraint, bad data ...)."""


class UnsafeNameError(ValueError):
    pass


def validate_scratch_name(name: str, protected: frozenset[str] = ALWAYS_PROTECTED) -> str:
    if not isinstance(name, str) or not SCRATCH_RE.fullmatch(name):
        raise UnsafeNameError(f"refusing to use {name!r}: not a scratch name ({SCRATCH_RE.pattern})")
    if name.lower() in {p.lower() for p in protected}:
        raise UnsafeNameError(f"refusing to use protected database/role name {name!r}")
    return name


def new_scratch_name(now: float | None = None) -> str:
    return f"{SCRATCH_PREFIX}{int(now if now is not None else time.time()):010d}_{secrets.token_hex(8)}"


def scratch_age_s(name: str, now: float | None = None) -> float:
    return (now if now is not None else time.time()) - int(name[len(SCRATCH_PREFIX):len(SCRATCH_PREFIX) + 10])


# ---------------------------------------------------------------------------- adapters


class _Adapter:
    """Minimal DB-API wrapper: '?' placeholders, explicit transactions, driver errors -> RestoreDBError."""

    placeholder = "?"

    def __init__(self, conn, errors: tuple):
        self.conn, self._errors = conn, errors

    def _sql(self, sql: str) -> str:
        return sql if self.placeholder == "?" else sql.replace("?", self.placeholder)

    def execute(self, sql: str, params: tuple = ()):
        try:
            cur = self.conn.cursor()
            cur.execute(self._sql(sql), params)
            return cur
        except self._errors as e:
            raise RestoreDBError(f"{type(e).__name__}: {str(e).strip()}") from e

    def one(self, sql: str, params: tuple = ()):
        return self.execute(sql, params).fetchone()

    def all(self, sql: str, params: tuple = ()):
        return self.execute(sql, params).fetchall()

    def begin(self):
        self.execute("BEGIN")

    def commit(self):
        self.execute("COMMIT")

    def rollback(self):
        self.execute("ROLLBACK")

    def load_rows(self, rows: list[tuple]):
        try:
            self.conn.cursor().executemany("INSERT INTO accounts (id, account, balance) VALUES (?, ?, ?)", rows)
        except self._errors as e:
            raise RestoreDBError(f"{type(e).__name__}: {str(e).strip()}") from e


class _PgAdapter(_Adapter):
    placeholder = "%s"

    def load_rows(self, rows: list[tuple]):
        """COPY, the way a real logical restore loads data; constraints are still enforced."""
        try:
            with self.conn.cursor() as cur:
                with cur.copy("COPY accounts (id, account, balance) FROM STDIN") as cp:
                    for r in rows:
                        cp.write_row(r)
        except self._errors as e:
            raise RestoreDBError(f"{type(e).__name__}: {str(e).strip()}") from e


# ---------------------------------------------------------------------------- engines


class SQLiteEngine:
    name = "sqlite"

    def __init__(self, fallback_reason: str | None = None):
        self.fallback_reason = fallback_reason

    @property
    def label(self) -> str:
        return "SQLite in-memory database" + (f" (fallback: {self.fallback_reason})" if self.fallback_reason else "")

    @contextmanager
    def database(self, timings: dict):
        t0 = time.perf_counter()
        conn = sqlite3.connect(":memory:", isolation_level=None)
        timings["create_ms"] = round((time.perf_counter() - t0) * 1000, 3)
        try:
            yield _Adapter(conn, (sqlite3.Error,))
        finally:
            t1 = time.perf_counter()
            conn.close()
            timings["drop_ms"] = round((time.perf_counter() - t1) * 1000, 3)


SQLITE = SQLiteEngine()


class PostgresEngine:
    name = "postgresql"
    fallback_reason = None

    def __init__(self, host: str, port: int, admin_user: str, admin_password: str | None, main_db: str | None,
                 allow_fallback: bool = True):
        self.host, self.port = host, int(port)
        self.admin_user, self._admin_password = admin_user, admin_password
        self.protected = frozenset(ALWAYS_PROTECTED | ({main_db} if main_db else set()))
        self.allow_fallback = allow_fallback
        self._sem = threading.BoundedSemaphore(MAX_CONCURRENT)
        self._last_sweep = 0.0
        self.last_cleanup: dict = {}

    @property
    def label(self) -> str:
        return f"PostgreSQL scratch database on {self.host}:{self.port}"

    # -- connections
    def _connect(self, dbname: str, user: str, password: str | None, **kw):
        import psycopg
        try:
            return psycopg.connect(host=self.host, port=self.port, dbname=dbname, user=user, password=password,
                                   connect_timeout=CONNECT_TIMEOUT_S, autocommit=True, **kw)
        except psycopg.Error as e:
            raise RestoreEngineError(f"cannot connect to PostgreSQL {self.host}:{self.port}/{dbname} as {user}: "
                                     f"{str(e).strip().splitlines()[0]}") from e

    def admin(self):
        """Admin connection for DDL. Always the maintenance database, never the application database."""
        return self._connect(MAINTENANCE_DB, self.admin_user, self._admin_password)

    def probe(self) -> None:
        with self.admin() as c:
            c.execute("SELECT 1")

    # -- DDL (each name re-validated immediately before use)
    def _create(self, adm, name: str, password: str):
        from psycopg import sql
        validate_scratch_name(name, self.protected)
        ident = sql.Identifier(name)
        adm.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT "
                            "NOREPLICATION NOBYPASSRLS CONNECTION LIMIT 3").format(ident, sql.Literal(password)))
        adm.execute(sql.SQL("CREATE DATABASE {} OWNER {} TEMPLATE template0 ENCODING 'UTF8'").format(ident, ident))
        adm.execute(sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(ident))

    def _drop(self, adm, name: str) -> dict:
        from psycopg import sql
        validate_scratch_name(name, self.protected)
        ident = sql.Identifier(name)
        out = {"database_dropped": False, "role_dropped": False}
        adm.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(ident))
        out["database_dropped"] = True
        adm.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(ident))
        out["role_dropped"] = True
        return out

    def list_scratch(self) -> dict:
        with self.admin() as adm:
            dbs = [r[0] for r in adm.execute("SELECT datname FROM pg_database WHERE datname LIKE 'dri\\_rt\\_%'")]
            roles = [r[0] for r in adm.execute("SELECT rolname FROM pg_roles WHERE rolname LIKE 'dri\\_rt\\_%'")]
        return {"databases": sorted(dbs), "roles": sorted(roles)}

    def sweep(self, older_than_s: float = SWEEP_AFTER_S, now: float | None = None) -> list[str]:
        """Drop leftovers of crashed runs. Only names that pass validation and are older than `older_than_s`."""
        dropped = []
        left = self.list_scratch()
        with self.admin() as adm:
            for name in sorted(set(left["databases"]) | set(left["roles"])):
                try:
                    validate_scratch_name(name, self.protected)
                except UnsafeNameError:
                    continue
                if scratch_age_s(name, now) < older_than_s:
                    continue
                self._drop(adm, name)
                dropped.append(name)
        self._last_sweep = time.time()
        return dropped

    @contextmanager
    def database(self, timings: dict):
        import psycopg
        if not self._sem.acquire(timeout=60):
            raise RestoreEngineError("too many concurrent restore tests")
        name, conn, created = new_scratch_name(), None, False
        try:
            if time.time() - self._last_sweep > SWEEP_EVERY_S:
                try:
                    self.sweep()
                except (RestoreEngineError, psycopg.Error):
                    pass  # sweeping is best effort; it must never block a restore test
            t0 = time.perf_counter()
            password = secrets.token_hex(32)
            with self.admin() as adm:
                try:
                    self._create(adm, name, password)
                    created = True
                except psycopg.Error as e:
                    created = True  # role may exist even if the database could not be created: clean both up
                    raise RestoreEngineError(f"cannot create scratch database: {str(e).strip().splitlines()[0]}") from e
            timings["create_ms"] = round((time.perf_counter() - t0) * 1000, 3)
            t1 = time.perf_counter()
            conn = self._connect(name, name, password,
                                 options=f"-c statement_timeout={STATEMENT_TIMEOUT_MS} -c lock_timeout={LOCK_TIMEOUT_MS}")
            timings["connect_ms"] = round((time.perf_counter() - t1) * 1000, 3)
            timings["scratch_database"] = name
            yield _PgAdapter(conn, (psycopg.Error,))
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:  # noqa: BLE001
                    pass
            if created:
                t2 = time.perf_counter()
                try:
                    with self.admin() as adm:
                        self.last_cleanup = {"scratch_database": name, **self._drop(adm, name)}
                except (RestoreEngineError, psycopg.Error) as e:
                    self.last_cleanup = {"scratch_database": name, "database_dropped": False, "role_dropped": False,
                                         "error": str(e).strip().splitlines()[0], "note": "the sweeper will retry"}
                timings["drop_ms"] = round((time.perf_counter() - t2) * 1000, 3)
                timings["cleanup"] = self.last_cleanup
            self._sem.release()


# ---------------------------------------------------------------------------- selection


_cache: dict = {"key": None, "engine": None, "until": 0.0}
_cache_lock = threading.Lock()


def _engine_from_url(url: str, main_db: str | None, allow_fallback: bool) -> PostgresEngine:
    from sqlalchemy.engine import make_url
    u = make_url(url)
    if not u.drivername.startswith("postgresql"):
        raise ValueError("not a PostgreSQL URL")
    return PostgresEngine(u.host or "localhost", u.port or 5432, u.username or "postgres", u.password,
                          main_db if main_db is not None else u.database, allow_fallback)


def select_engine(mode: str, database_url: str | None, restore_pg_url: str | None = None):
    """Return the engine to use for real restore tests.

    mode auto      PostgreSQL if configured and reachable, otherwise SQLite with a fallback reason
    mode postgres  PostgreSQL required: if unavailable the restore test FAILS (no silent fallback)
    mode sqlite    SQLite, labelled as configured
    """
    mode = (mode or "auto").lower()
    if mode not in ("auto", "postgres", "sqlite"):
        raise ValueError(f"DRI_RESTORE_ENGINE must be auto, postgres or sqlite (got {mode!r})")
    if mode == "sqlite":
        return SQLiteEngine("configured with DRI_RESTORE_ENGINE=sqlite")
    main_db = None
    if database_url and database_url.startswith("postgresql"):
        from sqlalchemy.engine import make_url
        main_db = make_url(database_url).database
    url = restore_pg_url or (database_url if database_url and database_url.startswith("postgresql") else None)
    if not url:
        if mode == "postgres":
            raise ValueError("DRI_RESTORE_ENGINE=postgres needs a PostgreSQL database URL")
        return SQLiteEngine("no PostgreSQL server configured (local SQLite mode)")
    key = (mode, url, main_db)
    with _cache_lock:
        if _cache["key"] == key and time.time() < _cache["until"]:
            return _cache["engine"]
    pg = _engine_from_url(url, main_db, allow_fallback=(mode == "auto"))
    with _cache_lock:
        prev = _cache["engine"] if _cache["key"] == key else None
    if isinstance(prev, PostgresEngine):
        pg = prev  # keep its semaphore and sweep timer
    try:
        pg.probe()
        engine = pg
    except RestoreEngineError as e:
        engine = pg if mode == "postgres" else SQLiteEngine(f"PostgreSQL unavailable ({e})")
    with _cache_lock:
        _cache.update(key=key, engine=engine, until=time.time() + PROBE_TTL_S)
    return engine


def reset_cache():
    with _cache_lock:
        _cache.update(key=None, engine=None, until=0.0)
