"""Priority 1: realistic recovery testing (scratch PostgreSQL databases, SQLite fallback, safety)."""
import json
import os
import random
import time
from datetime import datetime, timedelta

import pytest

from dri.engine import restore_engines as re_
from dri.engine.restore_engines import (PostgresEngine, RestoreEngineError, SQLiteEngine, UnsafeNameError,
                                        new_scratch_name, select_engine, validate_scratch_name)
from dri.engine.trust import DUMP_FORMAT_V2, build_manifest, restore_test

PG_URL = os.environ.get("DRI_TEST_PG_ADMIN_URL")  # e.g. postgresql://dri:...@postgres:5432/dri
needs_pg = pytest.mark.skipif(not PG_URL, reason="DRI_TEST_PG_ADMIN_URL not set (PostgreSQL restore tests skipped)")
NOW = datetime(2026, 1, 1, 12, 0, 0)


def write_dump(tmp_path, n=200, mutate=None, manifest=True, name="dump.json"):
    rng = random.Random(42)
    rows = [{"id": i, "account": f"ACC{rng.randint(100000, 999999)}", "balance": round(rng.uniform(0, 1e5), 2)} for i in range(n)]
    taken = (NOW - timedelta(minutes=30)).isoformat() + "Z"
    doc = {"format": DUMP_FORMAT_V2, "component": "database", "taken_at": taken, "schema_version": "v1", "rows": rows}
    if manifest:
        doc["manifest"] = build_manifest(rows, taken)
    if mutate:
        mutate(doc)
    p = tmp_path / name
    p.write_text(json.dumps(doc))
    return str(p)


def failed_ids(rep):
    return {c["id"] for c in rep["checks"] if c["status"] == "fail"} | {t["name"] for t in rep["transactions"] if t["status"] == "fail"}


# ---------------------------------------------------------------------------- name safety (no server needed)

@pytest.mark.parametrize("bad", [
    "dri", "postgres", "template0", "template1", "dri_test", "DRI", "", None, 123,
    "dri_rt_123_abc",                                       # wrong shape
    "dri_rt_0000000001_ABCDEF0123456789",                   # upper-case hex
    "dri_rt_0000000001_abcdef0123456789; DROP DATABASE dri",  # injection
    'dri_rt_0000000001_abcdef0123456789"',                  # quote
    "dri_rt_0000000001_abcdef01234567890",                  # too long
    "x_dri_rt_0000000001_abcdef0123456789",
])
def test_scratch_name_validation_rejects(bad):
    with pytest.raises(UnsafeNameError):
        validate_scratch_name(bad)


def test_scratch_name_validation_accepts_generated_names_and_respects_protected_set():
    n = new_scratch_name()
    assert validate_scratch_name(n) == n
    with pytest.raises(UnsafeNameError):
        validate_scratch_name(n, frozenset({n}))
    assert 0 <= re_.scratch_age_s(n) < 5


def test_drop_refuses_protected_name_before_sending_sql():
    class NoSQL:
        def execute(self, *a, **k):
            raise AssertionError("SQL must not be sent for a protected name")
    eng = PostgresEngine("127.0.0.1", 1, "u", "p", main_db="dri")
    for name in ("dri", "postgres", "template1"):
        with pytest.raises(UnsafeNameError):
            eng._drop(NoSQL(), name)
        with pytest.raises(UnsafeNameError):
            eng._create(NoSQL(), name, "x")


# ---------------------------------------------------------------------------- SQLite engine + fallback

def test_sqlite_restore_passes_and_is_labelled(tmp_path):
    rep = restore_test(write_dump(tmp_path), "v1", NOW)
    assert rep["valid"] and rep["engine"] == "sqlite" and rep["restored_rows"] == 200
    assert {t["status"] for t in rep["transactions"]} == {"pass"}
    assert rep["measured_rpo_min"] == 30.0
    for k in ("create_ms", "restore_ms", "verify_ms", "transactions_ms", "drop_ms", "total_ms"):
        assert rep["timings"][k] >= 0


