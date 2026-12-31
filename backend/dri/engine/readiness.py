"""Recovery Readiness Intelligence: weighted score + mandatory blockers + explanations."""
from __future__ import annotations

from .checks import CATEGORIES, CheckResult

WEIGHTS = {
    "backup": 0.15,
    "data": 0.20,
    "infrastructure": 0.15,
    "network": 0.15,
    "security": 0.15,
    "configuration": 0.10,
    "application": 0.10,
}
STATUS_POINTS = {"pass": 100.0, "warn": 50.0, "fail": 0.0}
BANDS = [(90, "High readiness"), (75, "Moderate readiness"), (50, "At risk"), (0, "Critical")]
LABELS = {"backup": "Backup", "data": "Data consistency", "infrastructure": "Infrastructure", "network": "Network & dependencies",
          "security": "Security & credentials", "configuration": "Configuration", "application": "Application"}


def band(score: float) -> str:
    return next(label for threshold, label in BANDS if score >= threshold)


def _blocker_dict(r: CheckResult) -> dict:
    return {"check_id": r.check_id, "category": r.category, "component": r.component, "message": r.message,
            "recommendation": r.recommendation, "scope": r.scope}


def assess(results: list[CheckResult]) -> dict:
    by_cat: dict[str, list[CheckResult]] = {c: [] for c in CATEGORIES}
    for r in results:
        by_cat[r.category].append(r)

    category_scores, explanation = {}, []
    applicable_weight = sum(WEIGHTS[c] for c in CATEGORIES if by_cat[c])
    score = 0.0
    for c in CATEGORIES:
        rs = by_cat[c]
        if not rs:
            category_scores[c] = None
            explanation.append(f"{LABELS[c]}: not applicable (no checks); weight redistributed.")
            continue
        s = sum(STATUS_POINTS[r.status] for r in rs) / len(rs)
        category_scores[c] = round(s, 1)
        score += WEIGHTS[c] / applicable_weight * s
        n_fail = sum(r.status == "fail" for r in rs)
        n_warn = sum(r.status == "warn" for r in rs)
        parts = [f"{len(rs) - n_fail - n_warn} passed"]
        if n_warn:
            parts.append(f"{n_warn} warning")
        if n_fail:
            parts.append(f"{n_fail} failed")
        explanation.append(f"{LABELS[c]} {s:.0f}/100 (weight {WEIGHTS[c]:.2f}): {', '.join(parts)}.")
    score = round(score, 1) if applicable_weight else 0.0

    blockers = [r for r in results if r.is_global_blocker]
    scoped = [r for r in results if r.is_blocker and not r.is_global_blocker]
    warnings = [r for r in results if r.status == "warn"]
    failed = [r for r in results if r.status == "fail"]

    status = "Blocked" if blockers else band(score)
    if blockers:
        explanation.insert(0, f"Recovery BLOCKED by {len(blockers)} mandatory failure(s) regardless of the {score:.1f} score.")
    if scoped:
        explanation.append(f"{len(scoped)} mandatory failure(s) block specific strategies only: "
                           + "; ".join(f"{r.check_id} -> {', '.join(r.scope)}" for r in scoped) + ".")

    recs: list[str] = []
    for r in blockers + scoped + [f for f in failed if not f.mandatory] + warnings:
        if r.recommendation and r.recommendation not in recs:
            recs.append(r.recommendation)

    return {
        "score": score,
        "band": band(score),
        "status": status,
        "approved": not blockers,
        "category_scores": category_scores,
        "weights": WEIGHTS,
        "blockers": [_blocker_dict(r) for r in blockers],
        "scoped_blockers": [_blocker_dict(r) for r in scoped],
        "counts": {"total": len(results), "passed": sum(r.status == "pass" for r in results),
                   "warnings": len(warnings), "failed": len(failed)},
        "recommendations": recs,
        "explanation": explanation,
    }
