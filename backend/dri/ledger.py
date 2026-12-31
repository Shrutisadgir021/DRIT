"""Simulated banking transaction ledger, one copy per side (primary / recovery), stored in table ledger_txns.

It lives in the application database as a SIMULATION of the two cloud databases (AWS primary, Azure replica);
it is not the application's own data.

Model of a real replicated database:
- the application writes to the side that currently holds the writer epoch;
- the other side receives each transaction after `replication_lag_min` (asynchronous replication);
- a fenced side that still accepts writes produces split-brain transactions (source="split_brain");
- faults can drop, duplicate or alter transactions on one copy (source="fault").

Reconciliation (engine/reconcile.py) then works at transaction level. The ledger is created on first use, so
applications that never use it behave exactly as before.
"""
from __future__ import annotations

import hashlib
import random
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .db import utcnow
from .engine.reconcile import reconcile
from .models import Application, CloudEnvironment, Component, LedgerTxn, Resource

SEED_TXNS = 10_000
SEED_SPAN_H = 24
N_ACCOUNTS = 200
FAULT_KINDS = ("drop", "duplicate", "alter")


def _envs(app: Application) -> dict[str, CloudEnvironment]:
    return {e.role: e for e in app.environments}


def _lag_min(db: Session, app: Application) -> float:
    """Worst replica lag of the application's databases (the recovery-side attribute)."""
    lags = []
    for c in app.components:
        if c.type == "database":
            r = next((r for r in c.resources if r.environment.role == "recovery"), None)
            if r:
                lags.append(float((r.attributes or {}).get("replication_lag_min", 0.0) or 0.0))
    return max(lags) if lags else 0.0


def _writer(app: Application) -> str:
    return "recovery" if app.active_site == "recovery" else "primary"


def _epoch(env: CloudEnvironment) -> int:
    return int((env.attributes or {}).get("writer_epoch", 0) or 0)


def exists(db: Session, app_id: int) -> bool:
    return db.scalar(select(func.count()).select_from(LedgerTxn).where(LedgerTxn.application_id == app_id)) > 0


def _next_seq(db: Session, app_id: int) -> int:
    return int(db.scalar(select(func.max(LedgerTxn.seq)).where(LedgerTxn.application_id == app_id)) or 0) + 1


def _txn_id(app_id: int, seq: int, salt: str = "") -> str:
    return "T" + hashlib.sha256(f"{app_id}:{seq}:{salt}".encode()).hexdigest()[:20]


def _add(db, app_id, side, txn_id, seq, account, amount, at, epoch, source):
    db.add(LedgerTxn(application_id=app_id, side=side, txn_id=txn_id, seq=seq, account=account, amount=amount,
                     committed_at=at, writer_epoch=epoch, source=source))


def ensure(db: Session, app: Application, n: int = SEED_TXNS) -> bool:
    """Create the ledger if missing: n transactions over the last 24 h on the writer side, replicated to the other
    side except those newer than the replica lag. Returns True if it was created."""
    if exists(db, app.id):
        return False
    rng = random.Random(f"ledger:{app.id}")
    now = utcnow()
    writer = _writer(app)
    other = "recovery" if writer == "primary" else "primary"
    epoch = _epoch(_envs(app)[writer])
    lag = timedelta(minutes=_lag_min(db, app))
    step = timedelta(hours=SEED_SPAN_H) / n
    rows = []
    for i in range(n):
        seq = i + 1
        at = now - timedelta(hours=SEED_SPAN_H) + step * i
        acct = f"ACC{rng.randrange(N_ACCOUNTS):04d}"
        amount = round(rng.uniform(-500, 1500), 2)
        tid = _txn_id(app.id, seq)
        rows.append(dict(application_id=app.id, side=writer, txn_id=tid, seq=seq, account=acct, amount=amount,
                         committed_at=at, writer_epoch=epoch, source="app"))
        if at <= now - lag:
            rows.append(dict(application_id=app.id, side=other, txn_id=tid, seq=seq, account=acct, amount=amount,
                             committed_at=at, writer_epoch=epoch, source="replication"))
    db.execute(LedgerTxn.__table__.insert(), rows)
    db.flush()
    return True


def rows(db: Session, app_id: int, side: str) -> list[dict]:
    return [{"txn_id": r.txn_id, "seq": r.seq, "account": r.account, "amount": r.amount, "committed_at": r.committed_at,
             "writer_epoch": r.writer_epoch, "source": r.source}
            for r in db.scalars(select(LedgerTxn).where(LedgerTxn.application_id == app_id, LedgerTxn.side == side)
                                .order_by(LedgerTxn.seq, LedgerTxn.id))]


