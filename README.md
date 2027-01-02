<p align="center">
  <a href="https://github.com/Shrutisadgir021/DRIT"><img src="docs/images/header/wordmark.svg" alt="DR-Intelligence" width="460"></a>
</p>

<p align="center">
  <img src="docs/images/header/works-with.svg" alt="Works with FastAPI, PostgreSQL 16, React 18, Celery and Redis, Docker Compose, Prometheus and Grafana" width="760">
</p>

<p align="center">
  <a href="https://github.com/Shrutisadgir021"><b>Shruti Sadgir</b></a> · Multi-cloud disaster recovery research · Designed and built by <b>Shruti Sadgir</b>
</p>

<h3 align="center">Most disaster recovery plans are tested only when the disaster happens. DR-Intelligence proves, before it happens, that an application can recover within its RTO and RPO, and recovers it safely when it does.</h3>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-Apache%202.0-0B1F3A" alt="License: Apache 2.0"></a>
  <a href="https://github.com/Shrutisadgir021/DRIT/releases/latest"><img src="https://img.shields.io/github/v/release/Shrutisadgir021/DRIT?label=version&color=C9A227" alt="Version"></a>
  <img src="https://img.shields.io/badge/python-3.12-0B1F3A" alt="Python 3.12">
  <a href="https://github.com/Shrutisadgir021/DRIT/actions/workflows/ci.yml?query=branch%3Amain"><img src="https://github.com/Shrutisadgir021/DRIT/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI"></a>
  <a href="#verification-record"><img src="https://img.shields.io/badge/tests-211%20passed-2E8B57" alt="211 tests passed"></a>
  <a href="#12-for-developers"><img src="https://img.shields.io/badge/coverage-91%25-2E8B57" alt="Test coverage 91 percent"></a>
  <a href="https://shrutisadgir021.github.io/DRIT/"><img src="https://img.shields.io/badge/website-project%20page-C9A227" alt="Website"></a>
  <a href="https://shrutisadgir021.github.io/DRIT/demo/"><img src="https://img.shields.io/badge/live%20demo-recorded%2C%20read--only-2E8B57" alt="Live demo (recorded, read-only)"></a>
  <a href="https://codespaces.new/Shrutisadgir021/DRIT"><img src="https://github.com/codespaces/badge.svg" alt="Open in GitHub Codespaces" height="20"></a>
  <img src="https://img.shields.io/badge/runs%20on-Docker%20%C2%B7%20Windows%20%C2%B7%20Linux%20%C2%B7%20macOS-0B1F3A" alt="Runs on Docker, Windows, Linux and macOS">
  <a href="experiments/results.md"><img src="https://img.shields.io/badge/research-H1%E2%80%93H5%20reproducible-C9A227" alt="Research H1 to H5, reproducible"></a>
  <img src="https://img.shields.io/badge/cost-free%20%C2%B7%20no%20cloud%20account-0B1F3A" alt="Free, no cloud account needed">
</p>

<p align="center">
  📄 <b>Specification:</b> <a href="DR-Intelligence_PRD_v3.md">DR-Intelligence PRD v3</a> · <a href="DR_Intelligence_Innovation_Proposal.pdf">Innovation proposal (PDF)</a> · <a href="docs/IMPROVEMENT_PLAN.md">v3.2 improvement plan</a> · <a href="experiments/results.md">Experiment results</a><br>
  📘 <b>Guides:</b> <a href="RUN_GUIDE.md">Run guide</a> · <a href="DEVELOPER_GUIDE.md">Developer guide</a> · <a href="ROADMAP.md">Roadmap</a> · <a href="https://shrutisadgir021.github.io/DRIT/">Project website</a> · <a href="https://shrutisadgir021.github.io/DRIT/demo/">Live demo</a> · <a href="examples/README.md">Examples</a> · <a href="docs/RELATED_WORK.md">Related work (20 papers)</a> · <a href="experiments/real/results.md">Real measurements</a> · <a href="docs/THREATS_TO_VALIDITY.md">Threats to validity</a> · <a href="paper/paper.md">Paper draft</a>
</p>

<p align="center">
  <a href="https://github.com/Shrutisadgir021/DRIT/releases/latest"><img src="docs/images/header/card-release.svg" alt="Latest release: DR-Intelligence 3.2.0" width="300"></a>
  &nbsp;
  <a href="#verification-record"><img src="docs/images/header/card-verified.svg" alt="Verified: 211 of 211 tests pass on PostgreSQL 16" width="300"></a>
</p>

<table>
<tr>
<td width="50%"><img src="docs/images/header/terminal.svg" alt="DR-Intelligence in a terminal: stack start, 211 tests, a PostgreSQL restore test, a failover that stops for manual intervention and resumes, and a reproducibility check" width="100%"></td>
<td width="50%"><img src="docs/images/header/growth.svg" alt="Growth by release: automated tests grew from 61 in v3.1 to 135 and 159; research features from 4 to 9 and 14" width="100%"></td>
</tr>
</table>

<p align="center">
  <a href="https://shrutisadgir021.github.io/DRIT/demo/"><img src="docs/images/demo-tour.gif" alt="A tour of the recorded demo: overview, readiness, dependency graph, strategies, failure simulations, digital twin, drift since approval, failover and evidence" width="100%"></a><br>
  <sub>A tour of the <a href="https://shrutisadgir021.github.io/DRIT/demo/">recorded online demo</a> (read-only replay of a local run).</sub>
</p>

<p align="center">
  <a href="#4-get-started">Quick Start</a> •
  <a href="#3-how-it-works">How It Works</a> •
  <a href="#6-failure-scenarios">Scenarios</a> •
  <a href="#call-for-contributors"><b>Call for contributors</b></a> •
  <a href="#8-digital-twin-and-research">Digital twin</a> •
  <a href="DR-Intelligence_PRD_v3.md">Documentation</a> •
  <a href="experiments/results.md">Research results</a> •
  <a href="#13-roadmap">Roadmap</a> •
  <a href="#15-author-and-licence">License</a>
</p>

<p align="center">
  Every organisation has backups and a DR plan, but nobody can say today whether recovery would work. Backups that cannot be restored,<br>dependencies nobody declared, expired recovery credentials and guessed strategies stay invisible until the day they are needed.<br>DR-Intelligence checks recovery continuously, picks the cheapest plan that meets the RTO and RPO, recovers safely and proves every step.
</p>

<p align="center">
  <a href="https://github.com/Shrutisadgir021/DRIT"><img src="docs/images/dri-hero.svg" alt="DR-Intelligence: a disaster leads to a fenced primary and a pre-check, a safety gate, then promotion of the Azure recovery side or a rollback; every step is written to a hash-chained evidence log" width="100%"></a>
</p>

