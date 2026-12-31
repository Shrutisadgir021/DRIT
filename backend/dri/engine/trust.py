"""Recovery Trust Engine.

A matching file checksum only proves the file did not change after it was written. It does not prove the
data inside is complete, consistent or usable. For every restore test this engine:

1. parses the backup dump,
2. restores it into an isolated database with real constraints: a scratch PostgreSQL database owned by a scratch
   role when available (see restore_engines.py), otherwise an in-memory SQLite database (labelled as such),
3. compares the restored data with the manifest the source database wrote at backup time
   (row count, SHA-256 of the rows, control total of all balances),
4. runs application-level SQL test transactions on the restored data (read, balanced transfer, write),
   each inside a transaction that is rolled back,
5. records real wall-clock timings of every phase and drops the isolated database.

Nothing persistent is modified. Dumps written before manifests existed ("legacy", format /1) can still be
restored and transaction-tested, but their content cannot be verified against a manifest, so they get a warning.
"""
from __future__ import annotations

import hashlib
import json
import math
import time
from contextlib import ExitStack
from datetime import datetime

from .restore_engines import SQLITE, RestoreDBError, RestoreEngineError, SQLiteEngine

DUMP_FORMAT_V1 = "dri-simulated-dump/1"
DUMP_FORMAT_V2 = "dri-simulated-dump/2"
KNOWN_FORMATS = (DUMP_FORMAT_V1, DUMP_FORMAT_V2)
TEST_ACCOUNT = "DRI-RESTORE-TEST"
DDL = ("CREATE TABLE accounts (id INTEGER PRIMARY KEY, account TEXT NOT NULL CHECK (length(account) > 0), "
       "balance NUMERIC(14,2) NOT NULL CHECK (balance >= 0))")