def reconcile_sides(db: Session, app: Application, source: str, target: str, max_rpo_min: float | None = None) -> dict:
    if source == target or {source, target} != {"primary", "recovery"}:
        raise HTTPException(422, "source and target must be 'primary' and 'recovery' (in either order)")
    rep = reconcile(rows(db, app.id, source), rows(db, app.id, target), utcnow(),
                    max_rpo_min if max_rpo_min is not None else app.policy.max_rpo_min, source, target)
    rep["simulated"] = True
    return rep


def write_traffic(db: Session, app: Application, n: int) -> dict:
    """n new committed transactions on the writer side, replicated after the replica lag."""
    ensure(db, app)
    writer = _writer(app)
    other = "recovery" if writer == "primary" else "primary"
    envs = _envs(app)
    epoch = _epoch(envs[writer])
    now = utcnow()
    lag = timedelta(minutes=_lag_min(db, app)) if writer == "primary" else None
    seq = _next_seq(db, app.id)
    rng = random.Random(f"traffic:{app.id}:{seq}")
    replicated = 0
    for i in range(n):
        at = now - timedelta(seconds=(n - i) * 2)
        acct = f"ACC{rng.randrange(N_ACCOUNTS):04d}"
        amount = round(rng.uniform(-500, 1500), 2)
        tid = _txn_id(app.id, seq + i, "traffic")
        _add(db, app.id, writer, tid, seq + i, acct, amount, at, epoch, "app")
        # the replica of a failed/fenced side receives nothing; recovery-writer traffic is not replicated back
        if lag is not None and at <= now - lag and not (envs[other].attributes or {}).get("fenced"):
            _add(db, app.id, other, tid, seq + i, acct, amount, at, epoch, "replication")
            replicated += 1
    db.flush()
    return {"written": n, "writer": writer, "writer_epoch": epoch, "replicated_now": replicated,
            "pending_replication": n - replicated}


class FencedWriteRejected(HTTPException):
    def __init__(self, detail: str):
        super().__init__(409, detail)


def client_write(db: Session, app: Application, side: str, client_epoch: int | None, n: int = 1) -> dict:
    """The application's write path. A storage node accepts a write only if
      1. it is not fenced, and
      2. the client presents the node's current writer epoch (a client still holding the pre-failover epoch is
         rejected even by a node that missed the fence message).
    This is where fencing is ENFORCED; the split-brain simulator below models a node that bypasses it."""
    ensure(db, app)
    envs = _envs(app)
    a = envs[side].attributes or {}
    node_epoch = _epoch(envs[side])
    if a.get("fenced"):
        raise FencedWriteRejected(f"write rejected: {side} is fenced at epoch {a.get('fence_epoch')} "
                                  f"(client epoch {client_epoch})")
    if client_epoch is not None and client_epoch != node_epoch:
        raise FencedWriteRejected(f"write rejected: stale writer epoch {client_epoch}; {side} requires epoch {node_epoch}")
    if side != _writer(app):
        raise FencedWriteRejected(f"write rejected: {side} is not the active writer (active: {_writer(app)})")
    return write_traffic(db, app, n)


def split_brain_writes(db: Session, app: Application, n: int) -> list[str]:
    """SIMULATION of a fencing failure: the fenced primary was partitioned, never applied the fence and its storage
    did not check epochs, so it accepted writes with its stale epoch. Real enforcement is in client_write()."""
    ensure(db, app)
    pa = _envs(app)["primary"].attributes or {}
    stale = int(pa.get("fence_epoch", 1) or 1) - 1
    seq = _next_seq(db, app.id)
    rng = random.Random(f"split:{app.id}:{seq}")
    now = utcnow()
    ids = []
    for i in range(n):
        tid = _txn_id(app.id, seq + i, "split-brain")
        _add(db, app.id, "primary", tid, seq + i, f"ACC{rng.randrange(N_ACCOUNTS):04d}", round(rng.uniform(1, 900), 2),
             now - timedelta(seconds=n - i), stale, "split_brain")
        ids.append(tid)
    db.flush()
    return ids


