# DR-Intelligence: Product Requirements Document v3.0

**A Dependency-Aware, Self-Validating and Cost-Optimized Multi-Cloud Disaster Recovery Framework**

| Field | Value |
|---|---|
| Version | 3.0 (consolidates PRD v1.0, Revised PRD v2.0 and the Innovation Proposal) |
| Status | Implemented as a simulation-first MVP in this folder (`backend/`, `frontend/`, `scripts/`) |
| Providers | AWS (primary), Microsoft Azure (recovery), both **simulated** in the MVP |
| Approach | Local-first, simulation-first; real-cloud integration is a later, optional phase |

> **What changed from v1/v2.** v1 assumed real cloud access, and v2 assumed local simulation. v3 adopts v2's free-first scope and fixes the gaps that blocked implementation:
> - defined per-check scoring and the treatment of warnings
> - numeric risk and RPO models
> - an explicit ranking rule
> - strategy-scoped blockers
> - a change-to-check mapping
> - one data model, one API surface, and testable acceptance criteria
>
> Where v1 and v2 disagreed, v2 wins unless this document says otherwise.

---

## 1. Purpose

The product answers three questions for one application:

1. **Can it recover right now?** (readiness score + mandatory blockers)
2. **What could prevent recovery?** (dependency graph, failed checks, recommended actions)
3. **Which recovery strategy satisfies RTO, RPO, budget and risk?** (constraint optimizer with explained rejections)

The answers come with tamper-evident evidence. A server starting is never treated as proof of recovery: an end-to-end test transaction over every critical path must pass.

## 2. Scope

**In the MVP (all implemented)**
- Application registration
- Simulated AWS and Azure environments
- The dependency graph
- Seven-category readiness validation
- Real SHA-256 backup verification
- Twelve failure scenarios on an isolated digital twin
- Three-strategy optimization with cost estimation
- Change-triggered targeted validation, plus drift scan for out-of-band changes
- Approval-gated simulated failover and failback
- Hash-chained evidence
- JSON and PDF reports
- Role-based access with an audit log
- Prometheus metrics
- The dashboard

**Out of scope (unchanged from v2):** paid cloud infrastructure, production failover automation, real cross-cloud replication, zero-downtime/zero-loss guarantees, replacing AWS DRS / Azure Site Recovery, AI/LLM recovery decisions, destructive testing against production.

**Honest limitation:** the MVP demonstrates the decision logic and produces reproducible simulated evidence. It **cannot** prove real AWS-to-Azure recovery. That requires Phase 8 (Section 14).

## 3. Users and roles

| Role | Can do |
|---|---|
| viewer | Read applications, readiness, graph, strategies, simulations, evidence, reports |
| operator | viewer + register applications, edit policy/dependencies, run validation and simulations, make changes, create/verify backups, trigger simulated disasters |
| admin | operator + approve failover/failback, delete applications, read the audit log |

## 4. Domain model

| Entity | Key fields | Notes |
|---|---|---|
| User / ApiToken | username, role, PBKDF2 hash / SHA-256 token hash, expiry | Plain tokens are never stored |
| Application | name, owner, active_site (`primary`/`recovery`) | |
| CloudEnvironment | role, provider, region, account_reference, simulation_mode, attributes | Exactly one primary and one recovery per application |
| Component | key, type, required_config, recovery_vcpu, data_size_gb | Types: compute, database, storage, identity, external_api |
| Resource | component, environment, attributes | One per component per environment; this *is* the simulated provider state |
| Dependency | source, target, criticality | `source depends on target`; critical or optional; cycles rejected |
| RecoveryPolicy | max_rto_min, max_rpo_min, budget (per month), max_risk, currency, pricing | |
| Backup | path, sha256, size_bytes, created_at (recovery point), integrity_status | |
| RecoveryStrategy | type, params | full_standby, warm_standby, backup_restore |
| ValidationRun / ValidationResult | kind (full/targeted), checks_executed/total, results, optimization, state snapshot | Results carry `executed=false` when carried over |
| ReadinessAssessment | score, status, approved, blockers, explanation | |
| SimulationRun | scenario, parameters, reference_time, state_snapshot, predicted_outcome, outcome_hash | Snapshot enables exact replay |
| RecoveryExecution | kind, strategy, status, predicted/actual RTO and RPO, timing_source, steps | |
| ChangeEvent | target, side, change_type, old/new, source (managed/scan), occurred/detected | |
| EvidenceRecord | payload, payload_hash, prev_hash, record_hash | SHA-256 hash chain |
| AuditLog | actor, action, target, outcome | |