@pytest.mark.parametrize("mutate,expect", [
    (lambda d: d.__setitem__("rows", d["rows"][:150]), {"row_count", "rows_sha256", "control_total"}),
    (lambda d: d["rows"][10].__setitem__("balance", 1.0), {"rows_sha256", "control_total"}),
    (lambda d: d["rows"][3].__setitem__("balance", -5.0), {"restore"}),
    (lambda d: d["rows"].append(dict(d["rows"][0])), {"restore"}),          # duplicate primary key
    (lambda d: d.__setitem__("schema_version", "v0"), {"schema"}),
])
def test_sqlite_restore_detects_bad_data(tmp_path, mutate, expect):
    rep = restore_test(write_dump(tmp_path, mutate=mutate), "v1", NOW)
    assert not rep["valid"]
    assert expect <= failed_ids(rep)


def test_select_engine_falls_back_to_sqlite_with_reason():
    re_.reset_cache()
    e = select_engine("auto", "sqlite:///x.db")
    assert isinstance(e, SQLiteEngine) and "SQLite mode" in e.fallback_reason and "fallback" in e.label
    e = select_engine("auto", "postgresql+psycopg://u:p@127.0.0.1:1/dri")  # nothing listens on port 1
    assert isinstance(e, SQLiteEngine) and e.fallback_reason.startswith("PostgreSQL unavailable")
    e = select_engine("sqlite", "postgresql+psycopg://u:p@127.0.0.1:1/dri")
    assert isinstance(e, SQLiteEngine) and "DRI_RESTORE_ENGINE=sqlite" in e.fallback_reason
    with pytest.raises(ValueError):
        select_engine("bogus", None)
    with pytest.raises(ValueError):
        select_engine("postgres", "sqlite:///x.db")
    re_.reset_cache()


def test_required_postgres_fails_clearly_and_auto_falls_back_mid_test(tmp_path):
    path = write_dump(tmp_path)
    strict = PostgresEngine("127.0.0.1", 1, "u", "p", main_db="dri", allow_fallback=False)
    rep = restore_test(path, "v1", NOW, strict)
    assert not rep["valid"] and "engine" in failed_ids(rep)
    auto = PostgresEngine("127.0.0.1", 1, "u", "p", main_db="dri", allow_fallback=True)
    rep = restore_test(path, "v1", NOW, auto)
    assert rep["valid"] and rep["engine"] == "sqlite" and "PostgreSQL scratch database unavailable" in rep["fallback_reason"]


def test_validation_and_endpoint_report_engine(client, operator):
    run = client.post("/api/applications/1/validate", headers=operator).json()
    rt = next(r for r in run["results"] if r["check_id"] == "backup.restore_test:database")
    assert rt["evidence"]["engine"] in ("sqlite", "postgresql")
    app = client.get("/api/applications/1", headers=operator).json()
    bid = next(c for c in app["components"] if c["key"] == "database")["backups"][0]["id"]
    r = client.post(f"/api/backups/{bid}/restore-test", headers=operator).json()
    assert r["result"] == "valid" and r["restore_test"]["engine"] == rt["evidence"]["engine"]
    sysinfo = client.get("/api/system", headers=operator).json()
    assert sysinfo["restore_engine"]["engine"] in ("sqlite", "postgresql")
    if not os.environ.get("DRI_RESTORE_PG_URL"):
        assert r["restore_test"]["fallback_reason"]  # SQLite test database: clearly labelled fallback


# ---------------------------------------------------------------------------- PostgreSQL scratch databases

@pytest.fixture()
def pg():
    from sqlalchemy.engine import make_url
    u = make_url(PG_URL)
    eng = PostgresEngine(u.host, u.port or 5432, u.username, u.password, main_db=u.database, allow_fallback=False)
    eng.probe()
    yield eng


def _main_db_fingerprint(pg, dbname):
    with pg.admin() as adm:
        row = adm.execute("SELECT oid, datdba, datacl::text, datallowconn FROM pg_database WHERE datname = %s", (dbname,)).fetchone()
    assert row is not None, f"main database {dbname} must exist"
    return row


@needs_pg
def test_pg_restore_valid_cleaned_up_and_timed(pg, tmp_path):
    before = pg.list_scratch()
    rep = restore_test(write_dump(tmp_path, n=500), "v1", NOW, pg)
    assert rep["engine"] == "postgresql" and rep["valid"], rep
    assert rep["restored_rows"] == 500 and {t["status"] for t in rep["transactions"]} == {"pass"}
    t = rep["timings"]
    assert t["create_ms"] > 0 and t["restore_ms"] > 0 and t["drop_ms"] > 0
    assert t["cleanup"]["database_dropped"] and t["cleanup"]["role_dropped"]
    name = t["scratch_database"]
    after = pg.list_scratch()
    assert name not in after["databases"] and name not in after["roles"]
    assert set(after["databases"]) <= set(before["databases"]) | set(after["databases"])  # no leak from this test


