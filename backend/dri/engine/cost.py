"""Recovery cost estimator. An estimator over stated pricing inputs, NOT a billing system."""
from __future__ import annotations

from .state import AppState, Strategy

DEFAULT_PRICING = {
    "label": "Illustrative pricing inputs for algorithm demonstration. Not actual AWS or Azure prices.",
    "currency": "INR",
    "period": "month",
    "period_hours": 720,
    "vcpu_hour": 0.15,
    "storage_gb_month": 0.5,
    "transfer_gb": 1.0,
    "monthly_change_ratio": 0.5,
    "backup_retention_copies": 3,
    "drills_per_period": 1,
    "recovery_drill_hours": 2,
    "backup_operation": 0.02,  # per backup run; used by the parametric optimizer to price backup frequency
}


def estimate(state: AppState, s: Strategy) -> dict:
    p = {**DEFAULT_PRICING, **(state.pricing or {})}
    hosted_vcpu = sum(c.recovery_vcpu for c in state.components.values() if c.is_hosted)
    data_gb = sum(c.data_size_gb for c in state.components.values() if c.is_data)
    frac = float(s.params.get("standby_fraction", 0.0))
    uses_repl = bool(s.params.get("uses_replication", False))
    copies = 1 if uses_repl else int(p["backup_retention_copies"])

    standby_compute = frac * hosted_vcpu * p["period_hours"] * p["vcpu_hour"]
    standby_storage = data_gb * copies * p["storage_gb_month"]
    sync_transfer = data_gb * p["monthly_change_ratio"] * p["transfer_gb"]
    restore_transfer = data_gb * p["transfer_gb"] if not uses_repl else 0.0
    recovery_exec = hosted_vcpu * p["recovery_drill_hours"] * p["vcpu_hour"] * p["drills_per_period"]

    breakdown = {
        "standby": round(standby_compute + standby_storage, 2),
        "transfer": round(sync_transfer + restore_transfer, 2),
        "recovery": round(recovery_exec, 2),
    }
    total = round(sum(breakdown.values()), 2)
    assumptions = [
        p["label"],
        f"Standby compute: {frac:g} x {hosted_vcpu} vCPU x {p['period_hours']} h x {p['vcpu_hour']} {p['currency']}/vCPU-h = {standby_compute:.2f}",
        f"Standby storage: {data_gb:g} GB x {copies} cop{'y' if copies == 1 else 'ies'} x {p['storage_gb_month']} {p['currency']}/GB-{p['period']} = {standby_storage:.2f}",
        f"Ongoing sync transfer: {data_gb:g} GB x {p['monthly_change_ratio']} change ratio x {p['transfer_gb']} {p['currency']}/GB = {sync_transfer:.2f}",
    ]
    if restore_transfer:
        assumptions.append(f"Restore transfer at recovery: {data_gb:g} GB x {p['transfer_gb']} {p['currency']}/GB = {restore_transfer:.2f}")
    assumptions.append(
        f"Recovery execution: {hosted_vcpu} vCPU x {p['recovery_drill_hours']} h x {p['vcpu_hour']} x {p['drills_per_period']} drill(s) = {recovery_exec:.2f}")
    if not uses_repl:
        # backup runs are priced for every backup-based strategy, so the fixed and the parametric optimizer use one model
        interval = backup_interval_min(s)
        n_data = sum(1 for c in state.components.values() if c.is_data)
        runs = p["period_hours"] * 60.0 / interval * max(1, n_data)
        ops = runs * float(p["backup_operation"])
        breakdown["backup_operations"] = round(ops, 2)
        total = round(sum(breakdown.values()), 2)
        assumptions.append(f"Backup operations: {runs:g} backup runs ({p['period_hours'] * 60.0 / interval:g} per data component, "
                           f"every {interval:g} min) x {p['backup_operation']} {p['currency']} = {ops:.2f}")
    return {"total": total, "currency": p["currency"], "period": p["period"], "breakdown": breakdown, "assumptions": assumptions}


DEFAULT_BACKUP_INTERVAL_MIN = 60.0


def backup_interval_min(s: Strategy) -> float:
    v = float(s.params.get("backup_interval_min", DEFAULT_BACKUP_INTERVAL_MIN) or DEFAULT_BACKUP_INTERVAL_MIN)
    return max(1.0, v)