**Secrets rule (enforced):** a config key that contains SECRET, PASSWORD, TOKEN, API_KEY, PRIVATE_KEY or CREDENTIAL must have a reference value such as `secret://…`, `ref://…`, `vault://…` or `keyvault://…`. If it holds a literal value, the request is rejected with HTTP 422.

### 4.1 Simulated provider attributes

| Scope | Attribute | Meaning |
|---|---|---|
| Recovery env | `network_up`, `latency_ms`, `available_vcpu` | Connectivity, cross-cloud latency, quota |
| Recovery env | `credential_valid`, `credential_expires_at` | Recovery service principal |
| Recovery env | `required_permissions`, `granted_permissions` | Least-privilege role contents |
| Any resource | `status` (healthy/down), `reachable`, `can_start` | Availability, firewall/route, recovery image present |
| Any resource | `credential_valid`, `credential_expires_at` | Component secret (DB password, API key) |
| Any resource | `config` (map), `config_version` | Deployed configuration |
| Database | `schema_version`, `row_checksum` | Schema and data fingerprint |
| Database (recovery) | `replication_status`, `replication_lag_min` | Replica health |
| Entry component (recovery) | `dns_configured` | Failover DNS record |
| Environments | `serving_traffic` | Set only by the orchestrator |

## 5. Contribution 1: Recovery Readiness Intelligence

### 5.1 Checks

Each check returns `pass`, `warn` or `fail`, plus:
- a `mandatory` flag (a mandatory failure is a **blocker**)
- a `scope`: either `all` strategies or a list of strategy types
- a message, a recommendation, and evidence

| Category | Check | Mandatory | Scope | Fails when |
|---|---|---|---|---|
| backup | `backup.integrity:<c>` | yes | backup_restore | No backup, or the latest file is missing, unreadable, or its SHA-256/size doesn't match |
| backup | `backup.freshness:<c>` | no | backup_restore | warn if latest valid backup age > RPO |
| data | `data.schema:<c>` | yes | full, warm | Recovery replica schema ≠ primary schema |
| data | `data.replication:<c>` | yes if broken | full, warm | Broken = fail; lag > RPO = warn |
| infrastructure | `infrastructure.capacity` | yes | strategies whose failover allocation > available vCPU (`all` if every strategy) | Insufficient quota |
| infrastructure | `infrastructure.startable:<c>` | yes | all | Recovery image/template missing |
| network | `network.environment` | yes | all | Recovery network down |
| network | `network.latency` | no | all | warn if > 200 ms |
| network | `network.dns:<entry>` | yes | all | No failover DNS record for an entry point |
| network | `network.dependency:<s>-><t>` | critical edge only | all | Target down/unreachable in recovery (optional edge = warn) |
| security | `security.service_principal` | yes | all | Invalid/expired (warn if < 7 days left) |
| security | `security.permissions` | yes | all | A required permission is missing |
| security | `security.secret:<c>` | yes | all | Component credential invalid/expired |
| configuration | `configuration.required:<c>` | no | all | A required key is missing on the recovery side |
| configuration | `configuration.drift:<c>` | no | all | warn if config_version differs |
| application | `application.e2e` | yes | all | Synthetic transaction fails on any critical path (optional deps down = warn) |