def rows_digest(rows: list[dict]) -> str:
    """SHA-256 over the rows in id order, in a canonical JSON form."""
    canon = [{"id": int(r["id"]), "account": str(r["account"]), "balance": float(r["balance"])}
             for r in sorted(rows, key=lambda r: int(r["id"]))]
    return hashlib.sha256(json.dumps(canon, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def build_manifest(rows: list[dict], taken_at_iso: str) -> dict:
    """Written by the source database at backup time, before the dump is serialized."""
    return {"row_count": len(rows), "rows_sha256": rows_digest(rows),
            "control_total": round(sum(float(r["balance"]) for r in rows), 2), "last_committed_at": taken_at_iso}


def _parse_dt(v) -> datetime | None:
    if not v:
        return None
    dt = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    if dt.tzinfo is not None:
        dt = (dt - dt.utcoffset()).replace(tzinfo=None)
    return dt


def _ms(t0: float) -> float:
    return round((time.perf_counter() - t0) * 1000, 3)


def _db_rows(db) -> list[dict]:
    return [{"id": int(i), "account": a, "balance": float(b)}
            for i, a, b in db.all("SELECT id, account, balance FROM accounts ORDER BY id")]


def _total(db) -> float:
    return float(db.one("SELECT COALESCE(SUM(balance), 0) FROM accounts")[0])


def _count(db) -> int:
    return int(db.one("SELECT COUNT(*) FROM accounts")[0])


def test_transactions(db) -> list[dict]:
    """Application-level test transactions on restored data. Each one is rolled back."""
    out = []

    def run(name, fn):
        t0 = time.perf_counter()
        try:
            ok, detail = fn()
        except Exception as e:  # noqa: BLE001  a failing transaction is a finding, not a crash
            try:
                db.rollback()
            except Exception:  # noqa: BLE001
                pass
            ok, detail = False, f"{type(e).__name__}: {e}"
        out.append({"name": name, "status": "pass" if ok else "fail", "detail": detail, "ms": _ms(t0)})

    def read():
        row = db.one("SELECT id, account, balance FROM accounts ORDER BY id LIMIT 1")
        if not row:
            return False, "no account rows to read"
        return True, f"read account {row[1]} (id {row[0]})"

    def transfer():
        a = db.one("SELECT id, balance FROM accounts ORDER BY id LIMIT 1")
        b = db.one("SELECT id, balance FROM accounts ORDER BY id DESC LIMIT 1")
        if not a or not b or a[0] == b[0]:
            return False, "need at least two accounts for a transfer"
        before = _total(db)
        amount = round(min(1.0, float(a[1])), 2)
        db.begin()
        try:
            db.execute("UPDATE accounts SET balance = balance - ? WHERE id = ?", (amount, a[0]))
            db.execute("UPDATE accounts SET balance = balance + ? WHERE id = ?", (amount, b[0]))
            during = _total(db)
        finally:
            db.rollback()
        after = _total(db)
        if not math.isclose(before, during, abs_tol=0.005):
            return False, f"transfer changed the ledger total ({before:.2f} -> {during:.2f})"
        if not math.isclose(before, after, abs_tol=0.005):
            return False, "rollback did not restore balances"
        return True, f"moved {amount:g} between accounts {a[0]} and {b[0]}; ledger total conserved; rolled back"

    def write():
        n0 = _count(db)
        new_id = int(db.one("SELECT COALESCE(MAX(id), 0) FROM accounts")[0] or 0) + 1
        db.begin()
        try:
            db.execute("INSERT INTO accounts (id, account, balance) VALUES (?, ?, 0)", (new_id, TEST_ACCOUNT))
            got = db.one("SELECT account FROM accounts WHERE id = ?", (new_id,))
        finally:
            db.rollback()
        n1 = _count(db)
        if not got or got[0] != TEST_ACCOUNT:
            return False, "inserted row could not be read back"
        if n0 != n1:
            return False, "rollback did not remove the test row"
        return True, "inserted and read back a test row; rolled back"

    def overdraft():
        """Business rule: a balance can never go negative; the restored schema must enforce it."""
        row = db.one("SELECT id, balance FROM accounts ORDER BY id LIMIT 1")
        if not row:
            return False, "no account rows"
        db.begin()
        try:
            db.execute("UPDATE accounts SET balance = balance - ? WHERE id = ?", (float(row[1]) + 1000.0, row[0]))
            enforced = False
        except RestoreDBError:
            enforced = True
        finally:
            try:
                db.rollback()
            except RestoreDBError:
                pass
        after = db.one("SELECT balance FROM accounts WHERE id = ?", (row[0],))
        if not enforced:
            return False, "overdraft was accepted: the restored database does not enforce balance >= 0"
        if not math.isclose(float(after[0]), float(row[1]), abs_tol=0.005):
            return False, "balance changed after the rejected overdraft"
        return True, f"overdraft on account {row[0]} rejected by the balance >= 0 constraint; balance unchanged"

    def account_report():
        """Read-only reporting query an application runs: per-account lookup and aggregates agree with each other."""
        n, total = db.one("SELECT COUNT(*), COALESCE(SUM(balance), 0) FROM accounts")
        acct = db.one("SELECT account FROM accounts ORDER BY id LIMIT 1")
        if not acct:
            return False, "no accounts"
        k, s = db.one("SELECT COUNT(*), COALESCE(SUM(balance), 0) FROM accounts WHERE account = ?", (acct[0],))
        if int(k) < 1:
            return False, f"lookup by account {acct[0]} returned nothing"
        if float(s) > float(total) + 0.005 or int(n) < int(k):
            return False, "per-account aggregate exceeds the ledger total"
        return True, f"lookup of account {acct[0]} ({int(k)} row(s)) and ledger aggregates are consistent"

    run("Read an account", read)
    run("Balanced transfer between two accounts", transfer)
    run("Write and read back", write)
    run("Overdraft is rejected", overdraft)
    run("Account lookup and aggregate report", account_report)
    return out


def _engine_fields(rep: dict, engine) -> None:
    rep["engine"] = engine.name
    rep["engine_label"] = engine.label
    rep["fallback_reason"] = getattr(engine, "fallback_reason", None)


def restore_test(path: str, expected_schema: str | None = None, now: datetime | None = None, engine=None) -> dict:
    """Restore a dump into an isolated database and verify it. Deterministic except the timings."""
    engine = engine or SQLITE
    t_all = time.perf_counter()
    rep = {"file": path.replace("\\", "/").rsplit("/", 1)[-1], "format": None, "manifest_present": False,
           "checks": [], "transactions": [], "restored_rows": 0, "recovery_point": None, "measured_rpo_min": None,
           "valid": False, "legacy": False, "restore_ms": None, "timings": {}}
    _engine_fields(rep, engine)

    def chk(cid, name, status, detail):
        rep["checks"].append({"id": cid, "name": name, "status": status, "detail": detail})

    def finish():
        rep["valid"] = not any(c["status"] == "fail" for c in rep["checks"] + rep["transactions"])
        rep["timings"]["total_ms"] = _ms(t_all)
        return rep

    try:
        with open(path, "rb") as f:
            doc = json.loads(f.read().decode("utf-8"))
        if not isinstance(doc, dict) or not isinstance(doc.get("rows"), list):
            raise ValueError("dump has no 'rows' list")
    except (OSError, ValueError, UnicodeDecodeError) as e:
        chk("parse", "Dump can be read and parsed", "fail", f"{type(e).__name__}: {e}")
        return finish()
    chk("parse", "Dump can be read and parsed", "pass", f"{len(doc['rows'])} rows in dump")
    rep["format"] = doc.get("format")
    if rep["format"] not in KNOWN_FORMATS:
        chk("format", "Known dump format", "fail", f"unknown format {rep['format']!r}")
        return finish()
    if expected_schema is not None:
        sv = doc.get("schema_version")
        chk("schema", "Schema version matches the production schema",
            "pass" if sv == expected_schema else "fail", f"dump schema {sv}, production schema {expected_schema}")
    try:
        rows = [(int(r["id"]), r["account"], float(r["balance"])) for r in doc["rows"]]
    except (KeyError, TypeError, ValueError) as e:
        chk("restore", "Restore into an isolated database", "fail", f"malformed row in dump: {type(e).__name__}: {e}")
        return finish()

    with ExitStack() as stack:
        try:
            db = stack.enter_context(engine.database(rep["timings"]))
        except RestoreEngineError as e:
            if not getattr(engine, "allow_fallback", True):
                chk("engine", "Isolated restore database available", "fail", str(e))
                return finish()
            engine = SQLiteEngine(f"PostgreSQL scratch database unavailable ({e})")
            _engine_fields(rep, engine)
            db = stack.enter_context(engine.database(rep["timings"]))
        t0 = time.perf_counter()
        try:
            db.execute(DDL)
            db.begin()
            db.load_rows(rows)
            db.commit()
        except RestoreDBError as e:
            try:
                db.rollback()
            except RestoreDBError:
                pass
            rep["timings"]["restore_ms"] = rep["restore_ms"] = _ms(t0)
            chk("restore", "Restore into an isolated database", "fail", f"restore rejected by database constraints: {e}")
            return finish()
        rep["timings"]["restore_ms"] = rep["restore_ms"] = _ms(t0)
        rep["restored_rows"] = _count(db)
        chk("restore", "Restore into an isolated database", "pass",
            f"{rep['restored_rows']} rows restored with primary-key, NOT NULL and balance >= 0 constraints")

        t1 = time.perf_counter()
        man = doc.get("manifest")
        if isinstance(man, dict):
            rep["manifest_present"] = True
            chk("row_count", "Row count matches source manifest", "pass" if rep["restored_rows"] == man.get("row_count") else "fail",
                f"restored {rep['restored_rows']}, source recorded {man.get('row_count')}")
            digest = rows_digest(_db_rows(db))
            ok = digest == man.get("rows_sha256")
            chk("rows_sha256", "Row content hash matches source manifest", "pass" if ok else "fail",
                "restored rows hash to the value the source recorded" if ok
                else f"restored rows hash {digest[:16]}... differs from source {str(man.get('rows_sha256'))[:16]}...")
            tot = round(_total(db), 2)
            ctl = man.get("control_total")
            tot_ok = ctl is not None and math.isclose(tot, float(ctl), abs_tol=0.005)
            chk("control_total", "Ledger control total matches source", "pass" if tot_ok else "fail",
                f"restored total {tot:.2f}, source control total {ctl}")
            rep["recovery_point"] = man.get("last_committed_at") or doc.get("taken_at")
        else:
            rep["legacy"] = True
            chk("manifest", "Source manifest available", "warn",
                "legacy dump without a source manifest: row count, content hash and control total cannot be verified")
            rep["recovery_point"] = doc.get("taken_at")
        rep["timings"]["verify_ms"] = _ms(t1)
        t2 = time.perf_counter()
        rep["transactions"] = test_transactions(db)
        rep["timings"]["transactions_ms"] = _ms(t2)
    rp = _parse_dt(rep["recovery_point"])
    if rp and now:
        rep["measured_rpo_min"] = round((now - rp).total_seconds() / 60.0, 2)
    return finish()


def summarize(rep: dict) -> dict:
    """Deterministic summary (no timings), safe to put in check evidence and simulation outcomes."""
    return {"file": rep["file"], "format": rep["format"], "valid": rep["valid"], "legacy": rep["legacy"],
            "manifest_present": rep["manifest_present"], "restored_rows": rep["restored_rows"],
            "recovery_point": rep["recovery_point"], "engine": rep.get("engine", "sqlite"),
            "engine_label": rep.get("engine_label"), "fallback_reason": rep.get("fallback_reason"),
            "checks": [{k: c[k] for k in ("id", "status", "detail")} for c in rep["checks"]],
            "transactions": [{k: t[k] for k in ("name", "status", "detail")} for t in rep["transactions"]]}


def measured(rep: dict) -> dict:
    """Real wall-clock measurements of the restore test (non-deterministic by nature)."""
    t = dict(rep.get("timings") or {})
    t.pop("cleanup", None)
    t.pop("scratch_database", None)
    return {"engine": rep.get("engine"), **t, "cleanup": (rep.get("timings") or {}).get("cleanup")}


def describe(rep: dict) -> str:
    where = rep.get("engine_label") or "SQLite in-memory database"
    if not rep["checks"] or rep["checks"][0]["status"] == "fail":
        return f"dump unreadable: {rep['checks'][0]['detail'] if rep['checks'] else 'not tested'}"
    fails = [c for c in rep["checks"] + rep["transactions"] if c["status"] == "fail"]
    if fails:
        return "; ".join(f"{c.get('name') or c['id']}: {c['detail']}" for c in fails) + f" [{where}]"
    tx = sum(t["status"] == "pass" for t in rep["transactions"])
    base = f"{rep['restored_rows']} rows restored into {where}, {tx}/{len(rep['transactions'])} test transactions passed"
    if rep["legacy"]:
        return base + "; legacy dump, content not verifiable against a source manifest"
    return base + "; row count, content hash and control total match the source manifest"
