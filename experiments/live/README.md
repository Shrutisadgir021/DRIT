# experiments/live: a real application, real state, real failures

Everything else in DRIT is simulated or modelled. Here a real open-source application, [Gitea](https://gitea.com)
1.27.3 with PostgreSQL 16, runs on this PC in Docker, split over two local "sites". `tools/live_collector.py` reads its
real state from the running containers and pushes it into DRIT through the REST API. `run_live.py` injects real
failures one at a time and records how DRIT's checks and decisions react. Results: `results.md` (tables) and
`results.json` (raw data).

**Local containers, not a cloud.** Both "sites" run on one Docker host, one bridge network and one disk.

## Architecture

```
                    127.0.0.1:3080
                         |
              drit-live-proxy (Caddy, 172.29.37.30)   entry point; stands in for DNS / traffic switch
              upstream switched via admin API :2019
                 |                              .
   primary site  v                              .  recovery site (upstream after failover)
   drit-live-gitea        (172.29.37.11) ----.  .  drit-live-gitea-recovery (172.29.37.21, profile "failover",
   drit-live-pg-primary   (172.29.37.10) <---'  .     created but not started; points at the replica)
        |  streaming replication (async) -------> drit-live-pg-replica (172.29.37.20, pg_basebackup -R)
   drit-live-backup  pg_dump -Fc every 5 min      drit-live-restore-check (172.29.37.22): scratch PostgreSQL for
        `--> volume drit-live-backups ----------->   real restore tests of the newest dump (read-only mount)
   volume drit-live-gitea-data (git repos) -----> drit-live-repo-sync: cp -a every 60 s into
                                                   volume drit-live-gitea-recovery-data
```

| container | site | what it is |
|---|---|---|
| `drit-live-pg-primary` | primary | PostgreSQL 16, `wal_level=replica`, `wal_sender_timeout=10s` |
| `drit-live-gitea` | primary | Gitea 1.27.3, configured only by environment (PostgreSQL, `INSTALL_LOCK=true`, mail off, SSH off, issue indexer in the database) |
| `drit-live-backup` | primary | backup job: `pg_dump -Fc` of the Gitea database every `DRIT_LIVE_BACKUP_INTERVAL_MIN` (default 5) minutes to `gitea-<UTC>.dump`, SHA-256 written at dump time, newest 12 kept |
| `drit-live-pg-replica` | recovery | asynchronous streaming replica (`pg_basebackup -X stream -R`, same pattern as `experiments/real`), `wal_receiver_timeout=10s` |
| `drit-live-gitea-recovery` | recovery | second Gitea, same settings, database host = replica; compose profile `failover`, created but only started on failover |
| `drit-live-restore-check` | recovery | scratch PostgreSQL; the collector restores the newest dump into a throwaway database `drit_rt_*` there |
| `drit-live-repo-sync` | recovery | copies `/data/git/repositories` from the primary Gitea volume to the recovery Gitea volume |
| `drit-live-proxy` | global | Caddy reverse proxy, the only published port (`127.0.0.1:3080`) |

**Git repository files.** Gitea keeps repositories on disk, not in PostgreSQL. The recovery Gitea has its own volume;
`drit-live-repo-sync` copies the repositories into it every `DRIT_LIVE_REPO_SYNC_SECONDS` (default 60) with `cp -a`
(deletions are not propagated, a copy taken during a push can be partial). The volumes are separate, but they are on the
same Docker host and disk, so they share the fate of the host. The copy job mounts both volumes. Attachments, avatars
and LFS objects (`/data/gitea`) are not copied.

**Seed data** (created by `run_live.py` through Gitea itself): the admin `drit-admin` (via `gitea admin user create`, token
via `gitea admin user generate-access-token`), users alice, bob and carol, repositories `alice/handbook`,
`bob/service-api`, `carol/infra` (auto-initialised, plus one commit each through the contents API) and
`drit-admin/drit-live-issues` (the R4 write target), 12 issues with 24 comments written with the `Sudo` header as the
different users.

## How to run

All commands from the repository root (PowerShell or any shell). The DRIT stack must be running
(`http://127.0.0.1:8000`).

The whole experiment, one command (builds the runner image; about 40 minutes; leaves a fresh healthy deployment running):

```
docker compose -f experiments/live/runner.compose.yaml run --rm --build runner
```

Options (append after `runner`): `python run_live.py --only S0,S2` (a subset; `R4` for the failover trials),
`--r4-trials 10`, `--report-only` (re-render `results.md` from `results.json`). Optional host description for the
environment table, in PowerShell before the command:

```
$env:DRIT_LIVE_HOST_OS = (Get-CimInstance Win32_OperatingSystem).Caption
$env:DRIT_LIVE_HOST_CPU = (Get-CimInstance Win32_Processor).Name
$env:DRIT_LIVE_HOST_RAM_GB = [math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory/1GB,1)
$env:DRIT_LIVE_DOCKER_ENGINE = "Docker VMM"
```

The live application by hand:

```
docker compose -f experiments/live/compose.yaml up -d --wait                                   # start
docker compose -f experiments/live/compose.yaml --profile failover create gitea-recovery       # create the standby Gitea
docker compose -f experiments/live/compose.yaml --profile failover --profile collector down    # stop (keeps the data)
docker compose -f experiments/live/compose.yaml --profile failover --profile collector down -v # stop and delete all its data
```

The project name is `drit-live` (set in the file), so `docker compose -p drit-live --profile failover --profile collector
down -v` works from any directory. Gitea is at <http://127.0.0.1:3080> (user `drit-admin`, password
`live-gitea-admin-local-only` after `run_live.py` seeded it).