Failover allocation per strategy = total hosted vCPU × (1 − standby_fraction).

### 5.2 Score

The score is calculated in four steps:

1. **Check points:** pass = 100, warn = 50, fail = 0.
2. **Category score:** the mean of the category's check points.
3. **Overall score:** `R = Σ w_c · S_c / Σ w_c` over categories that have at least one check. Weights: backup 0.15, data 0.20, infrastructure 0.15, network 0.15, security 0.15, configuration 0.10, application 0.10.
4. **Missing categories:** when a category has no checks, its weight is redistributed and the explanation says so.

Bands: 90–100 High, 75–89 Moderate, 50–74 At risk, 0–49 Critical.

**Status rule:** if any blocker has scope `all`, status = **Blocked** and `approved = false`, whatever the score. A blocker that applies only to some strategies (for example, a corrupt backup) removes those strategies but does not block the application.

The weights and thresholds are initial design choices to be calibrated in Phase 10. They are not established values.

## 6. Contribution 2: Dependency-Aware Recovery

- **Graph:** NetworkX DiGraph with `source → target` meaning "depends on". The system rejects self-edges, duplicates and cycles at registration and when an edge is added.
- **Recovery order:** topological order of the reversed graph, tie-broken by component key. **Stages** group components that can recover in parallel.
- **Entry points:** components that nothing depends on.
- **Critical components:** entry points plus everything reachable from them through critical edges.
- **Impact:** for a set of failed components:
  - critical-path ancestors become **unavailable**
  - optional-path-only ancestors become **degraded**
  - application availability = unavailable if an entry point is unavailable, otherwise degraded or available.
- **Blocking:** an unavailable critical dependency in the recovery environment produces a mandatory `network.dependency` failure.

## 7. Contribution 3: Recovery Strategy Optimization

**Objective:** minimize `C_total = C_standby + C_transfer + C_recovery`

**Constraints:**
- `RTO ≤ RTO_max`
- `RPO ≤ RPO_max`
- `C_total ≤ budget`
- `risk ≤ risk_max`
- no blocker whose scope includes the strategy

**Method:** the set of strategies is small and discrete, so an exhaustive filter is exact. Feasible strategies are ranked by (cost, risk, RTO, type). Every violated constraint is reported for every rejected strategy. If nothing is feasible, the decision is `no_feasible_strategy` and nothing unsafe is selected. OR-Tools is not needed until strategies become parametric (for example, sizing standby capacity).

### 7.1 RTO model (minutes)

RTO = sum of planned steps × latency factor, where `latency factor = 1 + max(0, latency_ms − 50) / 500`.

| Strategy | Steps (default minutes) | Default RTO |
|---|---|---|
| Full standby | promote 1 + verify 1 + cutover 1 | 3 |
| Warm standby (25%) | scale 8 + promote 1 + verify 1.5 + cutover 1.5 | 12 |
| Backup restore | provision 10 + data_gb / 2 GB·min⁻¹ + verify 3 + cutover 2 | 35 (40 GB) |

### 7.2 RPO model

- Replication strategies: worst replica lag across databases (unbounded if replication is broken).
- Backup restore: age of the latest *valid* backup across data components (unbounded if none).

### 7.3 Cost model (estimator, not billing)

Pricing inputs are per application and are labelled *illustrative*. Every estimate lists its assumptions.

| Component | Formula |
|---|---|
| Standby | standby_fraction × hosted vCPU × 720 h × vCPU-hour price + data GB × copies × storage price (1 copy for replication, 3 for backups) |
| Transfer | data GB × monthly change ratio (0.5) × transfer price, + data GB × transfer price for backup restore |
| Recovery | hosted vCPU × drill hours (2) × vCPU-hour price × drills per month (1) |

### 7.4 Risk model

`risk = base_risk (10 / 20 / 35) + 5 × warnings + 10 × non-mandatory failures`, counting only results that apply to the strategy. The result is capped at 100.

