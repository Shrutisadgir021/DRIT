# Developer guide

Three tracks, one test suite. Start with [CONTRIBUTING.md](CONTRIBUTING.md) for the pull-request rules.

```powershell
git clone https://github.com/Shrutisadgir021/DRIT.git && cd DRIT
python -m pip install -r backend/requirements.txt
make check            # or run the three commands in "Before you push" below
```

## Architecture in one paragraph

`backend/dri/engine/` holds the **decision logic as pure functions**: no database access, deterministic for a given
input. `backend/dri/` wraps it with the FastAPI API (`api.py`), persistence (`models.py`, `db.py`), the validation
service (`services.py`), the recovery state machine (`orchestrator.py`), the transaction ledger (`ledger.py`),
Celery jobs (`tasks.py`), metrics and reports. The React dashboard in `frontend/src/` only talks to the REST API.

```
app state ─► graph ─► 31 checks ─► readiness gate ─► strategy + decision record      (engine, pure)
                                                         │
             API (FastAPI) ─► services ─► orchestrator ─► ledger ─► evidence chain    (backend/dri)
```

## 1. Contributor track

**Add a check.**
1. Add it to the category function in `backend/dri/engine/checks.py` (`_backup_checks`, `_data_checks`,
   `_infra_checks`, `_network_checks`, `_security_checks`, …) as a `CheckResult` with an ID `category.name`
   (for example `network.tls`), a `pass`, `warn` or `fail` result, a message, evidence and a recommendation.
2. A new category also needs an entry in `CATEGORIES` (`checks.py`) and in `WEIGHTS` (`engine/readiness.py`).
3. Make sure `plan_targeted` in `engine/changes.py` selects it for the changes that can affect it, so targeted
   validation runs it.
4. Test it in `backend/tests/` with values that pass, warn and fail.

**Add a failure scenario.**
1. Add it to `SCENARIOS` in `engine/simulator.py` with its parameters, and implement it in `apply_scenario`.
   Scenarios only mutate an isolated copy of the state.
2. Add a test that asserts its decision and failed checks, and that replay gives the same outcome hash.
3. Re-capture `tools/figures/data/scenarios.json` (see "Figures") so it gets its own flow figure.

**Add a recovery step.**
1. Add it to `build_plan` in `orchestrator.py` with a phase, a predicted time, a timeout and a compensation.
2. Mark it `reversible=False` if it cannot be undone; the state machine will then stop in `MANUAL_INTERVENTION`
   instead of compensating it.
3. Test the rollback before it and the manual intervention after it.

## 2. Researcher track

```powershell
python scripts/run_experiments.py            # H1–H7: experiments/results.md, results.json, CSVs, manifest.json
python scripts/run_experiments.py --check    # run twice on fresh databases; fails if the results differ
python scripts/run_experiments.py --seeds 1 100001 200001 --restore-engine postgres
```

- Results are hashed without wall-clock fields; measured timings are reported separately. `results_sha256` covers
  H1–H5 (computed by the research endpoint); `h6_h7_results_sha256` covers H6 and H7 (`dri/engine/research_ext.py`).
- H7 also runs on the experiment-only applications in `experiments/apps/*.json`. They are registered in a throw-away
  in-memory database (`dri/experiment_apps.py`), never seeded into the product database.
- Label every number **simulated** or **measured**. The twin predicts this simulation, not real cloud recovery.
- A change that moves a result must say why in the pull request.

## 3. Operator and maintainer track

- **Stack:** `docker compose up -d --build`; see [RUN_GUIDE.md](RUN_GUIDE.md).
- **Monitoring:** Prometheus scrapes `/metrics`; the Grafana dashboard is provisioned from `deploy/grafana/`.
- **CI:** `.github/workflows/ci.yml` runs the tests on SQLite and on PostgreSQL 16 (checking no scratch database is
  left), the experiments and figures `--check`, and a Docker build.
- **Releases:** update `CHANGELOG.md` and the version in the README, then
  `gh release create vX.Y.Z --title "DR-Intelligence vX.Y.Z" --notes-file <notes>`.
- **Dependencies:** `backend/requirements.lock` pins exact versions; Dependabot opens monthly update PRs.

## Tests

```powershell
cd backend
python -m pytest -q                                            # SQLite: 184 run, 8 PostgreSQL-only skipped
$env:DRI_TEST_PG_ADMIN_URL = "postgresql://dri:...@localhost:5432/dri"
$env:DRI_RESTORE_PG_URL    = $env:DRI_TEST_PG_ADMIN_URL
python -m pytest -q                                            # all 192
pip install coverage; python -m coverage run --source=dri -m pytest -q; python -m coverage report   # 91% on SQLite
```

The PostgreSQL tests create and drop `dri_rt_*` scratch databases and roles; they never touch the main database.
The isolation test expects the main database to contain the application tables (as on a running stack); on an
empty server, create them first, as `.github/workflows/ci.yml` does.

## Real measurements

`experiments/real/` measures a real PostgreSQL failover, injected network faults and restores (R1–R3) in throwaway
containers named `drit-real-*`; it never touches the stack's database. Run it with
`docker compose -f experiments/real/compose.yaml run --rm --build runner` (about 15 minutes; `--quick` for a smoke
test) and see [experiments/real/README.md](experiments/real/README.md).

## Figures

The README's SVG figures are generated, not drawn by hand:

```powershell
python tools/make_figures.py           # regenerate docs/images/
python tools/make_figures.py --check   # CI: fails if docs/images/ is out of date
```

`tools/figures/data/graph.json` and `scenarios.json` are captured from the running stack
(`GET /api/applications/1/graph` and one `POST /api/applications/1/simulations` per scenario). Re-capture them after
changing the reference application or the scenarios. Dashboard screenshots in `docs/images/screenshots/` are taken
from the running stack with headless Edge or Chrome.

## Before you push

```powershell
cd backend; python -m pytest -q; cd ..
python scripts/run_experiments.py --check
python tools/make_figures.py --check
```