The collector (image `dri:latest`, the DRIT API image; state kept in the volume `drit-live-collector-state`):

```
docker compose -f experiments/live/compose.yaml --profile collector run --rm collector --once       # once
docker compose -f experiments/live/compose.yaml --profile collector run --rm collector --loop 60    # every 60 s, Ctrl+C to stop
```

It logs in as `operator` (`DRIT_OPERATOR_USER` / `DRIT_OPERATOR_PASSWORD`), registers "Live: Gitea on this PC (real
state)" if it does not exist yet (idempotent, by name), sends only the attributes that changed, runs
`POST /api/applications/{id}/validate` and prints readiness, decision and the failing and warning checks. `--json PATH`
also writes the full record; `--no-validate` only pushes attributes. `DRIT_URL` defaults to
`http://host.docker.internal:8000`.

### Activating the backup checks in the dashboard

DRIT's own backup checks only read backups that DRIT wrote itself (its JSON dump format, files on its own volume). A real
`pg_dump` cannot be registered with DRIT or restored by it. This change therefore adds one optional attribute,
`external_backup`, on the primary-side resource of a database or storage component (`backend/dri/engine/checks.py`:
`external_backup`, `_external_backup_checks`; used by `optimizer.predict_rpo` and `paramopt`). When it is present, the
three backup checks read it instead of DRIT's backups; when it is absent nothing changes. The running stack uses the image
built before this change, so until it is rebuilt (`docker compose up -d --build`) its backup checks report "no recovery
point" for this application. `run_live.py` therefore evaluates every situation twice: with the running stack's
`/validate`, and with the working-tree engine on the same attributes.

## Real signal -> DRIT attribute -> check