**Reference result** (Banking API, RTO 15, RPO 5, budget ₹500):

| Strategy | Outcome |
|---|---|
| Full standby | 3 min, ₹1014.7: rejected (over budget) |
| Warm standby | 12 min, ₹285.7: **selected** |
| Backup restore | 35 min / RPO 60: rejected (RTO and RPO) |

These figures match the example in PRD v1 §5.3.

## 8. Supporting capabilities

### 8.1 Failure simulation (digital twin)

Each scenario runs on a **deep copy** of the application state, so persisted state never changes. Backup corruption is carried out for real on a sandbox copy of the backup file, and the checksum check really detects it.

Each run stores the full state snapshot and reference time. `POST /simulations/{id}/replay` re-runs the scenario and compares SHA-256 outcome hashes to prove reproducibility.

| Scenario | Default parameters | Expected decision (reference app) |
|---|---|---|
| aws_region_outage | none | Approvable (warm standby) |
| primary_service_failure | component=first compute | Approvable |
| database_failure | side=primary (or recovery/both) | primary: Approvable; recovery: Blocked |
| network_interruption | side=recovery | Blocked |
| high_latency | 300 ms | No feasible strategy (warm RTO 18 > 15) |
| invalid_credentials | target=recovery_env | Blocked |
| missing_dns | first entry point | Blocked |
| replication_delay | 20 min | No feasible strategy (RPO) |
| capacity_shortage | 4 vCPU | No feasible strategy (full standby fits but is over budget) |
| auth_outage | side=both | Blocked |
| backup_corruption | first database | Approvable (backup restore rejected only) |
| missing_configuration | first compute, first key | Blocked (e2e fails) |

All simulated outputs carry `simulated: true` and the label "SIMULATED: predicted outcome…".

### 8.2 Change-triggered validation

1. **Managed change:** `PATCH /resources/{id}` or `/environments/{id}`. The system computes an attribute diff and stores a `ChangeEvent`.
2. **Planning:** each changed attribute is mapped to the check categories it can invalidate (below). Affected components = the changed component plus every component that depends on it (graph ancestors). An environment change affects all components and the environment-level checks.
3. **Execution:** only the selected checks run. All other results are carried over from the previous run with `executed=false`. Readiness and optimization are recomputed and new evidence is stored.
4. **Unknown attributes** trigger every category (safe default). `application.e2e` always re-runs.
5. **Continuous validation (Docker stack):** Celery beat runs the drift scan for every application every 60 s and a full validation every 15 min. Out-of-band changes are found with no user action, and detection latency is bounded by the scan interval.
6. **Out-of-band changes:** `PATCH /simulator/{kind}/{id}` changes state without notifying the system, like an edit in the cloud console. `POST /applications/{id}/changes/scan` compares the current state with the last validation snapshot and validates the changes it finds. Detection latency for scanned changes is bounded by the previous validation time.

| Attribute | Categories |
|---|---|
| credential_valid, credential_expires_at, granted/required_permissions | security |
| dns_configured, network_up, reachable | network |
| latency_ms | network, data |
| schema_version, replication_lag_min, replication_status | data |
| status | infrastructure, network |
| can_start, available_vcpu | infrastructure |
| config, config_version | configuration |
| new backup | backup |

### 8.3 Controlled failover and failback (simulated)

**Failover** requires the admin role and `confirm=true` (HTTP 403 / 400 otherwise), and the app must currently be on primary. The steps are:

1. Record the event.
2. Run a full validation (readiness, dependencies, recovery point, optimizer), persisted as evidence.
3. **Safety gate:** if the result is anything other than `RECOVERY_APPROVABLE`, the execution is `rejected` and nothing changes.
4. Run the selected strategy's steps in dependency order. Restore steps really copy the backup into a sandbox and SHA-256 verify it.
5. Run an application-level verification. If it fails, the execution is `aborted` and traffic is **not** redirected.
6. Perform the DNS cutover and set `active_site=recovery`.
7. Record evidence.