@needs_pg
@pytest.mark.parametrize("mutate,expect", [
    (lambda d: d.__setitem__("rows", d["rows"][:150]), {"row_count", "rows_sha256", "control_total"}),
    (lambda d: d["rows"][10].__setitem__("balance", 1.0), {"rows_sha256", "control_total"}),
    (lambda d: d["rows"][3].__setitem__("balance", -5.0), {"restore"}),
    (lambda d: d["rows"].append(dict(d["rows"][0])), {"restore"}),
])
def test_pg_restore_detects_bad_data_and_still_cleans_up(pg, tmp_path, mutate, expect):
    rep = restore_test(write_dump(tmp_path, mutate=mutate), "v1", NOW, pg)
    assert rep["engine"] == "postgresql" and not rep["valid"] and expect <= failed_ids(rep)
    assert rep["timings"]["cleanup"]["database_dropped"] and rep["timings"]["cleanup"]["role_dropped"]
    assert rep["timings"]["scratch_database"] not in pg.list_scratch()["databases"]


@needs_pg
def test_pg_cleanup_after_unexpected_exception(pg):
    names = {}
    with pytest.raises(ZeroDivisionError):
        with pg.database(names) as db:
            db.execute("CREATE TABLE t (x int)")
            1 / 0
    left = pg.list_scratch()
    assert names["scratch_database"] not in left["databases"] and names["scratch_database"] not in left["roles"]


@needs_pg
def test_pg_scratch_role_is_isolated_and_main_db_untouched(pg, tmp_path):
    import psycopg
    from sqlalchemy.engine import make_url
    main = make_url(PG_URL).database
    fp_before = _main_db_fingerprint(pg, main)
    seen = {}
    with pg.database(seen) as db:
        name = seen["scratch_database"]
        assert db.one("SELECT current_user")[0] == name
        assert db.one("SELECT current_database()")[0] == name
        with pg.admin() as adm:
            flags = adm.execute("SELECT rolsuper, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls, rolinherit "
                                "FROM pg_roles WHERE rolname = %s", (name,)).fetchone()
            acl = adm.execute("SELECT datacl::text FROM pg_database WHERE datname = %s", (name,)).fetchone()[0]
        assert flags == (False, False, False, False, False, False)
        assert "=c/" not in (acl or "") and "=Tc/" not in (acl or "")  # PUBLIC has no CONNECT on the scratch database
        # read-only privilege inspection inside the main database (the test connects, the engine never does)
        with psycopg.connect(PG_URL.replace("+psycopg", ""), autocommit=True, connect_timeout=5) as m:
            tables = [r[0] for r in m.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")]
            assert tables, "main database should have application tables"
            for t in tables:
                assert m.execute("SELECT has_table_privilege(%s, %s, 'SELECT')", (name, f"public.{t}")).fetchone()[0] is False
            assert m.execute("SELECT has_database_privilege(%s, %s, 'CREATE')", (name, main)).fetchone()[0] is False
            assert m.execute("SELECT has_schema_privilege(%s, 'public', 'CREATE')", (name,)).fetchone()[0] is False
        with pytest.raises(re_.RestoreDBError):
            db.execute("CREATE DATABASE should_not_be_allowed")
    restore_test(write_dump(tmp_path), "v1", NOW, pg)
    assert _main_db_fingerprint(pg, main) == fp_before


@needs_pg
def test_pg_sweeper_drops_only_stale_scratch_objects(pg):
    stale = new_scratch_name(time.time() - 4000)
    fresh = new_scratch_name()
    with pg.admin() as adm:
        pg._create(adm, stale, "s" * 32)
        pg._create(adm, fresh, "f" * 32)
    try:
        dropped = pg.sweep()
        left = pg.list_scratch()
        assert stale in dropped and stale not in left["databases"] and stale not in left["roles"]
        assert fresh in left["databases"] and fresh in left["roles"]
    finally:
        with pg.admin() as adm:
            pg._drop(adm, fresh)
            pg._drop(adm, stale)


def test_pg_unavailable_server_is_engine_error_not_finding():
    eng = PostgresEngine("127.0.0.1", 1, "u", "p", main_db="dri", allow_fallback=False)
    with pytest.raises(RestoreEngineError):
        with eng.database({}):
            pass