| real signal (how it is read) | DRIT attribute (component.side) | check that reads it |
|---|---|---|
| Replica replication: primary `pg_stat_replication` has a `streaming` WAL sender for the replica's IP **and** replica `pg_stat_wal_receiver.status = streaming` -> `healthy`, otherwise `broken`; replica promoted -> `not_replicating`; primary unreachable -> `healthy` only if the replica replayed at least the last primary WAL position seen, else `behind_lost_primary` / `unknown` | `db.recovery.replication_status` (+ `replication_detail`) | `data.replication:db` (fail, mandatory, blocks warm standby) |
| Replica lag: 0 if `pg_last_wal_replay_lsn()` on the replica >= `pg_current_wal_lsn()` on the primary (re-sampled up to 3 times), else `clock_timestamp() - pg_last_xact_replay_timestamp()` on the replica | `db.recovery.replication_lag_min` | `data.replication:db` (warn above RPO); predicted RPO of warm standby |
| Gitea schema version: `SELECT version FROM version` on primary and on replica | `db.primary/recovery.schema_version` (`gitea-migration-N`) | `data.schema:db` |
| Login as the `gitea` role works on each site | `db.primary/recovery.credential_valid` | `security.secret:db` |
| Newest `gitea-*.dump` in the backup volume: mtime, size, SHA-256 recomputed vs the `.sha256` written by the job, `pg_restore --list` exit code and TOC count, REAL restore test: `pg_restore --exit-on-error` into a throwaway database on `drit-live-restore-check`, then SQL on Gitea tables (`version`, users, repositories, issues, comments, orphan issues), restored schema = production schema | `db.primary.external_backup` {file, created_at, size_bytes, sha256, checksum_matches, archive_valid, archive_detail, restore_test, restore_detail} | `backup.integrity:db`, `backup.restore_test:db`, `backup.freshness:db`; predicted RPO of backup restore (working-tree engine) |
| Repository copy on the recovery volume: marker written by the copy job (time, counts), repository count on both volumes, size, manifest hash, `git fsck` of every copied repository | `repos.primary.external_backup` | `backup.integrity:repos`, `backup.restore_test:repos`, `backup.freshness:repos` |
| Recovery volume readable through `drit-live-repo-sync` | `repos.recovery.status`, `.reachable` | `network.dependency:gitea->repos`, `application.e2e` |
| Container state (Docker API `GET /containers/{name}/json`) + image present locally (`GET /images/{image}/json`) | `*.primary/recovery.can_start`, `status` (with the HTTP/SQL probes below) | `infrastructure.startable:*`, `network.dependency:*`, `application.e2e` |
| Recovery Gitea: container created and not failed = cold standby -> `healthy`; running -> its `/api/healthz` | `gitea.recovery.status`, `.standby` | `network.dependency:entry->gitea`, `application.e2e` |
| Gitea `/api/healthz` on the primary (HTTP 200) | `gitea.primary.status` | none (DRIT validates the recovery side; recorded only) |
| PostgreSQL primary reachable and not in recovery | `db.primary.status` | none (recorded only) |
| Replica reachable (psycopg login) | `db.recovery.status`, `.reachable` | `network.dependency:gitea->db`, `application.e2e` |
| Required Gitea settings present and non-empty in the container environment (`GITEA__database__*`, `INSTALL_LOCK`, `SECRET_KEY`, `ROOT_URL`); values never leave the collector, secrets become `secret://` references | `gitea.primary/recovery.config` | `configuration.required:gitea`, `application.e2e` |
| Hash of the same settings without the site-specific database host; for secrets only "missing / same as primary / differs" | `gitea.primary/recovery.config_version` | `configuration.drift:gitea` |
| Caddy admin API `GET /id/entry_proxy/upstreams` answers and the recovery Gitea exists with its fixed address | `entry.recovery.dns_configured` | `network.dns:entry` |
| Current Caddy upstream, and `/api/healthz` through the proxy | `entry.primary.entry_target`, `.entry_http_status`, `.status` | none (recorded only) |
| `drit-live-net` exists; recovery site answers TCP (replica or restore sandbox) | `recovery_env.network_up` | `network.environment`, `application.e2e` |
| Median TCP connect time to the replica (5 samples) | `recovery_env.latency_ms` | `network.latency`; latency factor of predicted RTO |
| Docker engine `NCPU` (the recovery site shares the engine) | `recovery_env.available_vcpu` | `infrastructure.capacity` |
| CPU limit of the recovery containers (`HostConfig.NanoCpus`), database size (`pg_database_size`), repository size | component `recovery_vcpu`, `data_size_gb` | `infrastructure.capacity`; predicted restore time |
| Docker API reachable through the socket | `recovery_env.credential_valid` (expiry removed) | `security.service_principal` |
| Probes: Docker inspect, `docker exec`, superuser on the replica (`pg_promote` needs it), Caddy admin API; `docker.start` = socket reachable (the socket grants all or nothing) | `recovery_env.granted_permissions` vs `required_permissions` | `security.permissions` |

An attribute that cannot be observed in a collection (for example the primary's schema version while the primary is
down) is left unchanged, not invented. DRIT's registration defaults that no real signal backs (`row_checksum`,
`credential_expires_at`) are removed.

## Policy and strategies registered in DRIT

Max RTO 14 min, max RPO 10 min (short on purpose, so the backup situation can be reached within a run), budget
1,000,000 INR. Two strategies, both with DRIT's default step durations: warm standby (promote the replica, start the
recovery Gitea, switch the entry point; DRIT predicts 12 min) and backup restore (DRIT predicts about 15 min with its
defaults, so it is infeasible under the 14 min RTO; `backup_interval_min` 5 as configured). No full standby is registered
because none exists.

## Safety

- The harness and the collector never touch the DRIT stack's containers, volumes or database. They talk to DRIT only
  through its REST API, and only about the application "Live: Gitea on this PC (real state)". The harness refuses any
  docker command that names a DRIT stack container (`drit-api-1`, `drit-postgres-1`, ...).
- The harness manages only the compose project `drit-live` and sidecars `drit-live-netem-*` (removed after use).
  `compose down -v` of this project deletes only `drit-live-*` volumes.
- Passwords in `compose.yaml` are local-only demo defaults (`DRIT_LIVE_*` variables override them). Only the entry point
  is published, on `127.0.0.1`. The collector never stores or sends a secret value.
- The runner and the collector get the Docker socket, which is root-equivalent on the Docker host. Read the scripts
  before running them elsewhere.
- Images used, all free: `gitea/gitea:1.27.3`, `postgres:16`, `caddy:2-alpine`, `python:3.12-slim`, `docker:27-cli`, and
  the local `dri:latest` for the collector service.