**Failback** follows the same gates:

1. Check that the primary is stable (aborted otherwise).
2. Validate the primary's critical paths.
3. Synchronize data back to the primary.
4. Run a consistency check (checksums and schema).
5. Record the approval.
6. Move traffic back.
7. Verify the service.
8. Record evidence.

**Timing honesty:** "actual" durations come from a *simulated clock*: predicted duration × a deterministic per-step variance in [0.90, 1.25]. They are labelled `timing_source=simulated_clock`. Real sandbox wall-clock time for restore steps is recorded separately. RTO prediction error = actual − predicted.

### 8.4 Evidence and reports

- Every validation, simulation, backup verification and recovery execution appends an `EvidenceRecord`.
- Record hash = SHA-256(previous hash, payload hash, type, reference, result, application, timestamp).
- `GET /evidence-chain/verify` recomputes the chain and reports the first tampered record.
- Validation and execution reports are available as JSON and PDF. Both carry a simulation banner, recovery points, failed checks, recommendations, the strategy comparison, the decision and the evidence hash.

## 9. Functional requirements and where they are implemented

| ID | Requirement | Priority | Implementation |
|---|---|---|---|
| FR-01 | Register applications | Must | `POST /api/applications`, Register page |
| FR-02 | Primary and recovery environments | Must | `CloudEnvironment` (exactly one of each) |
| FR-03/04 | RTO, RPO, budget, risk policy | Must | `PUT /applications/{id}/policy` |
| FR-05/06 | Simulated AWS/Azure resources | Must | `Resource.attributes` per environment |
| FR-07/08 | Dependencies and graph | Must | `/dependencies`, `/graph`, Dependencies tab |
| FR-09/10 | Backup metadata and SHA-256 | Must | `POST /backups`, `POST /backups/{id}/verify`, `backup.integrity` |
| FR-11/12 | Infrastructure and dependency validation | Must | Section 5.1 |
| FR-13/14 | Readiness score and blockers | Must | Section 5.2 |
| FR-15 | Failure simulation | Must | `POST /applications/{id}/simulations` |
| FR-16 | Estimate RTO and data loss | Must | Sections 7.1–7.2 |
| FR-17/18 | Compare and optimize three strategies | Must | Section 7 |
| FR-19/20 | Evidence and history | Must | Evidence & history tab |
| FR-21/22 | Change detection and targeted validation | Should | Section 8.2 |
| FR-23/24 | Simulated failover and failback | Should | Section 8.3 |
| FR-25 | Real AWS/Azure integration | Future | Phase 8: replace the simulated adapter |

## 10. Non-functional requirements

| Category | Requirement | How it is met |
|---|---|---|
| Security | Least privilege, no secrets in code/DB/frontend | RBAC; secret-reference rule; dummy simulated credentials; PBKDF2 + hashed tokens; binds to 127.0.0.1 |
| Reliability | Failed checks never treated as passed | Blockers override the score; unknown changes run all checks |
| Explainability | Every score and decision explained | Per-category explanation; per-constraint rejection reasons |
| Auditability | Timestamps, history, evidence | Audit log + hash-chained evidence |
| Portability | Provider logic separate | Engines work only on the provider-neutral `AppState` |
| Safety | Explicit approval for impactful actions | admin + `confirm=true`; safety gate; no cutover before verification |
| Reproducibility | Same input, same output | Deterministic engines; snapshot replay with hash comparison |
| Cost control | No paid infrastructure | `docker compose up` locally; no cloud account needed |

## 11. Technology (as built)

