# Improvement plan (v3.2): five priorities, in order

Written before any code change, after inspecting the architecture. Existing APIs keep their paths, request bodies and
response fields; new data is added as new fields, new endpoints or new optional request fields.

## Architecture facts this plan relies on

- The engines (`backend/dri/engine/*`) are pure functions over `AppState`; persistence is in `services.py`; the Docker stack
  runs PostgreSQL 16 (`postgres` service), the API, a Celery worker and beat. Tests run on SQLite by default.
- The app connects as role `dri`, which the official image makes a **superuser**. Databases: `dri`, `postgres`, templates.
  On PostgreSQL 16 the `public` schema grants no CREATE to PUBLIC.
- Schema is managed with `create_all` (new tables appear automatically; new columns on existing tables do not), so new state
  goes into new tables or existing JSON columns.
- There is no git repository, so the code version is a SHA-256 over the backend and script sources.

## 1. Realistic recovery testing

New module `engine/pgrestore.py`, used through the existing `trust.restore_test` entry point.

- **Isolation.** Each restore test creates its own scratch database **and** its own login role:
  `dri_rt_<unix-seconds>_<16 hex>`. The role is `NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION
  CONNECTION LIMIT 3` with a random 32-byte password, and owns only its scratch database. All restore SQL runs as that role,
  never as `dri`. `statement_timeout` and `lock_timeout` are set on that role's session.
- **Main database protection.** DDL (CREATE/DROP DATABASE/ROLE) runs on an admin connection to the `postgres` maintenance
  database, never to `dri`. Every name is checked against a strict regex (`^dri_rt_[0-9]{10}_[0-9a-f]{16}$`), a protected-name
  set (`dri`, the configured main database name, `postgres`, `template0`, `template1`, `dri_test`) and quoted with
  `psycopg.sql.Identifier`. A name that fails validation raises before any SQL is sent. Nothing ever connects to or alters the
  main database's ACLs.
- **Cleanup.** `try/finally` drops the database (`DROP DATABASE ... WITH (FORCE)`) and then the role, even when the restore,
  checks or transactions fail. A sweeper drops leftover `dri_rt_*` databases/roles older than 30 minutes (crash recovery); it
  only touches names that pass validation.
- **Fallback.** Engine selection `DRI_RESTORE_ENGINE=auto|postgres|sqlite` (default `auto`). `auto` uses PostgreSQL when the
  main database is PostgreSQL and reachable; otherwise SQLite. Every result carries `engine`, `engine_label` and, for a
  fallback, `fallback_reason`. Check messages state the engine.
- **Where PostgreSQL is used.** Persisted validations (full/targeted, scheduled jobs), the restore-test endpoint, the
  backup-restore failover step and digital-twin rehearsals. Bulk what-if computations (simulations, compound matrix, research
  loops) keep the in-memory engine for speed and say so. Real timings (create, restore, verify, transactions, drop) are
  recorded for every PostgreSQL test.
- **Tests.** Name validation (including injection strings and protected names); create/drop leaves no scratch DB or role;
  the main database's tables are byte-identical before and after; the scratch role cannot read the main database's tables;
  cleanup after an injected failure; sweeper; corrupted dumps detected on PostgreSQL; SQLite fallback when PostgreSQL is
  unreachable, clearly labelled. PostgreSQL tests run when `DRI_TEST_PG_ADMIN_URL` is set and are skipped otherwise.

## 2. Optimizer correctness

- **One model for both optimizers.** The fixed-strategy comparison inside the parametric search is recomputed with the same
  candidate function, the same cost terms (including priced backup runs) and the same RPO definition, instead of calling the
  three-strategy evaluator with different rules. `backup_restore` gets a `backup_interval_min` parameter (default 60) so its
  backup-run cost is defined; the readiness evaluator keeps using observed backup age for "can we recover now" (unchanged
  behaviour), while planning uses the design interval. Both values are reported.
- **Continuous optimum.** RTO is monotone in the standby fraction, so after the grid search the boundary is refined by
  bisection: the reported optimum is the exact continuous minimum for the replication family, not a grid point.
- **Interpolation sensitivity.** Savings between anchors exist only under the interpolation assumption. The search also runs
  a `conservative` model (no RTO improvement until the next measured anchor is reached) and reports the saving as a range
  `[conservative, linear]`. H2b reports both.
- **Tests.** Anchors reproduce the fixed strategies exactly; cost increases and RTO does not increase with standby fraction;
  the optimum never violates a constraint; an independent brute-force search agrees; loosening a limit never raises the
  optimum cost; infeasible policies return no optimum with reasons.

## 3. Digital-twin accuracy

- **Conformal prediction interval.** In addition to the Monte Carlo interval, the twin reports a split-conformal interval for
  total RTO built from residuals of earlier rehearsals (actual / predicted), which has a finite-sample coverage guarantee under
  exchangeability. Used once at least 10 residuals exist.
- **Probability of success.** `p_success` becomes P(completes and meets RTO and RPO), with RPO uncertainty from calibrated lag
  residuals. Accuracy reports the Brier score and a reliability table (predicted vs observed frequency per bin).
- **Less circular evaluation.** The rehearsal clock and the twin's prior use different distributions; H4 uses cross-validation
  over case groups (calibrate on the other folds, test on the held-out one), and real PostgreSQL restore timings are part of the
  rehearsal's actual duration where available. The README states that the remaining ground truth is synthetic.

## 4. Failover safety

- **Fencing with epochs.** Failover issues a new writer epoch and fences the old primary before cutover (recorded on the primary
  environment: `fenced`, `fence_epoch`, `writer_epoch` on the active side). This works even when the primary is unreachable.
- **Single recovery at a time.** A per-application lock (PostgreSQL advisory lock; process lock on SQLite) plus a check for a
  running execution: a concurrent failover/failback gets HTTP 409.
- **Split-brain detection on failback.** If the fenced primary accepted writes after fencing (`writes_since_fence > 0`, settable
  through the existing out-of-band simulator endpoint), failback aborts with a reconciliation message.
- **Real consistency check.** Failback synchronizes a data snapshot of the recovery side into the primary and verifies it with
  the trust engine (row count, content hash, control total) instead of comparing attributes it has just copied. Failback then
  unfences the primary.
- **Tests.** Concurrent failover → one 409; fencing recorded; split-brain abort; consistency evidence present; existing
  failover/failback tests still pass.

## 5. Reproducible research

- `backend/requirements.lock` with the exact versions in the image; the Dockerfile installs from it. `requirements.txt` stays
  as the loose spec.
- Every research result carries a manifest: code hash, Python and package versions, seeds, parameters, reference time, input
  state hash and a hash of the deterministic part of the results.
- H4 runs over several seed blocks and reports mean and 95% intervals; the experiment script fixes the reference time, writes
  CSV files per hypothesis plus the manifest, and has a `--check` mode that re-runs and compares hashes.
- Tests for the trust engine, dependency analysis, parametric optimizer, digital twin and research reproducibility (these were
  missing from v3.1).

## Verification

Full suite on SQLite, full suite again with PostgreSQL tests enabled against the stack's PostgreSQL, rebuild the stack,
end-to-end checks against the running API, and the experiment script in `--check` mode. Results are reported with the
actual test output. Nothing in this plan uses a paid API or service.