**Current version: 3.2.0** (transaction-level reconciliation, a recovery state machine with checkpoints, timeouts, retries, compensation and manual intervention, sensitivity analysis, seven runtime fault types and an explainable decision record; v3.2 priorities: PostgreSQL scratch-database restore tests, one cost model for every strategy, conformal intervals for the digital twin, epoch fencing and reproducible experiments; v3.1: restore tests, dependency discovery, parametric strategy search and the digital twin; v3.0: the simulation-first MVP) · [Changelog](CHANGELOG.md) · [Roadmap](#13-roadmap) · [PRD v3](DR-Intelligence_PRD_v3.md) · [Revised PRD v2 (PDF)](DR_Intelligence_Revised_PRD_v2.pdf) · [Innovation proposal (PDF)](DR_Intelligence_Innovation_Proposal.pdf)

DR-Intelligence treats disaster recovery as something to **prove**, not to hope for. The application is modelled as a dependency graph across two clouds (AWS primary, Azure recovery, **both simulated locally**), and every recovery decision goes through the same five steps:

- **validate** readiness with 31 checks, including a real restore test
- **decide** on the cheapest strategy that meets the RTO, RPO, budget and risk
- **execute** recovery as a fenced, checkpointed state machine
- **verify** every transaction on both sides before failback
- **prove** each step in a tamper-evident hash chain

## DR-Intelligence at a glance

<p align="center"><img src="docs/images/dri-architecture.svg" alt="DR-Intelligence at a glance: four ways in (dashboard, REST API, Celery beat, scripts and Prometheus), the pure decision engine from app state through the dependency graph, 31 checks and the readiness gate to a strategy and decision record, the orchestrator that runs every step with timeouts and retries to COMPLETED, ROLLED_BACK or MANUAL_INTERVENTION, and PostgreSQL, scratch databases, the transaction ledger, Redis and monitoring" width="100%"></p>

| | |
|---|---|
| **Validate** recovery readiness with 31 checks over the dependency graph; a blocker stops recovery before anything runs. | **Trust** every backup: it is restored into a throwaway PostgreSQL database and must pass 5 test transactions. |
| **Decide** with a constrained search over fixed and parametric strategies; a decision record says why the plan won. | **Predict** with a digital twin: Monte Carlo prediction, rehearsal against hidden faults, calibration and conformal intervals. |
| **Execute** failover as a fenced state machine with timeouts, retries and compensation; irreversible steps stop for a person. | **Verify** data transaction by transaction; failback waits until both ledgers match, and the measured loss is the real RPO. |

## Call for contributors

> **Now open.** DR-Intelligence is an open research project, and it needs people who run real systems to take it further than a simulation.

DR-Intelligence already models one complete reference application (a banking API with frontend, backend, authentication and accounts database) across two simulated clouds, with 13 failure scenarios, 7 runtime fault types, a transaction ledger and five reproducible research hypotheses. The decision logic is pure Python and fully tested, so each new scenario, check or integration can be added without touching the rest.

### Who should contribute

| You are | You bring |
|---|---|
| **Python or full-stack developer** | New checks in `backend/dri/engine/`, dashboard pages, tests and fixes |
| **SRE, DevOps or cloud engineer** | The real failure modes, recovery steps and limits you see in production |
| **Faculty, Ph.D. scholar or student team** | A hypothesis to test, an experiment, a teaching case or a paper |
| **Company or startup** | A recovery runbook you already follow, modelled and validated in the open |

### Contributions we want next

None of these is covered yet. You can also propose your own.

| Contribution | Area | What it adds | Difficulty |
|---|---|---|---|
| External anchoring of the evidence chain | Accountability | Publish the chain head to an external, append-only store so a database admin cannot rewrite history | medium |
| AWS adapter (read-only first) | Cloud integration | Read real backups, replicas, IAM roles and DNS records into the application state | high |
| Azure adapter (read-only first) | Cloud integration | The same for the recovery side | high |
| OS-level fault injection in a sandbox | Testing | Real latency, packet loss and slow disks in isolated containers, measured against the modelled effects | high |
| Kubernetes workloads | Modelling | Deployments, persistent volumes and ingress as components with their own checks | medium |
| Message queues | Modelling | Kafka or RabbitMQ topics with consumer lag as a replication-style RPO check | medium |
| Active-active topologies | Strategy | A fourth strategy family with conflict handling in the ledger | high |
| Measured price inputs | Cost | Load prices from free, public price lists instead of the illustrative inputs | low |
| More reference applications | Scenarios | An e-commerce or healthcare app with its own dependency graph and scenarios | medium |

### What a complete contribution includes

Every contribution follows the layout the project already uses, and CI-style checks run it:

```
backend/dri/engine/<module>.py   pure decision logic: no database access, deterministic for a given input
backend/dri/<module>.py          API, persistence or orchestration, if needed
backend/tests/test_<topic>.py    tests that assert the new behaviour's own values, on SQLite and PostgreSQL
frontend/src/tabs/<Tab>.jsx      dashboard view, if the feature has one
docs/ or README.md               what it does, what it measures, and what is simulated
CHANGELOG.md                     one entry under the next version
```

**Acceptance checklist.** A pull request is ready to merge when:

- [ ] `python -m pytest -q` passes on SQLite, and on PostgreSQL with `DRI_TEST_PG_ADMIN_URL` set
- [ ] restore tests leave **0** scratch databases and **0** scratch roles, and the main `dri` database is untouched
- [ ] `python scripts/run_experiments.py --check` still reports identical results (or the change explains why they moved)
- [ ] every new number is labelled **simulated** or **measured**, and simulated results never claim to predict real cloud recovery
- [ ] the change uses no paid service and no API key
- [ ] irreversible recovery steps are never reversed automatically, and two writers are never active at once
- [ ] `CHANGELOG.md` has an entry

### How to take part

1. **Propose:** open an [issue](https://github.com/Shrutisadgir021/DRIT/issues/new) describing the failure mode, check or integration, what it measures and how it will be tested.
2. **Agree the scope:** the maintainer replies on the issue to confirm the scope and the data.
3. **Build:** fork the repo and follow [CONTRIBUTING.md](CONTRIBUTING.md).
4. **Submit:** open a pull request with the checklist above and the test summary.
5. **Ship:** merged contributions are listed in the [Changelog](CHANGELOG.md), with the contributors credited by name.

All contributions are released under the [Apache License 2.0](LICENSE).

## Contents

**Now open:** [Call for contributors](#call-for-contributors)

1. [Objective](#1-objective)
2. [Design principles](#2-design-principles)
3. [How it works](#3-how-it-works)
4. [Get started](#4-get-started)
5. [Learn by example](#5-learn-by-example)
6. [Failure scenarios](#6-failure-scenarios)
7. [Recovery, step by step](#7-recovery-step-by-step)
8. [Digital twin and research](#8-digital-twin-and-research)
9. [The validation engine](#9-the-validation-engine)
10. [Safety and runtime guarantees](#10-safety-and-runtime-guarantees)
11. [REST API](#11-rest-api)
12. [For developers](#12-for-developers)
13. [Roadmap](#13-roadmap)
14. [Repository layout](#14-repository-layout)
15. [Author and licence](#15-author-and-licence)

## 1. Objective

<p align="center"><img src="docs/images/sections/01-objective.svg" alt="Ten objectives of DR-Intelligence" width="100%"></p>

### Main objective

**To answer, continuously and with evidence, whether an application can recover within its RTO and RPO, and to recover it safely when it must.** DR-Intelligence does this by modelling the application as a dependency graph across two clouds, validating it with checks that include a real restore, choosing the cheapest strategy that meets every constraint, and running recovery as a state machine that never leaves two writers active and never blindly undoes an irreversible step.

### Basic objectives

| No. | Objective | What it means in DR-Intelligence |
|---|---|---|
| 1 | Dependency-aware | Recovery order, single points of failure and blast radius come from the dependency graph, including edges discovered from configuration keys (`DB_URL` → database, `JWT_*` → identity). |
| 2 | Self-validating | 31 checks run on every change, every 15 minutes (Celery beat) and before every failover, not only at the annual DR test. |
| 3 | Trusted backups | A backup counts only if it restores into an isolated database, matches its source manifest and passes 5 test transactions. |
| 4 | Cost-optimal | The cheapest plan that meets RTO, RPO, budget, risk and capacity, from three fixed strategies and a parametric search. |
| 5 | Safe failover | Epoch-based fencing on the write path, one recovery at a time, checkpoints, timeouts, retries and compensation. |
| 6 | Correct data | Every transaction is compared on both clouds; failback is refused until orphaned and split-brain writes are replayed. |
| 7 | Explainable | A decision record for every validation: what was considered, which limits held or failed, why this plan, and what would change it. |
| 8 | Honest uncertainty | Conformal prediction intervals and a Brier score for the twin; simulated and measured numbers are always labelled. |
| 9 | Reproducible | Pinned dependencies, fixed seeds, CSV exports, a manifest and a results hash checked on a fresh database. |
| 10 | Free and local | Open-source components only; the whole stack runs on one PC with Docker. No cloud account, API key or paid service. |

## 2. Design principles

<p align="center"><img src="docs/images/sections/02-principles.svg" alt="Six design principles" width="100%"></p>

- **Evidence before approval.** A backup, a replica or a credential is trusted only after a check has proved it. A checksum is not a restore.
- **The stricter constraint wins.** A plan must meet RTO, RPO, budget, risk and capacity at the same time; failing one rejects it, and the record says which.
- **Never two writers.** Before promotion the old primary is fenced with a new writer epoch, and writes with a stale epoch are rejected (HTTP 409).
- **Never blindly undo.** Steps before an irreversible one are compensated; after replica promotion or DNS cutover a failure stops in `MANUAL_INTERVENTION` for a person to decide.
- **Measure, do not assume.** The actual RPO comes from the transaction ledger, and the twin's intervals come from its own measured errors.
- **Same input, same result.** Decision logic is pure functions; experiments are seeded, hashed and re-run on a fresh database to prove it.

## 3. How it works

<p align="center"><img src="docs/images/sections/03-how-it-works.svg" alt="One loop from trigger to proof: trigger, validate, decide, execute, verify, prove; rehearsals and drills calibrate the digital twin" width="100%"></p>

1. **Trigger.** A configuration change, the 15-minute schedule or a disaster event starts the loop. Out-of-band changes are caught by a drift scan every 60 seconds.
2. **Validate.** The application state is collected, the dependency graph is built and 31 checks run. Any blocker gives `RECOVERY_BLOCKED`.
3. **Decide.** Full standby, warm standby and backup restore, plus a parametric search over standby size and backup interval, are filtered by every constraint. The cheapest feasible plan wins.
4. **Execute.** `PRE_CHECK → FENCE_PRIMARY → PREPARE_CAPACITY → RESTORE_DATA → START_SERVICES → RUN_HEALTH_TESTS → SWITCH_TRAFFIC`.
5. **Verify.** The ledger is reconciled transaction by transaction; the measured data loss becomes the actual RPO.
6. **Prove.** Every step is written to the evidence chain; PDF and JSON reports are generated from it.

### What's new in v3.2: verifiable recovery

<p align="center"><img src="docs/images/sections/12-whats-new.svg" alt="What's new in v3.2: reconciliation, state machine, sensitivity, fault injection, decision record" width="100%"></p>

Recovery tools usually stop at "the failover completed". That says nothing about whether every transaction survived, whether the old primary kept accepting writes, or what happens when a step fails half-way. Version 3.2 makes each of those questions something the system answers itself.

| Feature | Where | What it does |
|---|---|---|
| Transaction reconciliation | `GET /api/applications/{id}/reconcile` | A 10,000-transaction ledger over 200 accounts on both clouds, each transaction with a `txn_id` and a sequence number. Reports missing, extra, duplicate and altered transactions, per-account balance differences, whether the latest commit is present, and the data-loss window against the RPO. |
| Failback guard | `POST /api/applications/{id}/failback` | Refuses to run while the primary holds transactions the recovery side lacks: *orphaned* (committed before the fence, never replicated) or *split-brain* (written after it). An admin replays them (`POST /ledger/replay`), then failback requires identical ledgers. |
| Fencing on the write path | `POST /api/applications/{id}/ledger/write` | A fenced node, or a client with a stale writer epoch, gets HTTP 409. |
| Recovery state machine | `orchestrator.py` | Every step is checkpointed with a timeout (3× predicted), 3 attempts (back-off 0.5 / 1 / 2 min) and a reversible/irreversible flag. Failures end in `ROLLED_BACK` or `MANUAL_INTERVENTION`. |
| Manual resolution | `POST /api/executions/{id}/resolve` | `retry` resumes from the failed checkpoint; `abandon` keeps the primary fenced and marks recovery databases `reseed_required`. |
| Sensitivity analysis | `POST /api/applications/{id}/optimize/sensitivity` | Current against proposed policy, one-at-a-time sweeps of RTO, RPO and budget with their breakpoints, and a full 9 × 7 × 6 grid. |
| Runtime fault injection | `GET /api/runtime-faults` | Seven modelled faults, deterministic per execution, for drills and the twin. |
| Decision record | `optimization.decision_record` | Inputs, constraints met and violated, reason, margins, stability conditions and the smallest change that would make each rejected strategy win. |

```text
$ POST /api/applications/1/failover {"confirm": true, "faults": {"startup_timeout": "api"}}
  FENCE_PRIMARY ✓  PREPARE_CAPACITY ✓  RESTORE_DATA ✓ (irreversible)  START auth ✓
  ⚠ Start Backend API: timeout, timeout, timeout → MANUAL_INTERVENTION
    'Promote recovery replicas to primary' cannot be undone automatically …
    The primary stays fenced: two writers must never be active at the same time.

$ POST /api/executions/21/resolve {"action": "retry", "confirm": true}
  ✓ COMPLETED · actual RPO 0.0 min (transaction ledger: last transaction on both copies)

$ POST /api/applications/1/ledger/write {"side": "primary", "count": 1}
  ✗ 409 write rejected: primary is fenced at epoch 13 (client epoch None)
```

These outputs come from the live v3.2.0 verification run (see [Verification record](#verification-record)).

### Runtime faults (v3.2)

| Fault | Parameter | Effect in a drill |
|---|---|---|
| `network_latency` | milliseconds | Slows every network-bound step |
| `packet_loss` | percent | Transient step failures that are retried |
| `partial_db_availability` | fraction available | Below 50% there is no quorum: promotion fails |
| `slow_disk` | factor | Slows restore and start-up steps; can exceed the 3× timeout |
| `intermittent_auth` | probability | Random authorization failures, retried |
| `replication_lag` | minutes | True lag behind the primary; raises the actual RPO |
| `startup_timeout` | component | That component never becomes healthy within its timeout |

The effects are **modelled by the orchestrator and the twin, not injected at the OS or network level**: that would need privileged containers, which the project deliberately avoids.

### Earlier releases

**v3.2 priorities 1–5.** Restore tests in an isolated PostgreSQL scratch database with a least-privilege role and guaranteed cleanup (SQLite fallback, clearly labelled); one cost, RPO and risk model shared by fixed and parametric strategies; conformal intervals, Brier score and grouped cross-validation for the twin; epoch fencing, recovery locks and split-brain detection; pinned dependencies, a manifest and `run_experiments.py --check`.

**v3.1.** Backup manifests and restore tests; dependency discovery from configuration with single points of failure, blast radius and critical path; the parametric optimizer with a Pareto front; the digital twin (predict, rehearse with hidden faults, calibrate); experiments H2b, H4 and H5; the *silent backup corruption* scenario.

**v3.0.** The simulation-first MVP: readiness validation over a dependency graph, constrained strategy selection, 12 PRD scenarios, approved failover and failback, the tamper-evident evidence chain, PDF/JSON reports, RBAC and the Docker stack with PostgreSQL, Redis, Celery, Prometheus and Grafana.

## 4. Get started

<p align="center"><img src="docs/images/sections/13-get-started.svg" alt="Quick start: clone, docker compose up, open the dashboard, stack check, 211 tests, experiments with --check" width="100%"></p>

### Try it without installing

| Option | Open it | What you get |
|---|---|---|
| **Recorded demo** | [shrutisadgir021.github.io/DRIT/demo](https://shrutisadgir021.github.io/DRIT/demo/) | The real dashboard, read-only, replaying API responses recorded from a local run ([tools/record_demo.py](tools/record_demo.py)). Nothing runs on a server, so buttons that change state are disabled. |
| **GitHub Codespaces** | [Open in Codespaces](https://codespaces.new/Shrutisadgir021/DRIT) | The full Docker stack in your browser, started by [.devcontainer](.devcontainer/README.md). Uses the free monthly Codespaces hours of whoever opens it. |

### Two ways to run it

| Mode | Start it | What you get |
|---|---|---|
| **Docker stack** (recommended) | `docker compose up -d --build` | PostgreSQL 16, Redis, API, Celery worker and beat, Prometheus and Grafana: the full product with continuous validation |
| **Local** | `cd backend && python -m dri` | SQLite and in-process jobs, for quick runs without Docker |

### Quick start

You need [Docker Desktop](https://www.docker.com/products/docker-desktop/) running.

```powershell
git clone https://github.com/Shrutisadgir021/DRIT.git
cd DRIT
docker compose up -d --build          # 7 services, about 30 s
docker compose ps                     # wait until api and worker show "healthy"
```

| What | URL | Login |
|---|---|---|
| Dashboard | http://127.0.0.1:8000 | admin / admin123 · operator / operator123 · viewer / viewer123 |
| API docs (OpenAPI) | http://127.0.0.1:8000/docs | |
| Grafana | http://127.0.0.1:3000 | admin / admin |
| Prometheus | http://127.0.0.1:9090 | |

On first start the app seeds the **Banking API** reference application (Frontend → Backend API → Accounts Database, plus Authentication Service and an optional Payment API), with RTO 15 min, RPO 5 min and a budget of ₹500 per month.

```powershell
python scripts\stack_check.py                       # 14 end-to-end checks of the stack
python scripts\run_experiments.py --check           # H1–H7 and the reproducibility check
python scripts\ui_smoke.py http://127.0.0.1:8000 .uitest-shots   # click through every page (Playwright)
docker compose logs -f worker beat                  # watch the scheduled drift scan and validation
docker compose stop                                 # stop, keep data
docker compose down -v                              # remove containers AND all data
```

What runs in the background: Celery beat scans every application for drift every 60 seconds and runs a full validation every 15 minutes. Change the intervals with `DRI_DRIFT_SCAN_SECONDS` and `DRI_FULL_VALIDATION_MINUTES` in a `.env` file next to `docker-compose.yml`.

To use other passwords, create that `.env` file **before the first start** (users are created only once):

```
DRI_ADMIN_PASSWORD=your-admin-password
DRI_OPERATOR_PASSWORD=your-operator-password
DRI_VIEWER_PASSWORD=your-viewer-password
POSTGRES_PASSWORD=your-db-password
GRAFANA_ADMIN_PASSWORD=your-grafana-password
```

### Run locally without Docker

Requirements: Python 3.11+, and Node.js 18+ only to rebuild the dashboard (a built copy is in `frontend/dist`). Stop the Docker stack first, because both use port 8000.

```powershell
cd DRIT\backend
python -m pip install -r requirements.txt
python -m dri                                       # then open http://127.0.0.1:8000
```

Reset all data with `Remove-Item -Recurse -Force .\data` in `backend`. Rebuild the dashboard after changing `frontend/src` with `cd frontend; npm install; npm run build`, or run `npm run dev` for live reload on http://localhost:5173.

## 5. Learn by example

<p align="center"><img src="docs/images/sections/14-targeted-checks.svg" alt="12 changes, each checked with 2 to 6 of 31 checks, same blockers" width="100%"></p>

### A five-minute walkthrough

1. Sign in as **admin**, open **Banking API**, then **Run full validation**. You get a readiness score in the high 90s, `RECOVERY_APPROVABLE`, with warm standby selected.
2. **Dependencies:** the graph, the recovery stages (database, auth and payment first, then the API, then the frontend), discovered dependencies and the blast radius of each component.
3. **Strategies:** full standby is rejected for budget, backup restore for RTO, and warm standby wins. The parametric search finds 17.5% standby at ₹212.79, and the sensitivity panel shows what RTO 8, RPO 2 and budget ₹800 would change.
4. **Failure simulation:** try *capacity_shortage*, *backup_corruption* and *invalid_credentials*. Click **Replay** to prove the result is reproducible.
5. **Changes:** pick *Authentication Service · recovery*, then **Rotate (invalidate) recovery credential**. A targeted validation runs 2 of 31 checks and the app becomes **Blocked**. Set it back and apply.
6. **Failover / failback:** **Simulate AWS region outage**, then **Fail over** and watch the step timeline. Create the ledger, write transactions, then **Restore primary** and **Fail back**: reconciliation decides whether failback is allowed.
7. **Evidence & reports:** **Verify chain integrity**, download the PDF reports and read the audit log.

### Every page of the dashboard

<p align="center"><img src="docs/images/sections/11-dashboard.svg" alt="Fifteen dashboard pages, from Overview to Users" width="100%"></p>

### Screenshots

Real screenshots of the running v3.2.0 stack (Docker, PostgreSQL 16), taken with headless Edge.

<table>
<tr>
<td width="50%"><img src="docs/images/screenshots/01-overview.png" alt="Overview: every application's readiness and decision, recent activity from the evidence log" width="100%"><br><sub><b>Overview</b>: readiness, decision and strategy of every application</sub></td>
<td width="50%"><img src="docs/images/screenshots/02-readiness.png" alt="Readiness: score 97.5, category breakdown, blockers and recommended actions, validation checks" width="100%"><br><sub><b>Readiness</b>: score by category, blockers, what to do, every check</sub></td>
</tr>
<tr>
<td><img src="docs/images/screenshots/03-dependencies.png" alt="Dependencies: live graph of Frontend, Backend API, Authentication Service, Accounts Database and Payment API" width="100%"><br><sub><b>Dependencies</b>: live graph with recovery stages and health per cloud</sub></td>
<td><img src="docs/images/screenshots/04-strategies.png" alt="Strategies: full standby rejected for budget, backup restoration rejected for RTO and RPO, warm standby selected" width="100%"><br><sub><b>Strategies</b>: constraint table, rejection reasons and the decision record</sub></td>
</tr>
<tr>
<td><img src="docs/images/screenshots/05-simulations.png" alt="Failure simulation page" width="100%"><br><sub><b>Failure simulation</b>: 13 scenarios with parameters and replay</sub></td>
<td><img src="docs/images/screenshots/06-digital-twin.png" alt="Digital twin page" width="100%"><br><sub><b>Digital twin</b>: predict, rehearse, compare, calibrate</sub></td>
</tr>
<tr>
<td><img src="docs/images/screenshots/07-backups.png" alt="Backups page with restore tests" width="100%"><br><sub><b>Backups</b>: SHA-256 verification and restore tests</sub></td>
<td><img src="docs/images/screenshots/08-recovery.png" alt="Failover and failback: fencing epochs, controlled recovery, transaction ledger" width="100%"><br><sub><b>Failover / failback</b>: fencing, runtime faults, ledger and reconciliation</sub></td>
</tr>
<tr>
<td><img src="docs/images/screenshots/09-evidence.png" alt="Evidence and reports page" width="100%"><br><sub><b>Evidence & reports</b>: history, PDF/JSON reports, chain verification</sub></td>
<td><img src="docs/images/screenshots/10-research.png" alt="Research page with H1 to H5" width="100%"><br><sub><b>Research</b>: H1–H5 on an isolated copy, manifest and CSVs</sub></td>
</tr>
</table>

| Where | What |
|---|---|
| **Overview** | Every application's readiness, decision and strategy; recent activity; validate all now |
| App → **Readiness** | Score by category, blockers, what to do, all checks (including the restore test), PDF/JSON report |
| App → **Dependencies** | Live graph, recovery stages, dependency discovery, single points of failure, critical path, blast radius, what-if impact |
| App → **Strategies** | Constraint table with rejection reasons, cost breakdown, parametric search, decision record, sensitivity |
| App → **Failure simulation** | 13 scenarios with parameters and replay |
| App → **Digital twin** | Up to 4 failures plus hidden faults; predict, rehearse, compare, calibrate; compound-failure matrix |
| App → **Changes & drift** | Managed or out-of-band changes, attribute editor, drift scan, history |
| App → **Backups** | Take a backup, verify its SHA-256, run a restore test |
| App → **Failover / failback** | Disaster injection, runtime faults, fencing, transaction ledger, manual-intervention panel, step timeline |
| App → **Evidence & reports** | Validation history, reports, evidence records, chain verification |
| App → **Research** | H1–H5 on an isolated copy, with the manifest and CSV downloads |
| **System & jobs** · **Users** · **Settings** | Workers, schedule, audit log; users and roles; objectives, pricing and components |

## 6. Failure scenarios

<p align="center"><img src="docs/images/sections/15-scenario-cards.svg" alt="Thirteen failure scenarios with the decision each reaches" width="100%"></p>

`GET /api/scenarios` lists 13 scenarios: the 12 from the PRD and silent backup corruption. Each runs on an isolated copy of the application and can be replayed to prove it is deterministic.

| Scenario | ID | Decision (H1) | Missed by infra-only monitoring |
|---|---|---|---|
| AWS region / service outage | `aws_region_outage` | RECOVERY_APPROVABLE | no |
| Primary application service failure | `primary_service_failure` | RECOVERY_APPROVABLE | no |
| Database failure | `database_failure` | RECOVERY_APPROVABLE | no |
| Network interruption | `network_interruption` | RECOVERY_BLOCKED | no |
| High network latency | `high_latency` | NO_FEASIBLE_STRATEGY | **yes** |
| Invalid or expired credentials | `invalid_credentials` | RECOVERY_BLOCKED | **yes** |
| Missing DNS configuration | `missing_dns` | RECOVERY_BLOCKED | **yes** |
| Replication delay | `replication_delay` | NO_FEASIBLE_STRATEGY | **yes** |
| Recovery-cloud capacity shortage | `capacity_shortage` | NO_FEASIBLE_STRATEGY | **yes** |
| Authentication dependency outage | `auth_outage` | RECOVERY_BLOCKED | no |
| Backup corruption / untrusted recovery point | `backup_corruption` | RECOVERY_APPROVABLE | no |
| Missing recovery configuration | `missing_configuration` | RECOVERY_BLOCKED | **yes** |
| Silent backup corruption (checksum still matches) | `silent_backup_corruption` | caught only by the restore test (H5) | — |

<p align="center"><img src="docs/images/sections/10-scenarios.svg" alt="12 PRD scenarios by decision: 4 approvable, 5 blocked, 3 no feasible strategy; infra-only monitoring would miss 6" width="100%"></p>

### One animated flow per scenario

Each figure is drawn from that scenario's real simulation result: what was injected, which components went down on
each cloud, how many of the 31 checks passed, the decision and why.

<p align="center"><img src="docs/images/scenarios/04-network_interruption.svg" alt="Scenario 4, network interruption: every recovery-side component unreachable, 5 failed checks, RECOVERY_BLOCKED" width="100%"></p>

<details>
<summary><b>All 13 scenario flows</b> (click to expand)</summary>

| # | Scenario | Figure |
|---|---|---|
| 1 | AWS region / service outage | [01-aws_region_outage.svg](docs/images/scenarios/01-aws_region_outage.svg) |
| 2 | Primary application service failure | [02-primary_service_failure.svg](docs/images/scenarios/02-primary_service_failure.svg) |
| 3 | Database failure | [03-database_failure.svg](docs/images/scenarios/03-database_failure.svg) |
| 4 | Network interruption | [04-network_interruption.svg](docs/images/scenarios/04-network_interruption.svg) |
| 5 | High network latency | [05-high_latency.svg](docs/images/scenarios/05-high_latency.svg) |
| 6 | Invalid or expired credentials | [06-invalid_credentials.svg](docs/images/scenarios/06-invalid_credentials.svg) |
| 7 | Missing DNS configuration | [07-missing_dns.svg](docs/images/scenarios/07-missing_dns.svg) |
| 8 | Replication delay | [08-replication_delay.svg](docs/images/scenarios/08-replication_delay.svg) |
| 9 | Recovery-cloud capacity shortage | [09-capacity_shortage.svg](docs/images/scenarios/09-capacity_shortage.svg) |
| 10 | Authentication dependency outage | [10-auth_outage.svg](docs/images/scenarios/10-auth_outage.svg) |
| 11 | Backup corruption / untrusted recovery point | [11-backup_corruption.svg](docs/images/scenarios/11-backup_corruption.svg) |
| 12 | Missing recovery configuration | [12-missing_configuration.svg](docs/images/scenarios/12-missing_configuration.svg) |
| 13 | Silent backup corruption | [13-silent_backup_corruption.svg](docs/images/scenarios/13-silent_backup_corruption.svg) |

<p align="center"><img src="docs/images/scenarios/01-aws_region_outage.svg" alt="Scenario 1, AWS region outage" width="100%"></p>
<p align="center"><img src="docs/images/scenarios/06-invalid_credentials.svg" alt="Scenario 6, invalid credentials" width="100%"></p>
<p align="center"><img src="docs/images/scenarios/07-missing_dns.svg" alt="Scenario 7, missing DNS" width="100%"></p>
<p align="center"><img src="docs/images/scenarios/08-replication_delay.svg" alt="Scenario 8, replication delay" width="100%"></p>
<p align="center"><img src="docs/images/scenarios/10-auth_outage.svg" alt="Scenario 10, authentication outage" width="100%"></p>
<p align="center"><img src="docs/images/scenarios/13-silent_backup_corruption.svg" alt="Scenario 13, silent backup corruption" width="100%"></p>

</details>

## 7. Recovery, step by step

<p align="center"><img src="docs/images/sections/16-failover-sequence.svg" alt="Sequence of one failover across admin, API, orchestrator, AWS, Azure and the evidence chain" width="100%"></p>

A failover is one request from an admin, with a typed confirmation and a reason. Everything after that is decided by the orchestrator, and every step is recorded before the next one starts.

```json
POST /api/applications/1/failover
{ "confirm": true, "reason": "AWS region outage drill", "faults": { "packet_loss": 10 } }
```

<p align="center"><img src="docs/images/sections/04-state-machine.svg" alt="State machine from PRE_CHECK to COMPLETED, with ROLLED_BACK before irreversible steps and MANUAL_INTERVENTION after them" width="100%"></p>

| Guarantee | How |
|---|---|
| Checked before it runs | `PRE_CHECK` runs the full validation; any blocker refuses the failover before a single step |
| One recovery at a time | A process lock, a PostgreSQL advisory lock per application and a check for running or `needs_manual` executions |
| Never two writers | `FENCE_PRIMARY` gives the old primary a new writer epoch; writes with a stale epoch are rejected on the write path |
| Every step bounded | Timeout of 3× the predicted step time, 3 attempts with back-off 0.5 / 1 / 2 min |
| Safe on failure | Before an irreversible step: compensate newest first and lift the fence (`ROLLED_BACK`). After one: compensate later reversible steps only, keep the primary fenced, stop in `MANUAL_INTERVENTION` |
| Data verified | `RUN_HEALTH_TESTS` reconciles the ledger; the measured data-loss window is the execution's actual RPO |
| Failback guarded | Refused on split-brain writes or orphaned transactions until they are replayed and both ledgers are identical |
| Recorded | Every step, attempt and outcome is written to the hash-chained evidence log and the execution report |

<p align="center"><img src="docs/images/sections/05-reconciliation.svg" alt="Reconciliation: 3 missing transactions block failback; after replay 10,103 transactions match on both sides" width="100%"></p>

## 8. Digital twin and research

<p align="center"><img src="docs/images/sections/17-twin-pipeline.svg" alt="Digital twin pipeline: predict and rehearse, then calibrate and evaluate out of sample" width="100%"></p>

The digital twin answers one question before a disaster: *will this plan meet the RTO and RPO?* Then it checks itself.

| Stage | Endpoint | What happens |
|---|---|---|
| Predict | `POST /api/applications/{id}/twin/predict` | Failures are applied to a copy of the monitored state; the same readiness and optimizer pipeline selects a plan; 2,000 Monte Carlo runs per plan give an RTO range and P(success) |
| Rehearse | `POST /api/applications/{id}/twin/rehearse` | Each plan is executed step by step against the *true* state on the same simulated clock as failover, including a real restore and test transactions |
| Compare | `GET /api/applications/{id}/twin/accuracy` | Prediction against rehearsal: TP, FP, TN, FN, RTO error, Brier score, interval coverage |
| Calibrate | automatic | Actual ÷ predicted step times from rehearsals and drills replace the ±15% prior once a step kind has 5 samples; conformal intervals once 10 residuals exist (α = 0.2) |
| Stress | `POST /api/applications/{id}/twin/matrix` | Compound-failure matrix across scenario combinations |

**Hidden faults** change only the true state, so the twin can be wrong and the error is measured: `misreported_replication_lag`, `slow_restore_throughput`, `slow_cloud_provisioning`, `dns_propagation_delay` (`GET /api/twin/hidden-faults`).

<p align="center"><img src="docs/images/sections/07-digital-twin.svg" alt="Digital twin H4: calibration lowers RTO error from 1.908 to 1.315 minutes; conformal 80 percent interval covers 0.9123; unseen fault types only 0.2778 accuracy" width="100%"></p>

### Research hypotheses H1–H7

<p align="center"><img src="docs/images/sections/09-research.svg" alt="Research results H1 to H5 in simulation" width="100%"></p>

`python scripts/run_experiments.py` writes [`experiments/results.md`](experiments/results.md), `results.json`, one CSV per hypothesis and `manifest.json`. These are **simulation results**.

| Hypothesis | Question | Baseline | Result (v3.2.0) |
|---|---|---|---|
| H1 | Does dependency-aware validation catch failures that infrastructure-health monitoring misses? | infra-health-only check | infra-only would approve **6 of 12** scenarios that cannot recover |
| H2 | Does constrained selection lower cost while meeting RTO/RPO? | always full standby | ₹285.7 against ₹1,014.7 per month (full standby is over budget) |
| H2b | Does a parametric search beat choosing among 3 fixed strategies? | best fixed strategy, 28 policies | feasible in **25** vs **22**; cheaper (≥ 1%) in **18 of 22** (linear) or **8 of 22** (conservative) |
| H3 | Does change-triggered validation run fewer checks and find the same blockers? | full validation | **50** checks instead of **372** (86.6% fewer), same blockers in **12 of 12** |
| H4 | How accurate is the twin, and does calibration help out of sample? | uncalibrated twin | RTO error **1.908 → 1.315** min; conformal 80% coverage **0.9123**; Brier **0.1465 → 0.136** |
| H5 | Does a restore test catch backup faults that checksums miss? | checksum only | restore test **4 of 6**, checksum **2 of 6**, 0 false alarms |
| H6 | Does the optimizer beat fixed policies? | always full / warm standby, always backup restore, cheapest | **0** constraint violations in 5,292 cases (full standby: 4,266 cases with a violation); **418.48** cheaper per month than full standby where both are feasible (1,026 cases); never more expensive than a feasible fixed policy |
| H7 | Does the decision logic generalise to applications it was not tuned on? | the Banking API reference | expected decision in **25 of 25** runs on an e-commerce and a SaaS analytics topology (38 of 38 with Banking API); recovery order matches the graph stages on all three |

**Reproducibility.** Every run records the code hash, Python and package versions, database and restore engine, seeds and parameters, and a `results_sha256` that excludes wall-clock fields. `--check` runs everything again on a fresh database and compares: the v3.2.0 run gave identical inputs and results (`d78abc54…`). Measured PostgreSQL restore timings (20 runs) are reported separately, because they vary by machine.

### Real measurements R1–R3 (not simulated)

<p align="center"><img src="docs/images/sections/27-real-failover.svg" alt="Real PostgreSQL failover: median RTO 3.94 s split into detection 3.47 s, promotion 0.16 s and reconnect 0.31 s; failover under injected faults; model versus measured values" width="100%"></p>

[`experiments/real/`](experiments/real/README.md) runs a **real** PostgreSQL 16 primary and streaming replica in throwaway containers, crashes or hangs the primary, promotes the replica and measures what happens. One command reruns it (about 15 minutes): `docker compose -f experiments/real/compose.yaml run --rm --build runner`. Measured on one Windows 11 PC with Docker Desktop, local containers, not a cloud: full tables and raw per-trial data are in [`experiments/real/results.md`](experiments/real/results.md).

| Experiment | Trials | Result (median) |
|---|---|---|
| R1 crash failover | 10 | RTO_db **3.94 s** (detection 3.47 s, promotion 0.16 s, reconnect 0.31 s); **0** acknowledged commits lost (max 1) |
| R2 100 ms latency, both directions | 5 | RTO_db 4.26 s; **30** acknowledged commits lost (22–35) |
| R2 5% packet loss, both directions | 5 | RTO_db 3.97 s; median 0 acknowledged commits lost, but **333** in the worst trial |
| R2 hang (`docker pause`) of the primary | 5 | RTO_db 3.90 s; 0 lost |
| R3 restore of a 995 MiB database | 3 | **11.0 s** (90.5 MiB/s) |

The comparison with the model is the useful part: replica promotion is modelled as **60 s** but took **0.163 s**, failure detection is not modelled but was **88%** of the measured RTO, and restore throughput is modelled at 34.1 MiB/s against **90.5 MiB/s** measured. What these numbers can and cannot show is in [docs/THREATS_TO_VALIDITY.md](docs/THREATS_TO_VALIDITY.md).

### Real-world case studies: GitLab 2017, Facebook 2021, Atlassian 2022

Three real outages are modelled from the companies' own published postmortems and registered as separate applications next to Banking API (ids 2–4 on a fresh stack; [tools/register_case_studies.py](tools/register_case_studies.py)). Every value in [experiments/case_studies/](experiments/case_studies/README.md) cites its source or is labelled as an assumption. DRIT cannot prevent human error; the question is whether it would have shown the recovery gaps in advance. These are **models built from public postmortems, not the companies' real infrastructure, and the project is not affiliated with any of them.** Run: `python scripts/run_case_studies.py --check`.

| Case ([postmortem](https://about.gitlab.com/blog/2017/02/10/postmortem-of-database-outage-of-january-31/), [postmortem](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/), [postmortem](https://www.atlassian.com/blog/atlassian-engineering/post-incident-review-april-2022-outage)) | What DRIT would have reported | What it would have missed |
|---|---|---|
| **GitLab.com database, Jan 2017**: empty pg_dump backups, broken replication, primary data deleted; ~6 h of data lost, ~18 h to restore | **Before:** `backup.integrity` fails (no recovery point), so backup restoration is blocked and the single standby is the only recovery path. **23:00 UTC:** replication fails, so **no feasible strategy**. With the 6-hour-old snapshot registered, DRIT's predicted data loss is **370 min** (about the 6 h actually lost). | Why backups failed (pg_dump 9.2 against 9.6) and that failure e-mails were dropped; WAL retention; re-sync runbooks. Restore time is underestimated: 11.4 h predicted against about 18 h. The first finding assumes DRIT catalogues the pg_dump backups. |
| **Facebook backbone and DNS, Oct 2021**: a maintenance command took down the backbone; DNS withdrew itself; internal tools depended on DNS | **Before:** everything passes. **During:** recovery **blocked**; the dependency model shows DNS and internal tools lost, if those dependencies are declared. The existing `network_interruption` scenario applied to both sites is the backbone-loss drill that had not been run. | Shared fate (both "sites" on one backbone), out-of-band access, the restart load surge, and whether a scenario was ever drilled. |
| **Atlassian site deletion, Apr 2022**: a script deleted 883 sites; restore took up to 14 days; no more than 5 min of data lost | **Before and during:** everything passes and backup restoration is **approved**, with a predicted RTO of **70 min**. | The missing ability to restore many sites with their inter-connected products together. Deletion through a normal API is invisible to DRIT's inputs. DRIT would have approved a restore with a badly wrong time estimate. |

**Result in one line:** DRIT would have exposed GitLab's recovery gap in advance, but not Facebook's or Atlassian's, and the gaps point to missing check types (backup job health, shared fate, group restore tests, drill coverage, logical integrity), listed with the full comparison in [experiments/case_studies/results.md](experiments/case_studies/results.md).

### A real application on real inputs: Gitea on this PC

[`experiments/live/`](experiments/live/README.md) runs a real open-source application, **Gitea 1.27 with PostgreSQL 16**, split over two local "sites": a primary, a streaming replica with a standby Gitea, a real `pg_dump` backup job, a restore-check sandbox and a switchable entry point (Caddy). [`tools/live_collector.py`](tools/live_collector.py) reads the **real** state from the running containers (health, replication role and lag, backup age, size, SHA-256, `pg_restore --list` and a real restore test, configuration, entry-point target) and pushes it into DRIT as the application "Live: Gitea on this PC (real state)". Backups verified outside DRIT are reported through a new `external_backup` attribute, which the backup checks and the RPO prediction now understand. Local containers on one PC, not a cloud.

| Real situation (injected for real) | Expected (fixed before the run) | DRIT decision | Correct? |
|---|---|---|---|
| S0 healthy | approvable, no failing check | approvable, readiness 100 | yes |
| S1a backup job stopped, newest dump older than the 10-min RPO | warn `backup.freshness` | approvable (standby), freshness warning | yes |
| S1b backup job dumps the wrong database (valid archive, no Gitea data) | fail `backup.restore_test` | the real restore test fails; backup restore blocked | yes |
| S2 replication blocked with `tc netem` under real writes (2.1 MB behind after 46 s) | no feasible strategy | no feasible strategy, `data.replication` fails | yes |
| S3 primary PostgreSQL killed / S4 primary Gitea killed | failover stays approvable | approvable | yes |
| S5a entry point pointed at a dead target | no check expected (DRIT is not an availability monitor) | approvable | yes, and a known gap |
| S5b standby Gitea missing its database password | blocked | blocked, `configuration.required` and `application.e2e` fail | yes |

**R4, a real application failover** (5 trials, issues written continuously through the entry point, primary PostgreSQL killed, replica promoted, standby Gitea started, entry point switched): measured median **7.98 s** until the first new issue was accepted again (detection 3.50 s, promotion 0.12 s, Gitea start 3.41 s) and **0** acknowledged issues lost in every trial. DRIT predicted **12 min** and **0 min** for the warm standby it selected: right about data loss, but its default step durations are about 90 times slower than this local failover.

"Correct" above refers to the engine in this repository; the stack image must be rebuilt (`docker compose up -d --build`) to include `external_backup`. Start, stop and delete the live app with the commands in [experiments/live/README.md](experiments/live/README.md).

**Known limit.** On fault types never seen during calibration the twin's decision accuracy is **0.2778** (Brier 0.6794). Hidden faults are by definition invisible to monitoring, so the twin can only express them as uncertainty, not predict them.

## 9. The validation engine

<p align="center"><img src="docs/images/sections/19-validation-pipeline.svg" alt="Validation pipeline: collect, graph, check, score, decide" width="100%"></p>

### The dependency graph

<p align="center"><img src="docs/images/dependency-graph.svg" alt="Dependency graph of the Banking API: Frontend depends on Backend API, which depends on Accounts Database, Authentication Service (critical) and Payment API (optional); recovery stages auth, database, payment, then api, then frontend" width="100%"></p>

### The checks

A full validation runs **31 checks**: the 18 check types below, applied to each component they concern. Each result is `pass`, `warn` or `fail`, with evidence and what to do.

| Check ID | Category | What it verifies |
|---|---|---|
| `backup.freshness` | backup | The latest recovery point is recent enough for the RPO |
| `backup.integrity` | backup | The backup's SHA-256 matches the recorded value |
| `backup.restore_test` | backup | The backup restores into a scratch database, matches its manifest (rows, content hash, control total) and passes 5 test transactions |
| `configuration.required` | configuration | Recovery configuration required by the component is present |
| `configuration.drift` | configuration | Recovery configuration has not drifted from the primary |
| `configuration.dependency` | configuration | Dependencies discovered from configuration keys are declared in the graph |
| `data.replication` | data | Replication is healthy and the lag fits the RPO |
| `data.schema` | data | The recovery schema matches the primary (no primary-only migrations) |
| `infrastructure.capacity` | infrastructure | The recovery cloud has enough capacity for the selected strategy |
| `infrastructure.startable` | infrastructure | The component can start in the recovery environment (image and artifacts present) |
| `network.environment` | network | The recovery environment is reachable |
| `network.dependency` | network | Each dependency is reachable from the recovery side |
| `network.dns` | network | The failover DNS record exists |
| `network.latency` | network | Latency still allows the RTO to be met |
| `security.secret` | security | Recovery secrets are valid and not rotated away |
| `security.permissions` | security | The recovery role has the permissions recovery needs |
| `security.service_principal` | security | The recovery service principal is active |
| `application.e2e` | application | A synthetic test transaction succeeds end to end in the recovery environment |

The readiness score is a weighted average by category; any blocker gives `RECOVERY_BLOCKED`, whatever the score.

### Continuous validation

<p align="center"><img src="docs/images/sections/18-change-path.svg" alt="Every configuration change: impact analysis, targeted checks, blocker gate, blocked or readiness updated" width="100%"></p>

A change only re-runs the checks it can affect (2–6 of 31 in H3), so a new blocker shows up within a minute instead of at the next disaster.

### Recovery trust

<p align="center"><img src="docs/images/sections/08-restore-test.svg" alt="Restore test: create a scratch database, restore, verify against the manifest, run 5 test transactions, drop; mean 127.0 ms over 20 runs" width="100%"></p>

New backups carry a manifest written by the source database: row count, SHA-256 of the rows and the ledger control total. The restore test parses the dump, restores it into an isolated database with constraints, compares it with the manifest and runs five test transactions, each rolled back: read, balanced transfer, write, an overdraft that must be rejected, and an account report.

With `DRI_RESTORE_ENGINE=auto` (the Docker default) the database is a throwaway **PostgreSQL scratch database** plus a least-privilege role named `dri_rt_<epoch>_<random>`, dropped afterwards; the main `dri` database is never touched. If PostgreSQL is unavailable the test falls back to in-memory SQLite and says so. Measured RPO = disaster time − last committed transaction in the restored data.

### Strategy optimization

<p align="center"><img src="docs/images/sections/06-optimizer.svg" alt="Monthly cost against standby capacity: optimum 17.5 percent at 212.79 rupees, RTO binding, fixed warm standby 285.7; sensitivity for RTO 8, RPO 2, budget 800 moves the optimum to 58.33 percent at 609.69" width="100%"></p>

Decision variables: standby fraction `f` ∈ [0, 1] for replication, and backup interval ∈ {5 … 1440 min} for backup restore. Step times and risk are interpolated through three anchors (full standby, the default warm-standby profile, a pilot light); the search enumerates the grid, refines the optimum by bisection, and reports the binding constraint, the marginal cost of one minute of RTO, the Pareto front and the saving as a range from the conservative to the linear interpolation model. **Apply** writes the optimum into the warm-standby strategy.

## 10. Safety and runtime guarantees

<p align="center"><img src="docs/images/sections/20-safety-layers.svg" alt="Defence in depth: roles, recovery lock, readiness gate, fencing, timeouts and compensation, reconciliation and evidence" width="100%"></p>

<p align="center"><img src="docs/images/sections/21-failover-life.svg" alt="The life of one failover request through each check to completed, rolled back, manual or refused" width="100%"></p>

- **Roles:** admin, operator and viewer. Only an admin can fail over or fail back, with a typed confirmation and a reason.
- **One recovery at a time:** process lock, PostgreSQL advisory lock per application, and a check for running or waiting executions.
- **Readiness gate:** the full validation runs first; any blocker refuses the recovery.
- **Fencing:** epoch-based, enforced on the ledger write path. The split-brain simulator deliberately bypasses it so failback detection can be tested.
- **Bounded steps:** timeouts, retries with back-off, reversible/irreversible flags and compensation.
- **Data verification:** transaction reconciliation after failover and before failback.
- **Evidence:** every validation, decision and step is a record in a SHA-256 hash chain; `GET /api/evidence-chain/verify` checks it. The chain is **tamper-evident**, not tamper-proof: someone with database access could rewrite it whole, so it should be anchored externally for stronger guarantees.
- **Audit log:** every user action, with the user name (`GET /api/audit`).
- **Scratch-database safety:** names must match `^dri_rt_[0-9]{10}_[0-9a-f]{16}$`; `dri`, `postgres`, `template0`, `template1` and `dri_test` are protected; roles are `NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION` with `CONNECTION LIMIT 3`; drop in `finally`; a sweeper removes leftovers older than 30 minutes.
- **Local only:** all published ports bind to 127.0.0.1. Change the default passwords before exposing it anywhere.

## 11. REST API

<p align="center"><img src="docs/images/sections/22-rest-api.svg" alt="REST API: sign in, validate, optimize, rehearse, recover" width="100%"></p>

The dashboard is built entirely on the REST API (81 routes under `/api`, documented at http://127.0.0.1:8000/docs), so scripts and CI can do everything a person can.

```python
import requests

API = "http://127.0.0.1:8000/api"
token = requests.post(f"{API}/auth/login", json={"username": "admin", "password": "admin123"}).json()["token"]
h = {"Authorization": f"Bearer {token}"}

run = requests.post(f"{API}/applications/1/validate", headers=h).json()
print(run["final_decision"], run["readiness"]["score"])            # RECOVERY_APPROVABLE 97.5

plan = requests.post(f"{API}/applications/1/optimize/parametric", headers=h, json={}).json()
print(plan["optimum"]["label"], plan["optimum"]["cost"])          # Replication + warm standby at 17.5% capacity 212.79

what_if = requests.post(f"{API}/applications/1/optimize/sensitivity", headers=h,
                        json={"max_rto_min": 8, "max_rpo_min": 2, "budget": 800, "grid": False}).json()
print(what_if["what_if"]["changes"])

twin = requests.post(f"{API}/applications/1/twin/rehearse", headers=h,
                     json={"scenarios": [{"scenario": "aws_region_outage"}]}).json()
print(twin["comparison"]["outcome"], twin["prediction"]["p_success"])
```

| Group | Main endpoints |
|---|---|
| Auth and users | `POST /auth/login` · `GET /auth/me` · `POST /auth/password` · `GET/POST/PATCH/DELETE /users` |
| Applications | `GET/POST /applications` · `GET/DELETE /applications/{id}` · `PUT …/policy` · components, dependencies, strategies |
| Validation | `POST …/validate` · `POST …/validate/async` · `GET …/readiness` · `GET /validation-runs/{id}/report` |
| Analysis | `GET …/graph` · `GET …/dependency-analysis` · `POST …/impact` |
| Strategy | `POST …/optimize` · `POST …/optimize/parametric` · `POST …/optimize/sensitivity` |
| Simulation | `GET /scenarios` · `POST …/simulations` · `POST /simulations/{id}/replay` · `POST …/changes/scan` |
| Digital twin | `POST …/twin/predict` · `POST …/twin/rehearse` · `GET …/twin/accuracy` · `POST …/twin/matrix` |
| Backups | `POST …/backups` · `POST /backups/{id}/verify` · `POST /backups/{id}/restore-test` |
| Recovery | `POST …/simulator/disaster` · `POST …/failover` · `POST /executions/{id}/resolve` · `POST …/failback` · `GET /runtime-faults` |
| Ledger | `POST …/ledger/init` · `POST …/ledger/traffic` · `POST …/ledger/write` · `GET …/reconcile` · `POST …/ledger/replay` |
| Evidence | `GET …/evidence` · `GET /evidence-chain/verify` · `GET /executions/{id}/report` · `GET /audit` |
| Research and system | `POST …/research` · `GET /system` · `GET /overview` · `POST /jobs/run/{name}` · `GET /health` |

## 12. For developers

<p align="center"><img src="docs/images/sections/23-developers.svg" alt="Three tracks: contributors, researchers, operators" width="100%"></p>

- **Contributors:** decision logic in `backend/dri/engine/` (pure functions, no database access), API and persistence in `backend/dri/`, tests in `backend/tests/`. Start with [CONTRIBUTING.md](CONTRIBUTING.md).
- **Researchers:** H1–H7 on an isolated copy, with seeds, CSVs and a manifest; `run_experiments.py --check` proves a result is reproducible.
- **Operators:** the Docker Compose stack, the Grafana dashboard and the scheduled drift scans and validations.

```powershell
git clone https://github.com/Shrutisadgir021/DRIT.git && cd DRIT\backend
python -m pip install -r requirements.txt
python -m pytest -q                                   # 211 tests: 203 on SQLite, 8 more on PostgreSQL
cd .. && make check                                   # tests + experiments --check + figures --check
```

The full tracks are in [DEVELOPER_GUIDE.md](DEVELOPER_GUIDE.md). **CI** (`.github/workflows/ci.yml`) runs on every
push: the tests on SQLite and on PostgreSQL 16 (failing if any scratch database or role is left), the experiments and
the figures `--check`, and a Docker build. Every figure in this README is generated by `python tools/make_figures.py`
from the project's own data, and CI fails if a figure is out of date.

Run the suite against PostgreSQL inside the stack:

```powershell
docker compose exec -T postgres psql -U dri -d dri -c "DROP DATABASE IF EXISTS dri_test;" -c "CREATE DATABASE dri_test;"
docker compose run --rm --no-deps -T -e DRI_TEST_DATABASE_URL=postgresql+psycopg://dri:dri-local-only@postgres:5432/dri_test -e DRI_REDIS_URL= -e DRI_DATA_DIR=/tmp/dri api python -m pytest -q
```

The tests cover configuration from the UI, background jobs, acceptance criteria AC-01 to AC-15, all scenarios, failover and failback safety gates, RBAC, evidence tamper detection, restore engines and scratch-database cleanup, the parametric optimizer, the twin, reconciliation, the state machine, sensitivity and research reproducibility.

### Verification record

Run on 2026-12-30 on the Docker stack on Windows 11.

| Check | Result |
|---|---|
| pytest against PostgreSQL 16 | 211 passed, 0 failed, 0 skipped |
| pytest on SQLite | 203 passed, 0 failed, 8 skipped (PostgreSQL-only) |
| Test coverage (SQLite run, `coverage run --source=dri`) | 91% of 5,853 statements |
| Scratch databases and roles left after the tests and the live run | 0 and 0; main `dri` database unchanged (same oid, default ACL) |
| Live API run | PostgreSQL restore test 5/5 transactions; failover; split-brain failback refused; failback refused until replay; replay of 3 transactions, then failback with identical ledgers; start-up timeout → 3 timed-out attempts → `MANUAL_INTERVENTION` → resume → completed; write to fenced primary rejected (HTTP 409); sensitivity RTO 15→8, RPO 5→2, budget 500→800; evidence chain valid |
| `run_experiments.py --check` | second run on a fresh database gives identical inputs and results (`results_sha256` d78abc54…) |

These checks show the software behaves as described. The research numbers remain results of a simulated environment with synthetic ground truth.

## 13. Roadmap

<p align="center"><img src="docs/images/sections/24-roadmap.svg" alt="Roadmap: v3.0, v3.1, v3.2 priorities, v3.2.0 current; next external anchoring; planned real cloud adapters and OS-level fault injection" width="100%"></p>

DR-Intelligence 3.2.0 is [released](https://github.com/Shrutisadgir021/DRIT/releases/latest): every planned priority has shipped with tests, documentation, figures and a verification run. The next items come from the documented limitations and are proposals, not commitments; [ROADMAP.md](ROADMAP.md) describes each one and when it counts as done.

| Version | Theme | Status |
|---|---|---|
| v3.0 | Simulation-first MVP: readiness validation, constrained strategy selection, 12 scenarios, approved failover and failback, evidence chain, reports, RBAC, Docker stack | Released |
| v3.1 | Recovery trust (restore tests), dependency discovery, parametric optimizer, digital twin, H2b/H4/H5, silent backup corruption | Released |
| v3.2 priorities | PostgreSQL scratch-database restore, one cost model, conformal intervals and Brier score, epoch fencing and split-brain detection, reproducibility manifest and `--check` | Released |
| v3.2.0 | Transaction reconciliation, recovery state machine with compensation and manual intervention, sensitivity analysis, runtime faults, decision record | **Current** |
| next | External anchoring of the evidence chain | Proposed |
| planned | Read-only AWS and Azure adapters | Proposed |
| planned | OS-level fault injection in isolated sandboxes, measured against the modelled effects | Proposed |

## 14. Repository layout

<p align="center"><img src="docs/images/sections/25-layout.svg" alt="Repository layout: API and orchestrator, decision engine, tests, dashboard, research, deployment" width="100%"></p>

```
README.md                       this file
RUN_GUIDE.md · DEVELOPER_GUIDE.md · ROADMAP.md   install and troubleshooting, the three developer tracks, what is next
CHANGELOG.md · CONTRIBUTING.md · CODE_OF_CONDUCT.md · SECURITY.md · LICENSE · NOTICE · CITATION.cff
Makefile                        make test · make experiments · make figures · make check
.github/workflows/ci.yml        CI: tests on SQLite and PostgreSQL 16, experiments and figures --check, Docker build
.github/workflows/docker.yml    builds the image and publishes it to ghcr.io/shrutisadgir021/drit
.github/workflows/release.yml   creates a GitHub release for every v* tag
.github/ISSUE_TEMPLATE/         bug report, feature or check proposal, failure scenario proposal
.devcontainer/ · .vscode/       GitHub Codespaces setup, editor settings
install.sh · install.bat        check Docker, start the stack, wait until healthy
examples/                       quickstart.py, run_scenario.py, curl.sh (stdlib only)
tools/make_figures.py           regenerates every SVG in docs/images/ (--check for CI); modules in tools/figures/
tools/record_demo.py            records the read-only snapshot used by the online demo
DR-Intelligence_PRD_v3.md       product specification (supersedes the v1 .md and v2 .pdf)
DR_Intelligence_Innovation_Proposal.pdf · DR_Intelligence_Revised_PRD_v2.pdf
Dockerfile · docker-compose.yml the image (dashboard build + Python) and the 7-service stack
backend/requirements.txt        dependencies; requirements.lock pins exact versions
backend/dri/api.py              REST API (81 routes under /api)
backend/dri/orchestrator.py     failover and failback state machine, fencing, locks, compensation
backend/dri/ledger.py           transaction ledger, traffic, fenced writes, replay
backend/dri/services.py         validation runs, persistence of results, evidence
backend/dri/models.py · db.py · schemas.py · security.py · config.py · seed.py
backend/dri/tasks.py · metrics.py · reports.py   Celery jobs, Prometheus metrics, PDF/JSON reports
backend/dri/engine/state.py     application state of both clouds
backend/dri/engine/graph.py     dependency graph, recovery stages, critical path
backend/dri/engine/checks.py    the 18 check types (31 checks per full run)
backend/dri/engine/readiness.py weighted readiness score and decision
backend/dri/engine/optimizer.py constrained strategy selection and the decision record
backend/dri/engine/paramopt.py  parametric search over standby size and backup interval
backend/dri/engine/sensitivity.py  what-if, sweeps and breakpoints
backend/dri/engine/cost.py      cost model (illustrative pricing inputs)
backend/dri/engine/depanalysis.py  dependency discovery from configuration
backend/dri/engine/trust.py · restore_engines.py   restore tests, PostgreSQL scratch and SQLite engines
backend/dri/engine/twin.py      digital twin: predict, rehearse, calibrate, conformal intervals
backend/dri/engine/faults.py    seven runtime fault types and the retry/timeout model
backend/dri/engine/reconcile.py transaction-level reconciliation
backend/dri/engine/simulator.py · changes.py · pipeline.py   scenarios, change handling, validation pipeline
backend/dri/engine/research.py  experiments H1–H5, manifest and results hash
backend/dri/engine/research_ext.py · experiment_apps.py   H6 baselines, H7 extra applications
backend/dri/alerts.py           webhook alerts (generic, Slack, Discord) when readiness gets worse
backend/tests/                  211 tests
frontend/src/                   React dashboard (pages/ and tabs/); frontend/dist is the built copy
scripts/run_experiments.py      research experiments, CSV export, --check
scripts/stack_check.py          14 end-to-end checks of the Docker stack
scripts/ui_smoke.py             clicks through every dashboard page (Playwright)
experiments/                    results.md, results.json, CSVs, manifest.json, reproducibility_check.json
deploy/                         Prometheus config, Grafana datasource and dashboard
docs/IMPROVEMENT_PLAN.md        v3.2 plan and decisions
docs/images/                    the SVG figures (header/, sections/, scenarios/) and dashboard screenshots/
docs/index.html                 the project website (GitHub Pages)
docs/demo/                      the recorded online demo (built by npm run build:demo)
docs/RELATED_WORK.md · references.bib   20 verified related publications with BibTeX
docs/THREATS_TO_VALIDITY.md     what limits the conclusions of H1–H7 and R1–R3
docs/blog/                      blog post draft
paper/                          JOSS paper draft (paper.md, paper.bib)
experiments/real/               real PostgreSQL failover, fault and restore measurements (R1–R3)
experiments/apps/               the two extra applications used by H7
docker-compose.https.yml        optional HTTPS with Caddy on https://localhost:8443
experiments/case_studies/       GitLab 2017, Facebook 2021, Atlassian 2022 modelled from public postmortems
experiments/live/ · tools/live_collector.py   a real Gitea + PostgreSQL app whose real state feeds DRIT
```

## Important limitations

- **Everything cloud-related is simulated.** The results show the decision logic working, not real AWS-to-Azure recovery. "Actual" RTO comes from a simulated clock and is labelled that way.
- **The digital twin predicts this controlled simulation environment, not real cloud recovery.** Its ground truth is a simulated clock plus the hidden and runtime faults you choose. H4 excludes measured restore time so it is bit-for-bit reproducible; the measured PostgreSQL timings are reported separately.
- **Faults are modelled,** not injected at the OS or network level.
- **Model anchors and prices are assumptions.** The optimizer's interpolation anchors and pricing inputs are stated in the UI and the API response; replace them with measured values before drawing cost conclusions.
- **Measured restore timings** come from a 500-row demo database, not a production-size one.
- **Docker Desktop licence.** Free for personal use, education and small businesses; larger companies need a paid subscription.

## 15. Author and licence

<p align="center"><img src="docs/images/sections/26-author.svg" alt="Author Shruti Sadgir, GitHub repository, Apache License 2.0" width="100%"></p>

DR-Intelligence is designed and built by **Shruti Sadgir**.

🌐 [github.com/Shrutisadgir021](https://github.com/Shrutisadgir021) · Repository: [Shrutisadgir021/DRIT](https://github.com/Shrutisadgir021/DRIT) · Questions and proposals: [GitHub issues](https://github.com/Shrutisadgir021/DRIT/issues)

### Citation

DR-Intelligence has not been published as a paper yet. The published work it builds on (DR cost trade-offs, DR design optimisation, chaos engineering, digital twins, fencing, conformal prediction, tamper-evident logs) is listed in [docs/RELATED_WORK.md](docs/RELATED_WORK.md), with BibTeX in [docs/references.bib](docs/references.bib).

If you use DR-Intelligence in your work, please cite the software ([CITATION.cff](CITATION.cff) gives GitHub's "Cite this repository" button):

```bibtex
@software{sadgir_drintelligence_2026,
  author  = {Sadgir, Shruti},
  title   = {{DR-Intelligence}: A Dependency-Aware, Self-Validating and Cost-Optimized Multi-Cloud Disaster Recovery Framework},
  version = {3.2.0},
  year    = {2026},
  url     = {https://github.com/Shrutisadgir021/DRIT},
  license = {Apache-2.0}
}
```

### Licence

Apache License 2.0. See [LICENSE](LICENSE). Contributions are welcome: see [CONTRIBUTING.md](CONTRIBUTING.md) and the [Call for contributors](#call-for-contributors).
   