| Layer | Choice | Change from v2 and why |
|---|---|---|
| Backend | Python 3.11+ / FastAPI | Same |
| Graph | NetworkX | Same |
| Optimizer | Deterministic exact filter | OR-Tools deferred (unnecessary for 3 discrete options) |
| Database | PostgreSQL 16 (Docker stack); SQLite for local runs | Same as v2; SQLite kept as a no-Docker fallback. Tests pass on both |
| Jobs | Celery + Redis: async validation jobs, scheduled drift scan (60 s) and full validation (15 min) | Same as v2. Local mode runs validations in-process |
| Provider simulation | Python simulated provider state | Moto/LocalStack/Azurite optional for Phase 8 |
| Reports | ReportLab PDF + JSON | Same |
| Monitoring | Prometheus scrapes `/metrics` (DB-derived gauges); Grafana OSS with a provisioned dashboard | Same as v2 |
| Frontend | React 18 + Vite + React Flow (@xyflow/react) | Same |
| Containers | Docker Compose: postgres, redis, api, worker, beat, prometheus, grafana | Same as v2 |
| Tests | pytest (48 tests, SQLite and PostgreSQL) + Playwright UI smoke test + `scripts/stack_check.py` | Same |

## 12. API summary (all under `/api`; OpenAPI at `/docs`)

| Area | Endpoints |
|---|---|
| Auth | `POST /auth/login`, `POST /auth/logout`, `GET /auth/me` |
| Applications | `GET/POST /applications`, `GET/DELETE /applications/{id}` (delete needs admin + confirm), `PUT /applications/{id}/policy`, `POST /applications/{id}/components`, `POST/DELETE /applications/{id}/dependencies`, `GET /applications/{id}/graph` |
| Backups | `POST /applications/{id}/backups`, `POST /backups/{id}/verify` |
| Validation | `POST /applications/{id}/validate`, `GET /applications/{id}/readiness`, `GET /applications/{id}/validation-runs`, `GET /validation-runs/{id}`, `GET /validation-runs/{id}/report?format=json\|pdf`, `POST /applications/{id}/optimize` (dry run) |
| Simulation | `GET /scenarios`, `POST /applications/{id}/simulations`, `GET /simulations/{id}`, `POST /simulations/{id}/replay` |
| Changes | `PATCH /resources/{id}`, `PATCH /environments/{id}`, `PATCH /simulator/{resource\|environment}/{id}`, `POST /applications/{id}/changes/scan`, `GET /applications/{id}/changes`, `GET /change-matrix` |
| Recovery | `POST /applications/{id}/simulator/disaster`, `POST /applications/{id}/simulator/restore-primary`, `POST /applications/{id}/failover`, `POST /applications/{id}/failback`, `GET /executions/{id}[/report]` |
| Evidence | `GET /applications/{id}/evidence`, `GET /evidence/{id}`, `GET /evidence-chain/verify`, `GET /audit` (admin) |

## 13. Acceptance criteria (each has an automated test in `backend/tests/test_acceptance.py`)

| ID | Criterion | Pass condition |
|---|---|---|
| AC-01 | An application can be registered | 201; 5 components, 2 resources each, 3 strategies, 1 verified-format backup; invalid refs, cycles and duplicates rejected |
| AC-02 | Primary and recovery environments are configured | aws primary, azure recovery, `simulation_mode=true` |
| AC-03 | Dependencies form a graph | Order puts database and auth before api before frontend; payment is not critical; cycles get 422 |
| AC-04 | Critical dependency failure is detected | Recovery-side database failure → `network.dependency:api->database` blocker; database, api, frontend unavailable |
| AC-05 | A mandatory failure blocks approval | Invalid database credential → score ≥ 75 yet status Blocked; every strategy infeasible |
| AC-06 | Readiness is explained | 7 category explanations; every non-pass result has a recommendation |
| AC-07 | Three strategies are compared | Warm standby selected; full standby rejected for budget |
| AC-08 | RTO/RPO violations are rejected | Backup restore rejected for RTO and RPO; replication delay rejects replication strategies for RPO |
| AC-09 | No-feasible case is reported | Budget 50 → `no_feasible_strategy`, `NO_FEASIBLE_STRATEGY` |
| AC-10 | Scenarios are reproducible | Replay hash equals the original for 3 scenarios |
| AC-11 | Backup integrity produces evidence | Verify gives valid plus an evidence record; corruption is detected via SHA-256 and backup restore is rejected |
| AC-12 | Reports contain failed checks | JSON lists failed checks and recommendations; PDF starts with `%PDF-` |
| AC-13 | Changes trigger relevant validation | Auth credential change runs 2 of 30 checks (security + application only); out-of-band schema change found by scan |
| AC-14 | Runs with no paid cloud and no secrets | Every config value is a `ref://`; literal secret gets 422 |
| AC-15 | Simulated vs actual is distinguished | Simulation label; `timing_source=simulated_clock`; report banner |

