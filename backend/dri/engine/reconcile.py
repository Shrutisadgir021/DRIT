"""Transaction-level reconciliation between two copies of the banking ledger.

Every committed transaction has a globally unique txn_id and a monotonically increasing sequence number assigned by the
writer. Comparing an authoritative SOURCE (e.g. the primary's transaction log) with a TARGET (e.g. the recovery replica)
answers, at transaction level:

  missing      committed in the source but absent in the target (lost or not yet replicated)
  extra        present in the target but never committed in the source (e.g. split-brain writes)
  duplicates   the same txn_id applied more than once in a copy
  altered      same txn_id, different account or amount
  balances     per-account balances recomputed from each copy, and the accounts that differ
  latest       is the source's latest committed transaction present in the target?
  data loss    time between the last transaction both copies share and the source's last commit (= measured RPO)

Pure function over lists of dicts: {txn_id, seq, account, amount, committed_at (datetime), writer_epoch, source}.
"""
from __future__ import annotations

import math
from collections import Counter, defaultdict

MAX_LISTED = 50


def _by_id(rows):
    d = {}
    for r in rows:
        d.setdefault(r["txn_id"], r)
    return d


def balances(rows) -> dict[str, float]:
    """Per-account balance recomputed from the ledger, counting each txn_id once (duplicates reported separately)."""
    out: dict[str, float] = defaultdict(float)
    for r in _by_id(rows).values():
        out[r["account"]] += float(r["amount"])
    return {k: round(v, 2) for k, v in out.items()}


def _brief(r):
    return {"txn_id": r["txn_id"], "seq": r["seq"], "account": r["account"], "amount": r["amount"],
            "committed_at": r["committed_at"].isoformat() + "Z", "writer_epoch": r.get("writer_epoch")}


def reconcile(source: list[dict], target: list[dict], now=None, max_rpo_min: float | None = None,
              source_label: str = "source", target_label: str = "target") -> dict:
    s_ids, t_ids = Counter(r["txn_id"] for r in source), Counter(r["txn_id"] for r in target)
    s, t = _by_id(source), _by_id(target)
    missing = sorted((s[i] for i in s if i not in t), key=lambda r: r["seq"])
    extra = sorted((t[i] for i in t if i not in s), key=lambda r: r["seq"])
    dup_t = sorted(i for i, n in t_ids.items() if n > 1)
    dup_s = sorted(i for i, n in s_ids.items() if n > 1)
    altered = sorted((t[i] for i in t if i in s and (t[i]["account"] != s[i]["account"]
                                                    or not math.isclose(float(t[i]["amount"]), float(s[i]["amount"]), abs_tol=0.005))),
                     key=lambda r: r["seq"])
    bs, bt = balances(source), balances(target)
    accounts = sorted(set(bs) | set(bt))
    bal_diff = [{"account": a, source_label: bs.get(a, 0.0), target_label: bt.get(a, 0.0),
                 "difference": round(bt.get(a, 0.0) - bs.get(a, 0.0), 2)}
                for a in accounts if not math.isclose(bs.get(a, 0.0), bt.get(a, 0.0), abs_tol=0.005)]
    latest = max(s.values(), key=lambda r: r["seq"]) if s else None
    common = [s[i] for i in s if i in t]
    last_common = max(common, key=lambda r: r["committed_at"]) if common else None
    loss_window = None
    if latest is not None:
        if not missing:
            loss_window = 0.0
        elif last_common is not None:
            loss_window = round((latest["committed_at"] - last_common["committed_at"]).total_seconds() / 60.0, 3)
        else:
            first = min(s.values(), key=lambda r: r["committed_at"])
            loss_window = round((latest["committed_at"] - first["committed_at"]).total_seconds() / 60.0, 3)
    seq_t = [r["seq"] for r in sorted(t.values(), key=lambda r: r["seq"])]
    seq_dupes = sorted(k for k, n in Counter(r["seq"] for r in target).items() if n > 1)
    within = None if loss_window is None or max_rpo_min is None else loss_window <= float(max_rpo_min) + 1e-9
    corrupt = bool(extra or dup_t or altered)
    status = ("empty" if not s and not t else "consistent" if not (missing or corrupt) and not bal_diff
              else "inconsistent" if corrupt else "behind")
    return {
        "source": source_label, "target": target_label, "status": status,
        "counts": {source_label: len(source), target_label: len(target), "missing": len(missing), "extra": len(extra),
                   "duplicates": len(dup_t), "altered": len(altered), "accounts": len(accounts),
                   "accounts_mismatched": len(bal_diff), "source_duplicates": len(dup_s)},
        "missing": [_brief(r) for r in missing[:MAX_LISTED]],
        "extra": [_brief(r) for r in extra[:MAX_LISTED]],
        "duplicate_txn_ids": dup_t[:MAX_LISTED],
        "duplicate_seq": seq_dupes[:MAX_LISTED],
        "altered": [{**_brief(r), f"{source_label}_amount": s[r["txn_id"]]["amount"],
                     f"{source_label}_account": s[r["txn_id"]]["account"]} for r in altered[:MAX_LISTED]],
        "balances_consistent": not bal_diff, "balance_differences": bal_diff[:MAX_LISTED],
        "latest_committed": _brief(latest) if latest else None,
        "latest_committed_present": bool(latest and latest["txn_id"] in t),
        "last_common": _brief(last_common) if last_common else None,
        "target_last_seq": seq_t[-1] if seq_t else None,
        "loss_window_min": loss_window, "max_rpo_min": max_rpo_min, "within_rpo": within,
        "reference_time": now.isoformat() + "Z" if now else None,
        "listed_limit": MAX_LISTED,
    }


def describe(rep: dict) -> str:
    c = rep["counts"]
    if rep["status"] == "empty":
        return "no transactions in either copy"
    parts = [f"{c[rep['source']]} transactions in {rep['source']}, {c[rep['target']]} in {rep['target']}"]
    if rep["status"] == "consistent":
        return parts[0] + "; every transaction present once, all account balances match"
    if c["missing"]:
        parts.append(f"{c['missing']} missing in {rep['target']} (data-loss window {rep['loss_window_min']} min"
                     + (f", {'within' if rep['within_rpo'] else 'EXCEEDS'} the {rep['max_rpo_min']:g} min RPO)" if rep["within_rpo"] is not None else ")"))
    if c["extra"]:
        parts.append(f"{c['extra']} in {rep['target']} that {rep['source']} never committed")
    if c["duplicates"]:
        parts.append(f"{c['duplicates']} transaction(s) applied twice")
    if c["altered"]:
        parts.append(f"{c['altered']} transaction(s) with a different account or amount")
    if c["accounts_mismatched"]:
        parts.append(f"{c['accounts_mismatched']} account balance(s) differ")
    parts.append("latest committed transaction " + ("present" if rep["latest_committed_present"] else "MISSING"))
    return "; ".join(parts)
