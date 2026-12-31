<p align="center">
  <a href="https://github.com/Shrutisadgir021/DRIT"><img src="docs/images/header/wordmark.svg" alt="DR-Intelligence" width="460"></a>
</p>

<p align="center">
  <img src="docs/images/header/works-with.svg" alt="Built with Python 3.12, FastAPI, React 18, PostgreSQL 16, Redis and Celery, Docker, Prometheus and Grafana" width="760">
</p>

<p align="center">
  Designed and built by <b>Shruti Sadgir</b>
</p>

<h3 align="center">Most DR plans are only tested when the disaster happens. DR-Intelligence proves, before it happens, that an application can recover within its RTO and RPO, and recovers it safely when it does.</h3>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-Apache%202.0-0B1F3A" alt="License: Apache 2.0"></a>
  <a href="CHANGELOG.md"><img src="https://img.shields.io/badge/version-3.2.0-14B8A6" alt="Version 3.2.0"></a>
  <img src="https://img.shields.io/badge/python-3.12-0B1F3A?logo=python&logoColor=white" alt="Python 3.12">
  <img src="https://img.shields.io/badge/FastAPI-0.170-14B8A6?logo=fastapi&logoColor=white" alt="FastAPI">
  <img src="https://img.shields.io/badge/React-18-0B1F3A?logo=react&logoColor=61DAFB" alt="React 18">
  <img src="https://img.shields.io/badge/PostgreSQL-16-14B8A6?logo=postgresql&logoColor=white" alt="PostgreSQL 16">
  <img src="https://img.shields.io/badge/tests-159%20passed-22C55E" alt="159 tests passed">
  <img src="https://img.shields.io/badge/runs%20on-Docker%20%C2%B7%20Windows%20%C2%B7%20Linux-0B1F3A?logo=docker&logoColor=white" alt="Runs on Docker, Windows and Linux">
</p>

<p align="center">
  <a href="CHANGELOG.md"><img src="docs/images/header/card-release.svg" alt="Latest release: DR-Intelligence 3.2.0" width="300"></a>
  &nbsp;
  <a href="#verification-record-2026-12-30-docker-stack-on-windows-11"><img src="docs/images/header/card-verified.svg" alt="Verified: 159 of 159 tests pass on PostgreSQL 16, 0 scratch databases left behind" width="300"></a>
</p>

<table>
<tr>
<td width="50%"><img src="docs/images/header/terminal.svg" alt="Terminal: start the stack, 159 tests pass, a PostgreSQL restore test, a failover that stops for manual intervention and resumes, and a reproducibility check" width="100%"></td>
<td width="50%"><img src="docs/images/header/growth.svg" alt="Growth by release: tests grew from 61 in v3.1 to 135 and 159; research features from 4 to 9 and 14" width="100%"></td>
</tr>
</table>

<p align="center">
  <a href="#quick-start">Quick Start</a> •
  <a href="#how-it-works">How It Works</a> •
  <a href="#tech-stack">Tech Stack</a> •
  <a href="#what-you-can-do-in-the-dashboard">Dashboard</a> •
  <a href="#research-experiments-h1h5">Research</a> •
  <a href="#verification-record-2026-12-30-docker-stack-on-windows-11">Verification</a> •
  <a href="CHANGELOG.md">Changelog</a> •
  <a href="#important-limitations">Limitations</a> •
  <a href="#author-and-licence">License</a>
</p>

<p align="center">
  Backups that cannot be restored, undeclared dependencies, expired recovery credentials and guessed strategies<br>all stay invisible until the day they are needed. DR-Intelligence checks recovery readiness continuously, chooses the cheapest<br>strategy that meets the RTO, RPO and budget, executes failover safely and records evidence for every decision.
</p>

<p align="center">
  <img src="docs/images/dri-hero.svg" alt="DR-Intelligence: customers use the simulated AWS primary while transactions replicate to Azure; the engine validates, decides, executes, verifies and proves; on a region outage the primary is fenced, Azure is promoted, the ledger is reconciled and traffic moves; every step is written to a hash-chained evidence log" width="100%">
</p>

AWS is the primary cloud and Azure is the recovery cloud, and **both are simulated locally**. No cloud account or paid service is needed.