Additional tests cover all 12 scenarios, the full failover and failback cycle, failover rejection when blocked, backup-restore failover with sandbox checksum verification, isolation of simulation state, RBAC, evidence tamper detection, and metrics.

## 14. Roadmap

| Phase | Status | Deliverable |
|---|---|---|
| 0–7: design, simulation, backend, readiness, optimizer, simulation, dashboard, change-triggered validation | **Done** | This repository |
| 8: real cloud (optional, with a strict budget) | Next | Replace the simulated provider with Boto3/Azure SDK adapters that fill the same `Resource.attributes`; read-only discovery first; least-privilege roles; real billing data for cost |
| 9: controlled real automation | Later | Sandbox-only real failover/failback with measured (not simulated) RTO |
| 10: research evaluation | Started | `scripts/run_experiments.py`; extend with real measurements and baselines |

## 15. Research plan

**Research question:** Can a dependency-aware recovery assurance and optimization framework improve the reliability and cost efficiency of multi-cloud DR by continuously validating readiness and selecting strategies under RTO, RPO, cost and risk constraints?

**Hypotheses (to test, not established):**
- **H1:** dependency-aware validation finds failures that infrastructure health monitoring misses.
- **H2:** constraint-based selection lowers cost while meeting RTO/RPO.
- **H3:** change-triggered validation finds plan-breaking changes sooner and with fewer checks.

**Current simulated evidence** (`python scripts/run_experiments.py`, reference workload):
- **H1:** an infrastructure-health-only baseline would approve recovery in 6 of 12 scenarios that DR-Intelligence blocks or rejects (credentials, DNS, configuration, latency, replication lag, capacity).
- **H2:** where recovery was approvable, warm standby was selected at ₹285.7/month against ₹1014.7 for always-full-standby (illustrative pricing).
- **H3:** targeted validation ran 33 checks against 240 for full validation (86% fewer) across 8 change types, and found identical blockers and decisions in 8 of 8.

These are simulation results on one small workload. They must be repeated against real AWS/Azure resources and a documented baseline (for example, AWS DRS or Azure Site Recovery configured for the same workload) before any claim is made. Report simulated and measured results separately.

**Defensible claims:** "Under a defined test setup, the method detected specific recovery blockers, selected a feasible strategy and achieved quantified results compared with a documented baseline." Do **not** claim that competitors lack a capability without checking their documentation or testing it.

## 16. Risks

| Risk | Mitigation in v3 |
|---|---|
| Simulation overconfidence | Every simulated output is labelled; simulated-clock timings; Phase 8 required for real claims |
| Weighted score hides failures | Blockers override the score; scoped blockers are listed separately |
| Incomplete dependency graph | Cycle validation; e2e check over critical paths; discovery planned for Phase 8 |
| Unsafe automation | admin + confirm; safety gate; verification before cutover; failback stability gate |
| Cost estimate error | Assumptions printed with every estimate; pricing editable per application |
| Evidence tampering | SHA-256 hash chain with a verification endpoint |
| Scope creep | Three core contributions; everything else is a supporting capability |

