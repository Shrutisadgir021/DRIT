# Changelog

All notable changes to DR-Intelligence. Dates are release dates of each version in this repository.

## Unreleased: repository and demo

**Added (measurements and research)**
- `experiments/real/`: the first real measurements. R1: PostgreSQL 16 primary + streaming replica failover, 10 crash trials (median RTO_db 3.94 s, 0 acknowledged commits lost). R2: the same under `tc netem` latency and loss and a `docker pause` hang (100 ms both directions: median 30 commits lost). R3: restores of 112 MiB and 995 MiB (median 11.0 s for 995 MiB). Measured values are compared with the model's assumptions.
- H6: the optimizer against four fixed policies over 5,292 policy and scenario cases (0 constraint violations). H7: two more reference applications (e-commerce, SaaS analytics) used only by the experiments; 25 of 25 runs met the expected outcome. Separate `h6_h7_results_sha256`; H1–H5 results and `results_sha256` unchanged.
- `docs/THREATS_TO_VALIDITY.md`, a JOSS paper draft in `paper/`, a blog post draft in `docs/blog/`, a new figure `sections/27-real-failover.svg` and a demo tour GIF.

- Real-world case studies (`experiments/case_studies/`, `scripts/run_case_studies.py --check`): GitLab.com 2017, Facebook 2021 and Atlassian 2022, modelled from their public postmortems with a source or an "assumption" label on every value. DRIT would have exposed GitLab's recovery gap in advance but not Facebook's or Atlassian's; the gaps are listed as candidate check types. `tools/register_case_studies.py` registers them as separate applications next to Banking API (which is unchanged).

- A real application on real inputs (`experiments/live/`, `tools/live_collector.py`): Gitea 1.27 with a PostgreSQL 16 primary, streaming replica, real `pg_dump` backups and restore tests, fed into DRIT as "Live: Gitea on this PC (real state)". Eight real situations (S0–S5b) gave the expected decision; a real application failover (R4, 5 trials) took a median 7.98 s with 0 acknowledged writes lost, against DRIT's predicted 12 min and 0 min.
- `external_backup` component attribute: backups verified outside DRIT (file, age, size, SHA-256, archive check, restore test) feed the backup checks and the RPO prediction. Components without it behave exactly as before.

**Added (product)**
- Webhook alerts (`DRI_ALERT_WEBHOOK_URL`, generic, Slack or Discord format) when a validation's decision gets worse, readiness drops by `DRI_ALERT_MIN_DROP` points or a passing check fails; admin `POST /api/alerts/test`.
- `GET /api/applications/{id}/drift-since-approval` and a "Drift since last approval" card on the Changes tab.
- Login rate limiting (5 failures per username and client IP in 5 minutes, then HTTP 429 with `Retry-After`).
- Warning banner for admins while seeded demo passwords are still in use.
- Optional HTTPS with Caddy (`docker-compose.https.yml`, https://localhost:8443).
- Test coverage measured in CI (91% on SQLite). Tests: 211 (203 on SQLite, 8 more on PostgreSQL).

**Added (repository)**
- Recorded online demo at https://shrutisadgir021.github.io/DRIT/demo/: the real dashboard built with `npm run build:demo`, read-only, replaying GET responses recorded by `tools/record_demo.py` (viewer account). Normal builds are unchanged.
- GitHub Codespaces setup (`.devcontainer/`), `install.sh` / `install.bat`, `examples/` (quickstart, scenario run, curl), `.vscode/` settings, `.pre-commit-config.yaml`.
- Workflows: `docker.yml` (image to ghcr.io), `release.yml` (release per `v*` tag); branch ruleset in `.github/rulesets/`.
- `docs/RELATED_WORK.md` and `docs/references.bib`: 20 verified related publications.

**Fixed**
- CI PostgreSQL job: create the application schema in the main database before the isolation test, as on a running stack.
- Dependabot limited to minor and patch updates.

## v3.2 (2026-12-30): reconciliation, state machine, sensitivity, fault injection, explainability

**Added**
- Transaction ledger (10,000 transactions, 200 accounts) on both clouds, with transaction-level reconciliation: missing, extra, duplicate and altered transactions, per-account balances, latest committed transaction, measured data-loss window against the RPO.
- Failback refuses to run until orphaned and split-brain transactions are replayed and both ledgers are identical.
- Fencing enforced on the write path: a fenced node or a stale writer epoch is rejected (HTTP 409).
- Checkpointed recovery state machine `PRE_CHECK → FENCE_PRIMARY → PREPARE_CAPACITY → RESTORE_DATA → START_SERVICES → RUN_HEALTH_TESTS → SWITCH_TRAFFIC`, with per-step timeouts, retries with back-off, compensation, and a `MANUAL_INTERVENTION` state after irreversible steps (resume with retry or abandon).
- Seven modelled runtime faults: network latency, packet loss, partial database availability, slow disk, intermittent authentication, replication lag, service start-up timeout.
- Sensitivity analysis: current vs proposed policy, one-at-a-time sweeps with breakpoints, and a full RTO × RPO × budget grid.
- Decision record: what was considered, which constraints held or failed, why the plan was selected, and the smallest change that would alter the choice.
- Digital twin: evaluation on unseen fault types, calibration curve, block of measured PostgreSQL restore timings.
- Restore test widened from 3 to 5 transactions (adds a rejected overdraft and an account report).

**Changed**
- H2b counts a strategy as "cheaper" only when it saves at least 1% of the baseline cost, and reports the baseline, the denominator and the method.
- Conservative and linear-interpolation results are reported separately.

**Fixed**
- Dashboard crashes when an execution had no steps, an app had no components, or a field was missing.

## v3.2 priorities 1–5

- Restore test in an isolated PostgreSQL scratch database with a least-privilege role, strict name validation, guaranteed cleanup and a labelled SQLite fallback.
- One cost/RPO/risk model for fixed and parametric strategies; bisection refinement of the optimum; feasible apply-to values.
- Conformal prediction intervals, Brier score and grouped cross-validation for the digital twin.
- Epoch-based fencing, recovery locks, split-brain detection and a consistency check on failback.
- Pinned dependencies (`backend/requirements.lock`), reproducibility manifest and `run_experiments.py --check`.

## v3.1

- Recovery trust: backup manifests and restore tests.
- Dependency analysis from configuration: undeclared edges, single points of failure, blast radius, critical path.
- Parametric optimizer (standby capacity, backup interval, Pareto front).
- Digital twin: predict, rehearse with hidden faults, calibrate.
- Experiments H2b, H4 and H5; *silent backup corruption* scenario.

## v3.0

- Simulation-first MVP: readiness validation over a dependency graph, constrained strategy selection, 12 failure scenarios, approved failover and failback, tamper-evident evidence chain, PDF/JSON reports, RBAC, Docker stack with PostgreSQL, Redis, Celery, Prometheus and Grafana.
