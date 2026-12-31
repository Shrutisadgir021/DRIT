from __future__ import annotations

from .checks import BackupVerifier, CheckResult, run_checks
from .optimizer import evaluate, final_decision
from .readiness import assess
from .state import AppState


def evaluate_state(state: AppState, results: list[CheckResult] | None = None) -> dict:
    """Full assessment: checks -> readiness -> optimization -> final decision."""
    bv = BackupVerifier()
    if results is None:
        results = run_checks(state, verifier=bv)
    readiness = assess(results)
    optimization = evaluate(state, results, bv)
    return {
        "results": results,
        "readiness": readiness,
        "optimization": optimization,
        "final_decision": final_decision(readiness, optimization),
    }