def inject_fault(db: Session, app: Application, side: str, kind: str, count: int) -> dict:
    if kind not in FAULT_KINDS:
        raise HTTPException(422, f"kind must be one of {FAULT_KINDS}")
    ensure(db, app)
    # each fault kind draws from its own window of recent transactions, so combined faults never overlap
    offset = {"drop": 0, "duplicate": 1, "alter": 2}[kind] * count * 3
    victims = list(db.scalars(select(LedgerTxn).where(LedgerTxn.application_id == app.id, LedgerTxn.side == side,
                                                      LedgerTxn.source != "fault")
                             .order_by(LedgerTxn.seq.desc()).offset(offset).limit(count * 3)))
    rng = random.Random(f"fault:{app.id}:{side}:{kind}:{len(victims)}")
    picked = rng.sample(victims, min(count, len(victims)))
    for v in picked:
        if kind == "drop":
            db.delete(v)
        elif kind == "duplicate":
            _add(db, app.id, side, v.txn_id, v.seq, v.account, v.amount, v.committed_at, v.writer_epoch, "fault")
        else:
            v.amount = round(v.amount + 100.0, 2)
            v.source = "fault"
    db.flush()
    return {"side": side, "kind": kind, "affected": [v.txn_id for v in picked]}


def classify_primary_only(db: Session, app: Application) -> dict:
    """Transactions present on the primary but not on the recovery side, split by when they were written:
    orphaned (committed before the fence, never replicated: lost by the failover) vs split-brain (after the fence)."""
    rep = reconcile(rows(db, app.id, "primary"), rows(db, app.id, "recovery"), utcnow(), None, "primary", "recovery")
    prim = {r["txn_id"]: r for r in rows(db, app.id, "primary")}
    rec_ids = {r["txn_id"] for r in rows(db, app.id, "recovery")}
    only = [r for i, r in prim.items() if i not in rec_ids]
    split = [r for r in only if r["source"] == "split_brain"]
    orphan = [r for r in only if r["source"] != "split_brain"]
    return {"orphaned": orphan, "split_brain": split, "report": rep}


def replay_to_recovery(db: Session, app: Application) -> dict:
    """Reconciliation action before failback: replay every primary-only transaction (orphaned and split-brain) onto
    the current writer (recovery) as NEW transactions with new sequence numbers and the current epoch, keeping the
    original txn_id for traceability. Nothing is deleted; the primary copy is rebuilt from recovery during failback."""
    if app.active_site != "recovery":
        raise HTTPException(409, "replay is only needed while the application runs in the recovery environment")
    c = classify_primary_only(db, app)
    envs = _envs(app)
    epoch = _epoch(envs["recovery"])
    seq = _next_seq(db, app.id)
    now = utcnow()
    todo = sorted(c["orphaned"] + c["split_brain"], key=lambda r: r["seq"])
    for i, r in enumerate(todo):
        _add(db, app.id, "recovery", r["txn_id"], seq + i, r["account"], r["amount"], now, epoch, "replay")
    pa = dict(envs["primary"].attributes or {})
    pa["writes_since_fence"] = 0
    envs["primary"].attributes = pa
    db.flush()
    return {"replayed": len(todo), "orphaned": len(c["orphaned"]), "split_brain": len(c["split_brain"]),
            "txn_ids": [r["txn_id"] for r in todo][:50], "writer_epoch": epoch}


def rebuild_primary_from_recovery(db: Session, app: Application) -> int:
    """Failback data sync: the primary copy becomes an exact copy of the recovery ledger."""
    db.execute(delete(LedgerTxn).where(LedgerTxn.application_id == app.id, LedgerTxn.side == "primary"))
    rec = rows(db, app.id, "recovery")
    if rec:
        db.execute(LedgerTxn.__table__.insert(), [dict(application_id=app.id, side="primary", txn_id=r["txn_id"], seq=r["seq"],
                                                       account=r["account"], amount=r["amount"],
                                                       committed_at=r["committed_at"], writer_epoch=r["writer_epoch"],
                                                       source="replication") for r in rec])
    db.flush()
    return len(rec)


def summary(db: Session, app_id: int) -> dict:
    out = {"exists": exists(db, app_id)}
    for side in ("primary", "recovery"):
        q = select(func.count(), func.max(LedgerTxn.seq), func.max(LedgerTxn.committed_at)).where(
            LedgerTxn.application_id == app_id, LedgerTxn.side == side)
        n, mx, last = db.execute(q).one()
        out[side] = {"transactions": int(n or 0), "max_seq": mx, "last_commit": last.isoformat() + "Z" if last else None}
    return out


__all__ = ["ensure", "exists", "reconcile_sides", "write_traffic", "split_brain_writes", "inject_fault",
           "classify_primary_only", "replay_to_recovery", "rebuild_primary_from_recovery", "summary", "rows",
           "Component", "Resource"]