## 17. v3.1 additions (closing the gaps against the research proposal)

| Gap in v3.0 | v3.1 implementation | Where |
|---|---|---|
| Recovery trust stopped at file checksums; "test transaction" was attribute-based | Backup dumps carry a source manifest (row count, rows SHA-256, control total, last committed time). The restore test restores the dump into an isolated SQLite database with constraints, verifies it against the manifest and runs three SQL test transactions (read, balanced transfer, write), each rolled back. New mandatory check `backup.restore_test:<key>` (scope backup_restore); the backup-restore failover step aborts if it fails; actual RPO is measured from the restored data. | `engine/trust.py`, `engine/checks.py`, `orchestrator.py`, `POST /backups/{id}/restore-test` |
| No silent-corruption case | Scenario 13 `silent_backup_corruption` (truncated / altered row, checksum recorded after the damage) | `engine/simulator.py` |
| Dependencies were declared only | Discovery from configuration evidence; undeclared edges raise `configuration.dependency:<s>-><t>`; single points of failure, blast radius, time-weighted critical path, what-if impact of any failed set | `engine/depanalysis.py`, `GET /applications/{id}/dependency-analysis`, `POST /applications/{id}/impact` |
| Optimization compared three fixed labels | Parametric search over standby fraction (0–1, step 0.01) and backup interval; same constraints; exact on the grid; binding constraint, marginal cost per RTO minute, Pareto front, RTO sensitivity, what-if policy, apply optimum | `engine/paramopt.py`, `POST /applications/{id}/optimize/parametric` |
| Scenario simulation was not a digital twin | Twin = observed-state model + compound scenarios (≤ 4) + Monte Carlo prediction (RTO p10/p50/p90, P(RTO ≤ max)); sandbox rehearsal of every plan against the true state; hidden faults that only the truth contains; prediction-vs-actual comparison; calibration from rehearsals and failover drills; pairwise compound-failure matrix | `engine/twin.py`, `/applications/{id}/twin/*`, table `twin_runs` |
| Research evaluation lacked baselines for the new claims | H2b (parametric vs fixed over 28 policies), H4 (twin accuracy, uncalibrated vs calibrated, out-of-sample, bootstrap CI), H5 (checksum vs restore test) | `engine/research.py`, `scripts/run_experiments.py` |

### v3.2 additions

| Area | Addition | Where |
|---|---|---|
| Data reconciliation | Transaction ledger (txn_id + sequence) on both sides; missing / extra / duplicate / altered transactions, balances, latest commit, data-loss window vs RPO; failback blocked until orphaned and split-brain transactions are replayed; fencing enforced on the write path (fenced node or stale epoch → 409) | `engine/reconcile.py`, `ledger.py`, `/ledger/*`, `/reconcile` |
| Orchestration | Checkpointed state machine, per-step timeout and retry, reversible/irreversible steps, compensation, `ROLLED_BACK` vs `MANUAL_INTERVENTION`, resume/abandon | `orchestrator.py`, `POST /executions/{id}/resolve` |
| Fault injection | 7 runtime fault types (modelled, deterministic) | `engine/faults.py`, `GET /runtime-faults` |
| Sensitivity | What-if policy, one-at-a-time sweeps with breakpoints, RTO x RPO x budget grid | `engine/sensitivity.py`, `POST /optimize/sensitivity` |
| Explainability | Decision record in every optimization | `optimizer.decision_record` |
| Twin evaluation | Unseen fault types, calibration curve, unseen-failure probability fed by objective misses; measured restore timings reported separately | `engine/research.py`, `engine/twin.py` |

**Still not implemented:** real AWS/Azure integration (Phase 8). The twin's ground truth is the simulated clock plus chosen hidden faults, so H4 measures the method on a defined test setup, not real-world prediction accuracy. Failback data consistency still compares replica attributes, not restored data.
