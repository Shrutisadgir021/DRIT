"""Runtime fault model shared by the failover orchestrator and the digital-twin rehearsal.

Runtime faults are conditions that only show up while a recovery executes (readiness validation cannot see them):

  network_latency          extra cross-cloud latency (ms)            -> network-bound steps slower
  packet_loss              loss rate in percent                       -> slower + transient failures (retried)
  partial_db_availability  fraction of database nodes reachable       -> slower; below 0.5 no quorum (permanent)
  slow_disk                I/O slowdown factor                        -> restore / promote slower
  intermittent_auth        probability an auth call fails             -> transient failures (retried)
  replication_lag          true replica lag in minutes                -> larger actual RPO
  startup_timeout          component that never becomes healthy       -> its start times out on every attempt

Every effect is deterministic for (seed, step, attempt), so executions and experiments are reproducible.
These are MODELLED effects. They are not injected at the OS or network level (that would need NET_ADMIN on containers).
"""
from __future__ import annotations

import hashlib

FAULT_TYPES = {
    "network_latency": {"name": "Extra cross-cloud network latency", "param": "latency_ms", "default": 250, "min": 0, "max": 5000},
    "packet_loss": {"name": "Packet loss", "param": "loss_pct", "default": 10, "min": 0, "max": 60},
    "partial_db_availability": {"name": "Partial database availability", "param": "available_fraction", "default": 0.6,
                                "min": 0.0, "max": 1.0},
    "slow_disk": {"name": "Slow disk I/O", "param": "factor", "default": 3.0, "min": 1.0, "max": 50.0},
    "intermittent_auth": {"name": "Intermittent authentication failures", "param": "failure_rate", "default": 0.4,
                          "min": 0.0, "max": 1.0},
    "replication_lag": {"name": "Replication lag (true value)", "param": "lag_min", "default": 20, "min": 0, "max": 1440},
    "startup_timeout": {"name": "Service start-up timeout", "param": "component", "default": None},
}
NETWORK_KINDS = {"promote", "restore", "cutover", "scale", "provision", "authorize"}
DATA_KINDS = {"promote", "restore"}
MAX_ATTEMPTS = 3
BACKOFF_MIN = (0.5, 1.0, 2.0)
TIMEOUT_FACTOR = 3.0  # a step attempt times out after TIMEOUT_FACTOR x its predicted duration


class FaultError(ValueError):
    pass


def validate(faults: dict | None, component_keys: set[str] | None = None) -> dict:
    out = {}
    for k, v in (faults or {}).items():
        if k not in FAULT_TYPES:
            raise FaultError(f"unknown fault '{k}' (choose {', '.join(FAULT_TYPES)})")
        spec = FAULT_TYPES[k]
        if k == "startup_timeout":
            if not isinstance(v, str) or (component_keys is not None and v not in component_keys):
                raise FaultError("startup_timeout needs an existing component key")
            out[k] = v
            continue
        try:
            x = float(spec["default"] if v is None else v)
        except (TypeError, ValueError):
            raise FaultError(f"{k} must be a number") from None
        if not spec["min"] <= x <= spec["max"]:
            raise FaultError(f"{k} must be between {spec['min']} and {spec['max']}")
        out[k] = x
    return out


def _u(seed, *parts) -> float:
    h = hashlib.sha256(":".join(str(p) for p in (seed,) + parts).encode()).hexdigest()
    return int(h[:8], 16) / 0xFFFFFFFF


def slowdown(faults: dict, kind: str) -> float:
    f = 1.0
    if kind in NETWORK_KINDS:
        f *= 1.0 + float(faults.get("network_latency", 0)) / 500.0
        f *= 1.0 + 3.0 * float(faults.get("packet_loss", 0)) / 100.0
    if kind in DATA_KINDS:
        f *= float(faults.get("slow_disk", 1.0))
        frac = faults.get("partial_db_availability")
        if frac is not None and float(frac) >= 0.5:
            f /= float(frac)
    return f


def attempt_outcome(faults: dict, kind: str, component: str | None, seed, step: int, attempt: int,
                    component_type: str | None = None) -> tuple[str, str | None]:
    """('ok' | 'transient' | 'permanent' | 'timeout', reason)."""
    if kind in DATA_KINDS and faults.get("partial_db_availability") is not None and float(faults["partial_db_availability"]) < 0.5:
        return "permanent", (f"only {float(faults['partial_db_availability']):.0%} of database nodes reachable: "
                             "no quorum, the database cannot be promoted or restored")
    if kind == "start" and component and faults.get("startup_timeout") == component:
        return "timeout", f"{component} did not report healthy before the start-up timeout"
    if kind in NETWORK_KINDS and faults.get("packet_loss"):
        p = min(0.9, 2.0 * float(faults["packet_loss"]) / 100.0)
        if _u(seed, "loss", step, attempt) < p:
            return "transient", f"connection reset (packet loss {float(faults['packet_loss']):g}%)"
    auth_bound = kind == "authorize" or (kind == "start" and component_type == "identity")
    if auth_bound and faults.get("intermittent_auth"):
        if _u(seed, "auth", step, component, attempt) < float(faults["intermittent_auth"]):
            return "transient", "authentication request failed (intermittent)"
    return "ok", None


def run_attempts(predicted_min: float, base_factor: float, faults: dict, kind: str, seed, step: int,
                 component: str | None = None, component_type: str | None = None,
                 max_attempts: int = MAX_ATTEMPTS) -> dict:
    """Execute one step with timeout and retry policy. Returns ok, minutes (incl. failed attempts and back-off),
    attempts (list) and the final reason when not ok. `base_factor` is the caller's clock factor for this step."""
    dur = max(0.0, predicted_min * base_factor * slowdown(faults, kind))
    budget = max(predicted_min * TIMEOUT_FACTOR, 0.5)
    total, attempts = 0.0, []
    for a in range(1, max_attempts + 1):
        outcome, reason = attempt_outcome(faults, kind, component, seed, step, a, component_type)
        if outcome == "ok" and dur > budget:
            outcome, reason = "timeout", f"step needed {dur:.2f} min, timeout is {budget:.2f} min"
        spent = budget if outcome == "timeout" else (dur if outcome == "ok" else min(dur, budget) * 0.5)
        total += spent
        attempts.append({"attempt": a, "outcome": outcome, "minutes": round(spent, 3), **({"reason": reason} if reason else {})})
        if outcome == "ok":
            return {"ok": True, "minutes": round(total, 3), "attempts": attempts, "reason": None}
        if outcome == "permanent":
            break
        if a < max_attempts:
            back = BACKOFF_MIN[min(a - 1, len(BACKOFF_MIN) - 1)]
            total += back
            attempts[-1]["backoff_min"] = back
    return {"ok": False, "minutes": round(total, 3), "attempts": attempts, "reason": attempts[-1].get("reason")}
