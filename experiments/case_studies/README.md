# Case studies: DRIT on three public outages

> **Disclaimer.** These are models built only from the companies' own public postmortems. They are not the companies'
> real infrastructure, and this work is not affiliated with, reviewed by or endorsed by GitLab, Facebook/Meta or
> Atlassian. Every value that the postmortem does not give is marked as an assumption. DRIT's numbers are predictions
> of its own simulation model, not measurements.

## What this is

The question: if DRIT had been watching these systems, what would its checks and its recovery decision have said
before and during each incident? DRIT does not prevent human error or bad changes, so the test is whether it would
have shown the recovery gaps in advance, and where it would have been blind.

| Case | Source (primary) | Definition |
|---|---|---|
| GitLab.com database outage, 31 Jan 2017 | <https://about.gitlab.com/blog/2017/02/10/postmortem-of-database-outage-of-january-31/> | [gitlab_2017.json](gitlab_2017.json) |
| Facebook backbone and DNS outage, 4 Oct 2021 | <https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/> | [facebook_2021.json](facebook_2021.json) |
| Atlassian site deletion, 5 Apr 2022 | <https://www.atlassian.com/blog/atlassian-engineering/post-incident-review-april-2022-outage> | [atlassian_2022.json](atlassian_2022.json) |

Results: [results.md](results.md) (tables), [results.json](results.json) (everything), and
[case_studies_time_points.csv](case_studies_time_points.csv) (one row per case and time point).

## Method

1. **Model.** Each definition holds an `application` object: a normal registration payload (`ApplicationIn`, the same
   format the Register page sends to `POST /api/applications`). DRIT models one primary and one recovery site, so each
   case maps its real setup onto that, and the JSON `notes` explain the mapping (for example GitLab: primary = the
   production database host, recovery = the hot-standby secondary plus the backups).
2. **Register privately.** The script registers each application in a private in-memory SQLite database with the
   normal code path (`registry.register_application`, then `services.load_state`), exactly like the H7 applications
   (`backend/dri/experiment_apps.py`). It never touches the running stack's database.
3. **Time points.** Each time point applies DRIT state changes to the previous one: existing simulator scenarios
   (`database_failure`, `network_interruption`), attribute changes (for example `replication_status`), the recovery
   points that exist at that moment (real dump files written by the registration code, with the documented ages), and
   strategy parameters (for example a restore rate derived from a documented throughput). It then runs a full
   validation: all checks, readiness, the strategy optimizer and the final decision. Rows are labelled `timeline`
   (the incident), `variant` (only what is registered in DRIT differs) or `sensitivity` (one modelling input changed).
4. **Compare.** Each comparison row states the postmortem's answer and points at DRIT results (a check, the decision,
   a strategy's predicted RTO/RPO, or an analysis). The DRIT column is generated from the results, and every selector
   carries the value the written verdict relies on; the script fails if DRIT's output no longer matches it.
5. **Gaps.** Documented failure factors that DRIT has no check for, or covers only partly, with the check that would
   be needed. No check type was added; these are roadmap candidates.

## Provenance rules

- Every modelled value (environment, policy, component and its type/size, dependency, strategy and parameter, initial
  backups) and every time point, state change and analysis carries provenance:
  - `{"source": "<url>", "quote_or_section": "..."}` for a documented fact. Text in double quotes is verbatim; other
    text is a close paraphrase of the cited section. A `derivation` field shows any arithmetic (for example
    60 Mbit/s = 0.45 GB/min).
  - `{"assumption": "why this value was chosen"}` for anything the source does not give.
  - Both, when a documented fact is encoded through a modelling choice.
- Labels (`name`, `owner`, `description`, component names) need no provenance.
- Values a definition does not set take DRIT's registration defaults (listed under "DRIT defaults in effect" in
  results.md). They are assumptions of the tool.
- Generic assumptions shared by all three cases, fixed before the first run: max RTO 240 min, max RPO 60 min, a very
  high budget so that DRIT's illustrative cost model never decides feasibility, and DRIT's default risk limit (60).
  Every predicted RTO and RPO is reported, so readers can apply their own targets; checks that fire only because of
  an assumption are marked in the "Depends on an assumption?" column.
- The fact base is deliberately small: only facts from the three posts are used, and no outage duration or RTO value
  is stated where the source does not give one.

## How to run

```powershell
python scripts/run_case_studies.py            # writes results.md, results.json, case_studies_time_points.csv
python scripts/run_case_studies.py --check    # also reruns on a fresh database; fails if the results hash differs
cd backend; python -m pytest -q tests/test_case_studies.py
```

Without Python on the host, use the API image with the repository mounted, for example
`docker run --rm -v "<repo>:/repo" -w /repo dri:latest python scripts/run_case_studies.py --check`.

The run is deterministic: no wall-clock fields are in the results, and the hash in results.md covers everything in
results.json except the manifest.

### Showing the applications in the dashboard

`tools/register_case_studies.py` (standard library only) registers the three applications in a running stack in their
T0 (pre-incident) state, with the same payload, and runs the validation the Register page runs after registering.
It skips applications whose name already exists, calls nothing else (no failover, no simulation), and checks that the
reference application (id 1, Banking API) is unchanged.

```powershell
python tools/register_case_studies.py --base-url http://127.0.0.1:8000      # DRI_ADMIN_PASSWORD, default admin123
python tools/register_case_studies.py --snapshot-only                       # read-only: reference application state
```

In the running stack the applications keep ageing (recovery points get older, scheduled validations rerun), so their
readiness can drift from the T0 row in results.md; results.md is the reproducible reference.

## Limitations

- DRIT sees what it is told. Several verdicts depend on what is registered (for GitLab, which backups are in DRIT's
  recovery-point catalogue) and on declared dependencies (for Facebook, DNS and internal tools). The variant rows and
  the "Depends on an assumption?" column make that explicit.
- DRIT's restore test runs on its own simulated dump, not on the companies' data; a passing restore test here means
  the modelled recovery point is usable, nothing more.
- DRIT has no tenant concept, no network component type and no shared component across sites. The mappings in the
  notes work around this and the gaps tables list what is missing.
- Predicted RTOs are size / throughput plus fixed step times. The break-even analyses show how far the assumed sizes
  would have to move to reach the documented outage length.