**Current version: 3.2.0**: transaction-level reconciliation, a recovery state machine with compensation, sensitivity analysis, runtime fault injection and an explainable decision record. See the [Changelog](CHANGELOG.md).

## DR-Intelligence at a glance

<p align="center"><img src="docs/images/dri-architecture.svg" alt="Architecture: dashboard, REST API, Celery beat and Prometheus reach the FastAPI service, which calls the pure decision engine and the orchestrator; data in PostgreSQL with isolated scratch databases, Redis for jobs" width="100%"></p>

| | |
|---|---|
| **Validate** | Readiness checks over a dependency graph: backups, replication, drift, secrets, capacity, authorization, network and discovered dependencies |
| **Trust** | Every backup is restored into a throwaway PostgreSQL database and checked with 5 test transactions |
| **Decide** | Cheapest strategy meeting RTO, RPO, budget and risk, with parametric search, sensitivity analysis and a plain-language decision record |
| **Predict** | Digital twin with Monte Carlo prediction, rehearsal against hidden faults, calibration and conformal intervals |
| **Execute** | Checkpointed failover state machine with fencing, timeouts, retries, compensation and manual intervention |
| **Verify** | Transaction-by-transaction reconciliation between the clouds; failback blocked until both ledgers match |
| **Prove** | Tamper-evident hash chain, PDF/JSON reports and reproducible experiments H1–H5 |

## Contents

1. [Objective](#objective)
2. [Quick Start](#quick-start)
3. [How It Works](#how-it-works)
4. [Tech Stack](#tech-stack)
5. [Run with Docker (full stack)](#run-with-docker-full-stack)
6. [Run locally without Docker](#run-locally-without-docker)
7. [What you can do in the dashboard](#what-you-can-do-in-the-dashboard)
8. [Demo walkthrough](#demo-walkthrough-about-5-minutes)
9. [Tests](#tests)
10. [Research experiments (H1–H5)](#research-experiments-h1h5)
11. [How the research features work](#how-the-research-features-work)
12. [Repository layout](#layout)
13. [v3.2 features](#v32-data-reconciliation-recovery-state-machine-sensitivity-fault-injection-explainability)
14. [Important limitations](#important-limitations)
15. [Author and licence](#author-and-licence)

## Objective

<p align="center"><img src="docs/images/sections/01-objective.svg" alt="Ten objectives of DR-Intelligence: dependency-aware, self-validating, trusted backups, cost-optimal, safe failover, correct data, explainable, honest uncertainty, reproducible, free and local" width="100%"></p>

**Main objective:** answer continuously, with evidence, whether an application can recover within its RTO and RPO, and recover it safely when needed.

| Objective | What it means in DR-Intelligence |
|---|---|
| Dependency awareness | Recovery order and readiness come from the application's dependency graph, including dependencies discovered from configuration |
| Self-validation | Checks run on every change, on a schedule and before every failover, not only during an annual DR test |
| Recovery trust | A backup counts only if it restores and passes test transactions |
| Cost optimization | The cheapest strategy that meets every constraint is selected, and the reason is recorded |
| Safe execution | No two writers at once; irreversible steps are never blindly reversed |
| Data correctness | Every transaction is reconciled after failover and before failback |
| Accountability | Every decision and action is written to a tamper-evident evidence chain |
| Honest uncertainty | Predictions come with intervals; simulated and measured results are labelled |
| Reproducibility | Pinned dependencies, seeded experiments and a results hash |

## Quick Start

<p align="center"><img src="docs/images/sections/13-get-started.svg" alt="Quick start: clone, docker compose up, open the dashboard, stack check, 159 tests, experiments with --check" width="100%"></p>

You need [Docker Desktop](https://www.docker.com/products/docker-desktop/) running.

```powershell
git clone https://github.com/Shrutisadgir021/DRIT.git
cd DRIT
docker compose up -d --build
```

Open **http://127.0.0.1:8000** and sign in as `admin` / `admin123`. Open **Banking API**, then click **Run full validation**.

## How It Works

<p align="center"><img src="docs/images/sections/02-principles.svg" alt="Six design principles: evidence before approval, the stricter constraint wins, never two writers, never blindly undo, measure do not assume, same input same result" width="100%"></p>

<p align="center"><img src="docs/images/sections/03-how-it-works.svg" alt="One loop: trigger, validate, decide, execute, verify, prove; rehearsals and drills calibrate the digital twin" width="100%"></p>

<p align="center"><img src="docs/images/sections/19-validation-pipeline.svg" alt="Validation pipeline: collect, graph, check, score, decide" width="100%"></p>

<p align="center"><img src="docs/images/sections/18-change-path.svg" alt="Every configuration change: impact analysis, targeted checks, blocker gate, blocked or readiness updated" width="100%"></p>

1. **Validate.** The application is a graph of components (frontend → API → database, auth). 31 checks per full run produce a readiness score and a decision such as `RECOVERY_APPROVABLE`.

   <p align="center"><img src="docs/images/sections/08-restore-test.svg" alt="Restore test: create a scratch database, restore, verify against the manifest, run 5 test transactions, drop; mean 127.0 ms over 20 runs" width="100%"></p>

2. **Decide.** Full standby, warm standby and backup restore, plus a parametric search over standby size and backup interval, are filtered by RTO, RPO, budget and risk. The cheapest feasible plan wins, and the decision record says why.

   <p align="center"><img src="docs/images/sections/06-optimizer.svg" alt="Monthly cost against standby capacity: optimum 17.5 percent at 212.79 rupees, RTO binding, fixed warm standby 285.7; sensitivity for RTO 8, RPO 2, budget 800 moves the optimum to 58.33 percent at 609.69" width="100%"></p>

3. **Execute.** A checkpointed state machine with fencing, timeouts, retries and compensation. Irreversible steps are never blindly undone.

   <p align="center"><img src="docs/images/sections/04-state-machine.svg" alt="State machine from PRE_CHECK to COMPLETED, with ROLLED_BACK before irreversible steps and MANUAL_INTERVENTION after them" width="100%"></p>

   <p align="center"><img src="docs/images/sections/16-failover-sequence.svg" alt="Sequence of one failover across admin, API, orchestrator, AWS, Azure and the evidence chain" width="100%"></p>

   <p align="center"><img src="docs/images/sections/20-safety-layers.svg" alt="Defence in depth: roles, recovery lock, readiness gate, fencing, timeouts and compensation, reconciliation and evidence" width="100%"></p>

   <p align="center"><img src="docs/images/sections/21-failover-life.svg" alt="The life of one failover request through each check to completed, rolled back, manual or refused" width="100%"></p>

4. **Verify.** The ledger is reconciled transaction by transaction, and the measured data loss becomes the actual RPO. Failback waits until both ledgers match.

   <p align="center"><img src="docs/images/sections/05-reconciliation.svg" alt="Reconciliation: 3 missing transactions block failback; after replay 10,103 transactions match on both sides" width="100%"></p>

5. **Learn.** Rehearsals and drills calibrate the digital twin's step-time model, and its accuracy is measured out of sample.

   <p align="center"><img src="docs/images/sections/07-digital-twin.svg" alt="Digital twin H4: calibration lowers RTO error from 1.908 to 1.315 minutes; conformal 80 percent interval covers 0.9123; unseen fault types only 0.2778 accuracy" width="100%"></p>

   <p align="center"><img src="docs/images/sections/17-twin-pipeline.svg" alt="Digital twin pipeline: predict and rehearse, then calibrate and evaluate out of sample" width="100%"></p>

## Tech Stack

<p align="center"><img src="docs/images/sections/22-rest-api.svg" alt="REST API: sign in, validate, optimize, rehearse, recover" width="100%"></p>

| Layer | Technology |
|---|---|
| Backend | Python 3.12, FastAPI, Pydantic, SQLAlchemy, psycopg |
| Decision logic | NetworkX (graphs), Monte Carlo simulation, conformal prediction |
| Background jobs | Celery worker and beat, Redis |
| Database | PostgreSQL 16 (main and isolated scratch databases); SQLite for tests and fallback |
| Frontend | React 18, Vite 5, @xyflow/react, lucide-react |
| Reports | ReportLab (PDF) |
| Monitoring | Prometheus, Grafana |
| Testing | pytest (159 tests on PostgreSQL and SQLite) |
| Deployment | Docker, Docker Compose (7 services) |

All components are free and open source.

---

There are two ways to run it: 

| Mode | Uses | When to use it |
|---|---|---|
| **Docker stack** (recommended) | PostgreSQL, Redis, Celery worker + scheduler, Prometheus, Grafana | Full product, continuous validation, monitoring |
| **Local** | SQLite, in-process jobs | Quick runs without Docker |

## Run with Docker (full stack)

Start **Docker Desktop** first and wait until it says the engine is running. Then open a PowerShell window in the folder you cloned:

```powershell
cd DRIT
docker compose up -d --build
docker compose ps
```

Wait until `api` and `worker` show `healthy` (about 30 seconds), then open:

| What | URL | Login |
|---|---|---|
| Dashboard | http://127.0.0.1:8000 | admin / admin123 |
| API docs | http://127.0.0.1:8000/docs | |
| Grafana | http://127.0.0.1:3000 | admin / admin (Skip the password-change prompt or set one) |
| Prometheus | http://127.0.0.1:9090 | |

What runs in the background:
- **Celery beat** scans every application for drift every 60 seconds. It catches out-of-band changes made with the dashboard's *Out-of-band change* mode, with no button press needed.
- **Full validation** runs every 15 minutes.
- To change these intervals, set `DRI_DRIFT_SCAN_SECONDS` and `DRI_FULL_VALIDATION_MINUTES` in a `.env` file next to `docker-compose.yml`, then run `docker compose up -d`.

Click through every page of the dashboard automatically (Playwright; restores what it changes):

```powershell
cd DRIT
python scripts\ui_smoke.py http://127.0.0.1:8000 .uitest-shots
```

Check the whole stack end to end (14 checks):

```powershell
cd DRIT
python scripts\stack_check.py
```

Run the test suite against PostgreSQL inside the stack:

```powershell
cd DRIT
docker compose exec -T postgres psql -U dri -d dri -c "DROP DATABASE IF EXISTS dri_test;" -c "CREATE DATABASE dri_test;"
docker compose run --rm --no-deps -T -e DRI_TEST_DATABASE_URL=postgresql+psycopg://dri:dri-local-only@postgres:5432/dri_test -e DRI_REDIS_URL= -e DRI_DATA_DIR=/tmp/dri api python -m pytest -q
```

Stop, restart, view logs, reset:

```powershell
cd DRIT
docker compose stop                 # stop, keep data
docker compose up -d                # start again
docker compose logs -f worker beat  # watch background jobs
docker compose down -v              # remove containers AND all data (fresh start next time)
```

After changing any code, run `docker compose up -d --build` again.

To use other passwords, create a `.env` file next to `docker-compose.yml` **before the first start**. Users are created only once:

```
DRI_ADMIN_PASSWORD=your-admin-password
DRI_OPERATOR_PASSWORD=your-operator-password
DRI_VIEWER_PASSWORD=your-viewer-password
POSTGRES_PASSWORD=your-db-password
GRAFANA_ADMIN_PASSWORD=your-grafana-password
```

## Run locally without Docker

Requirements:
- Python 3.11+
- Node.js 18+ (only needed to rebuild the dashboard; a built copy is in `frontend/dist`)

Stop the Docker stack first (`docker compose stop`), because both use port 8000.

Open PowerShell and run:

```powershell
cd DRIT\backend
python -m pip install -r requirements.txt
python -m dri
```

Then open **http://127.0.0.1:8000**. The API docs are at http://127.0.0.1:8000/docs.

| User | Password | Can do |
|---|---|---|
| admin | admin123 | everything, including failover/failback approval |
| operator | operator123 | validate, simulate, change, register |
| viewer | viewer123 | read only |

To use other passwords, set `DRI_ADMIN_PASSWORD`, `DRI_OPERATOR_PASSWORD` and `DRI_VIEWER_PASSWORD` **before the first start**. Users are created only once.

On first start the app seeds the **Banking API** reference application: Frontend → Backend API → Database, plus Auth and an optional Payment API. RTO is 15 min, RPO 5 min, and the budget is ₹500.

### Reset all data

```powershell
cd DRIT\backend
Remove-Item -Recurse -Force .\data
python -m dri
```

### Rebuild the dashboard (after changing `frontend/src`)

```powershell
cd DRIT\frontend
npm install
npm run build
```

For live-reload development, keep `python -m dri` running and run `npm run dev` in `frontend`. Then open http://localhost:5173.

## What you can do in the dashboard

<p align="center"><img src="docs/images/sections/11-dashboard.svg" alt="Fifteen dashboard pages, from Overview to Users" width="100%"></p>

Everything is available from the UI; you never need the API directly.

| Where | What |
|---|---|
| **Overview** | Every application's readiness, decision and strategy; recent activity; validate all now |
| **Applications** / **Register application** | List and filter apps; register a new one from a template |
| App → **Readiness** | Score breakdown by category (click to filter), blockers, what to do, all checks (including a real restore test of every latest backup), PDF/JSON report |
| App → **Dependencies** | Live graph (click a node to inspect its simulated resources), recovery stages, availability, add/remove dependencies; **dependency discovery from configuration**, single points of failure, recovery critical path, blast radius of each component, what-if impact of any set of failed components |
| App → **Strategies** | Constraint table with rejection reasons, cost breakdown and steps; **edit strategy parameters**; **parametric optimization** (searches standby size and backup interval, shows binding constraint, marginal cost of RTO, cost/RTO curve, RTO sensitivity, what-if policy, apply the optimum) |
| App → **Failure simulation** | 13 scenarios with parameters (the 12 PRD scenarios plus silent backup corruption), outcome, replay to prove reproducibility |
| App → **Digital twin** | Combine up to 4 failures plus hidden faults; predict (Monte Carlo RTO range, probability of meeting the RTO); rehearse every plan in a sandbox; compare predicted vs actual; accuracy and calibration across runs; compound-failure matrix |
| App → **Changes & drift** | Managed or out-of-band changes, quick changes, attribute editor, drift scan, change history |
| App → **Backups** | Take a backup, verify SHA-256 of any recovery point, **restore test** (restore into an isolated database, check against the source manifest, run test transactions) |
| App → **Failover / failback** | Inject a region or component outage, approved failover/failback with typed confirmation, step timeline |
| App → **Evidence & reports** | Validation history, PDF/JSON reports, evidence records, chain verification |
| App → **Research** | Run the H1–H3 evaluation on an isolated copy and download the results |
| App → **Settings** | Recovery objectives, cost-model inputs, components (add, edit, remove), environments, delete app |
| **System & jobs** | Database and worker status, schedule, run drift scan or full validation now, evidence check, audit log, links to Grafana/Prometheus |
| **Users** (admin) / **My account** | Create users, change roles, reset passwords; change your own password |

Pages refresh every 10 seconds (toggle in the top bar), so changes found by the background scheduler appear without reloading.

## Demo walkthrough (about 5 minutes)

1. Sign in as **admin**, open **Banking API**, then **Run full validation**. You should get a score of about 96, `RECOVERY_APPROVABLE`, with warm standby selected.
2. **Dependencies:** the graph, the recovery stages (database/auth/payment, then api, then frontend), and the critical components.
3. **Strategies:** full standby is rejected because it's over budget, backup restore is rejected for RTO and RPO, and warm standby is selected. Each card shows its cost assumptions.
4. **Failure simulation:** try *capacity_shortage*, *backup_corruption* and *invalid_credentials*. Click **Replay** to prove the result is reproducible.
5. **Changes:** pick *Authentication Service · recovery*, then click **Rotate (invalidate) recovery credential**. A targeted validation runs 2 of 30 checks and the app becomes **Blocked**. Set it back to `true` in the editor and apply.
   - Out-of-band variant: switch the mode to *Out-of-band change*, make a change, then click **Scan for drift**.
6. **Failover / failback:**
   1. Click **Simulate AWS region outage**, then **Fail over**. You'll see the steps, predicted RTO 12 min and the simulated actual RTO.
   2. Click **Restore primary**, then **Fail back**.
7. **Evidence & history:** **Verify chain integrity**, download the PDF reports, and read the audit log.

## Tests

<p align="center"><img src="docs/images/sections/23-developers.svg" alt="Three tracks: contributors, researchers, operators" width="100%"></p>

```powershell
cd DRIT\backend
python -m pytest
```

The suite has 159 tests. With `DRI_TEST_PG_ADMIN_URL` set, all 159 run against PostgreSQL. Without it, 151 run on SQLite and the 8 PostgreSQL-only tests (scratch-database isolation and cleanup) are skipped. See *Verification record* below. They cover:
- configuration management from the UI (policy, pricing, strategies, components, users, passwords, jobs, research)
- background jobs (scheduled drift scan, scheduled validation, metrics)
- acceptance criteria AC-01 to AC-15
- all 12 scenarios
- failover/failback and the safety gates
- RBAC
- evidence tamper detection

**Browser smoke test** (needs Playwright and Chromium, and a fresh server):

```powershell
cd DRIT\backend
$env:DRI_DATA_DIR = "$env:TEMP\dri-ui"
python -m dri --port 8765
```

Leave that window running. In a second window:

```powershell
cd DRIT
python scripts\ui_smoke.py http://127.0.0.1:8765 .uitest-shots
```

## Research experiments (H1–H5)

<p align="center"><img src="docs/images/sections/09-research.svg" alt="Research results H1 to H5 in simulation" width="100%"></p>

<p align="center"><img src="docs/images/sections/10-scenarios.svg" alt="12 PRD scenarios by decision: 4 approvable, 5 blocked, 3 no feasible strategy; infra-only monitoring would miss 6" width="100%"></p>

<p align="center"><img src="docs/images/sections/15-scenario-cards.svg" alt="Thirteen failure scenarios with the decision each reaches" width="100%"></p>

<p align="center"><img src="docs/images/sections/14-targeted-checks.svg" alt="H3: 12 changes, each checked with 2 to 6 of 31 checks, same blockers" width="100%"></p>

```powershell
cd DRIT
python scripts\run_experiments.py
```

This writes `experiments/results.md` and `experiments/results.json`. These are simulation results only (see PRD v3 §15).

| Hypothesis | Question | Baseline |
|---|---|---|
| H1 | Does dependency-aware validation catch recovery failures that infrastructure-health monitoring misses? | infra-health-only check |
| H2 | Does constrained selection lower cost while meeting RTO/RPO? | always full standby |
| H2b | Does searching strategy parameters beat choosing among 3 fixed strategies? | best fixed strategy, 28 policies |
| H3 | Does change-triggered validation run fewer checks and find the same blockers? | full validation |
| H4 | How accurate is the digital twin, and does calibration from rehearsals improve it (out-of-sample)? | uncalibrated twin |
| H5 | Does a restore test catch backup faults that checksum verification misses? | checksum only |

## How the research features work

**Recovery trust (restore test).** New backups contain a manifest written by the source database at backup time: row count, SHA-256 of the rows and the ledger control total. The restore test parses the dump, restores it into an isolated database with constraints, compares the restored data with the manifest and runs five application test transactions, each rolled back: read, balanced transfer, write, an overdraft that must be rejected, and an account report. With `DRI_RESTORE_ENGINE=auto` (the Docker default), the database is a throwaway PostgreSQL scratch database plus a least-privilege role, named `dri_rt_<epoch>_<random>`. Both are dropped afterwards, and the main `dri` database is never touched. If PostgreSQL is unavailable, the test falls back to in-memory SQLite, and the result says which engine was used. Bulk simulations and the research runs use SQLite for speed. It runs in every validation (`backup.restore_test:<component>`), in the backup-restore failover step, and on demand from the Backups page. Measured RPO = disaster time − last committed transaction in the restored data. Backups taken before this feature have no manifest: they still restore and pass the transactions, but get a warning because their content cannot be verified. Click **Take backup now** to replace them.

**Dependency analysis.** Configuration keys and secret-reference paths are matched against other components' keys and type aliases (`DB_URL` → database, `AUTH_ISSUER`/`JWT_*` → identity). Each discovered edge lists its evidence. Discovered-but-undeclared edges become a readiness warning. The page also shows single points of failure, the blast radius of each component, the time-weighted recovery critical path and a what-if impact for any set of failed components.

**Parametric optimization.** Decision variables: standby fraction `f` ∈ [0, 1] (step 0.01) for replication, and backup interval ∈ {5 … 1440 min} for backup restore. Step times and base risk are piecewise linear through three anchors: the app's full standby (f = 1), the default warm-standby profile (f = 0.25) and a pilot light (f = 0, needs provisioning plus scale-up). The search enumerates every grid point (exact on the grid), applies the same RTO, RPO, budget, risk, capacity and mandatory-check constraints, and returns the optimum, the binding constraint, the marginal cost of one minute of RTO, the Pareto front and an RTO sensitivity sweep. **Apply** writes the optimum into the warm-standby strategy.

**Digital twin.** *Predict*: failures are applied to a copy of the monitored state, the readiness/optimizer pipeline selects a plan, then 2,000 Monte Carlo runs of each plan give an RTO range and the probability of meeting the RTO. *Rehearse*: every plan is executed step by step against the true state (capacity, authorization, replica promotion, real restore + test transactions, start-up in dependency order, DNS cutover) on the same simulated clock as failover. *Hidden faults* (under-reported replica lag, slow restore, slow provisioning, slow DNS) change only the true state, so the twin can be wrong and the error is measured. *Calibrate*: actual ÷ predicted step durations from rehearsals and failover drills replace the ±15 % prior once a step kind has 5 samples.

## Layout

<p align="center"><img src="docs/images/sections/25-layout.svg" alt="Repository layout: API and orchestrator, decision engine, tests, dashboard, research, deployment" width="100%"></p>

```
backend/dri/engine/    pure decision logic (graph, checks, readiness, cost, optimizer, simulator, changes)
backend/dri/           API, persistence, orchestrator (failover/failback), evidence chain, reports, auth
backend/tests/         pytest suite
frontend/src/          React dashboard
scripts/               UI smoke test, Docker stack check, research experiments
deploy/                Prometheus config, Grafana datasource + dashboard
Dockerfile             builds the dashboard and the Python image (API, worker, beat)
docker-compose.yml     full stack
```

## v3.2: data reconciliation, recovery state machine, sensitivity, fault injection, explainability

<p align="center"><img src="docs/images/sections/12-whats-new.svg" alt="What's new in v3.2: reconciliation, state machine, sensitivity, fault injection, decision record" width="100%"></p>

**Transaction ledger and reconciliation** (Failover / failback → *Transaction ledger*). A simulated banking ledger (10,000 transactions, 200 accounts) exists on both clouds. Each transaction has a unique `txn_id` and a sequence number, and is replicated to the recovery side after the replica lag. `GET /api/applications/{id}/reconcile` compares the two copies transaction by transaction. It reports:
- transactions missing on the target, and extra transactions never committed on the source,
- duplicates and altered transactions,
- per-account balance differences,
- whether the latest committed transaction is present,
- the data-loss window against the RPO.

The ledger also changes recovery behaviour:
- **Failover:** the health phase reconciles the ledger, and the measured data loss becomes the execution's actual RPO.
- **Failback:** refuses to run while the primary holds transactions the recovery side lacks. These are *orphaned* (committed before the fence, never replicated) or *split-brain* (written after the fence). An admin reviews and replays them (`POST /ledger/replay`); failback then rebuilds the primary and requires both ledgers to be identical.
- **Fencing enforcement:** writes go through `POST /ledger/write`, where a storage node rejects writes when it is fenced or when the client presents a stale writer epoch. The split-brain simulator models a node that bypasses this check.

**Recovery state machine with compensation.** Failover runs as a checkpointed plan:

`PRE_CHECK → FENCE_PRIMARY → PREPARE_CAPACITY → RESTORE_DATA → START_SERVICES (per component, dependency order) → RUN_HEALTH_TESTS → SWITCH_TRAFFIC → COMPLETED`

How each step runs:
- Every step has a timeout (3× its predicted time) and a retry policy (3 attempts; back-off 0.5 / 1 / 2 min).
- Every step is marked reversible or irreversible. Replica promotion and DNS cutover are irreversible.

What happens when a step fails:
- **Before any irreversible step:** completed steps are compensated newest first and the fence is lifted. The final state is `ROLLED_BACK`.
- **After an irreversible step:** reversible steps taken after it are compensated, but the promotion is **not** blindly reversed. The primary stays fenced, and the execution stops in `MANUAL_INTERVENTION` (`needs_manual`) with instructions. An admin then resumes from the failed checkpoint (`POST /api/executions/{id}/resolve` with `action=retry`) or abandons. Abandoning keeps the primary fenced and marks the recovery databases `reseed_required`.

**Runtime fault injection** (`GET /api/runtime-faults`; optional `faults` in the failover body):
- network latency, packet loss,
- partial database availability (below 50% = no quorum),
- slow disk, intermittent authentication failures,
- true replication lag, a service start-up timeout.

Effects are deterministic per execution, so drills are reproducible. They are **modelled effects applied by the orchestrator and the twin, not OS-level network or disk injection**. That would need privileged containers, and the project deliberately avoids them.

**Sensitivity analysis** (Strategies → *Sensitivity*; `POST /api/applications/{id}/optimize/sensitivity`):
- the current policy compared with a proposed one (e.g. RTO 8, RPO 2, budget 800),
- one-at-a-time sweeps of RTO, RPO and budget, with the breakpoints where the selection changes,
- a full 9 × 7 × 6 grid.

Every point is re-evaluated with the full pipeline.

**Decision record** (Strategies → *Decision record*; `optimization.decision_record` in every validation). For each decision it lists:
- the inputs considered,
- the constraints each strategy satisfied and violated,
- a plain-language reason for the selection,
- the margin to each limit and the tightest one,
- the conditions under which the selection stays the same,
- for every other strategy, the smallest change that would make it selectable.

**Wording.** The evidence chain is **tamper-evident**: a hash chain detects any change to stored records. It is not tamper-proof: someone with database access can still rewrite the whole chain, so it should be anchored externally for stronger guarantees.

### Verification record (2026-12-30, Docker stack on Windows 11)

| Check | Result |
|---|---|
| pytest against PostgreSQL 16 | 159 passed, 0 failed, 0 skipped |
| pytest on SQLite | 151 passed, 0 failed, 8 skipped (PostgreSQL-only) |
| Scratch databases and roles left after the tests and the live run | 0 and 0; main `dri` database unchanged (same oid, default ACL) |
| Live API run | PostgreSQL restore test 5/5 transactions; failover; split-brain failback refused; failback refused until replay; replay of 3 transactions, then failback with identical ledgers; start-up timeout → 3 timed-out attempts → `MANUAL_INTERVENTION` → resume → completed; write to fenced primary rejected (HTTP 409); sensitivity RTO 15→8, RPO 5→2, budget 500→800; evidence chain valid |
| `run_experiments.py --check` | second run on a fresh database gives identical inputs and results (`results_sha256` d78abc54…) |

These checks show the software behaves as described. The research numbers are still results of a simulated environment with synthetic ground truth (see *Important limitations*).

## Roadmap

<p align="center"><img src="docs/images/sections/24-roadmap.svg" alt="Roadmap: v3.0, v3.1, v3.2 priorities, v3.2.0 current; next external anchoring; planned real cloud adapters and OS-level fault injection" width="100%"></p>

## Important limitations

- **Everything cloud-related is simulated.** The results show the decision logic working, not real AWS-to-Azure recovery. "Actual" RTO comes from a simulated clock and is labelled that way.
- **The digital twin predicts this controlled simulation environment, not real AWS/Azure recovery.** Rehearsal step times come from a simulated clock plus the hidden and runtime faults you choose. Restore steps add the restore time **measured** on this machine (PostgreSQL scratch database). H4 runs exclude that measured time so the experiment is bit-for-bit reproducible, and the measured timings are reported separately ("Measured on this machine"). H4 evaluates with grouped cross-validation, held-out seeds and unseen fault types; it reports the Brier score, a calibration curve and conformal coverage.
- **Model anchors are assumptions.** The parametric optimizer's interpolation anchors and pricing inputs are stated in the UI and in the response; replace them with measured values before drawing cost conclusions.
- **Costs are illustrative.** They use editable pricing inputs, not provider prices.
- **Local use only.** All published ports bind to 127.0.0.1. Change the default passwords before exposing it anywhere.
- **Docker Desktop licence.** It is free for personal use, education and small businesses. Larger companies need a paid subscription.

## Author and licence

<p align="center"><img src="docs/images/sections/26-author.svg" alt="Author Shruti Sadgir, GitHub repository, Apache License 2.0" width="100%"></p>

**Shruti Sadgir**, [github.com/Shrutisadgir021](https://github.com/Shrutisadgir021)

Licensed under the Apache License 2.0. See [LICENSE](LICENSE). Contributions are welcome: see [CONTRIBUTING.md](CONTRIBUTING.md). To cite this software, use [CITATION.cff](CITATION.cff).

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
