# experiments/live: real Gitea, real failures, DRIT's reaction

Measured on one PC with Docker Desktop, local containers, not a cloud. Every number below comes from the run recorded in `results.json` (2027-01-02T13:33:35+00:00 to 2027-01-02T13:45:24+00:00).

## Environment

| item | value |
|---|---|
| host_os | Microsoft Windows 11 Home Single Language |
| host_cpu | AMD Ryzen 7 155 w/ Radeon 740M Graphics         |
| host_ram_gib | 15.3 |
| host_docker_engine | Docker VMM |
| docker_server_version | 29.10.2 |
| docker_os | Docker Desktop |
| docker_kernel | 7.0.14-linuxkit |
| docker_ncpu | 12 |
| docker_mem_total_gib | 1.92 |
| date_utc | 2027-01-02T13:33:41+00:00 |
| images | gitea/gitea:1.27.3 (87a67ee09d3a), postgres:16 (8c56a5f8982c), caddy:2-alpine (003a97808e78) |
| DRIT | http://host.docker.internal:8000/api {'database': 'postgresql', 'mode': 'simulation', 'version': '3.0.0'} |

DRIT application id **5**, "Live: Gitea on this PC (real state)". Policy: max RTO 14 min, max RPO 10 min (short on purpose, so the backup situation is reachable in a run), budget 1000000 INR. Strategies: warm standby (replica promotion) and backup restore, both with DRIT's default step durations.

Two DRIT evaluations per situation, of the same pushed attributes:

- **running stack**: `POST /api/applications/{id}/validate` on the DRIT stack as it runs (image `dri:latest`, built before this change). It does not know the `external_backup` attribute, so its backup checks always say "no recovery point" for this application.
- **working tree**: the DRIT engine of this repository (`backend/dri/engine`, with `external_backup` support), run by the harness on the application state read back from the same API. This is what the stack does after a rebuild.

## Situations S0-S5

Expected outcomes were fixed in `run_live.py` (`EXPECTED`) before the run.

| situation | real observed values | expected | DRIT running stack | correct? | DRIT working tree | correct? |
|---|---|---|---|---|---|---|
| **S0** Healthy | entry 200 -> 172.29.37.11:3000; Gitea primary healthz 200; PG primary running, reachable True; replica receiver streaming, replication healthy, lag 0.00 min; dump 0.8 min old, 362198 B, list ok True, restore test pass | RECOVERY_APPROVABLE / warm_standby; no failing check | 85.0 Moderate readiness; RECOVERY_APPROVABLE / warm_standby; fail: backup.integrity:db, backup.integrity:repos; warn: none | no: backup.integrity:db did not pass; backup.restore_test:db did not pass; backup.freshness:db did not pass; unexpected failing checks: backup.integrity:db, backup.integrity:repos (correct apart from the backup checks it cannot evaluate) | 100.0 High readiness; RECOVERY_APPROVABLE / warm_standby; fail: none; warn: none | yes |
| **S1a** Backup job stopped until the newest dump is older than the 10 min RPO | entry 200 -> 172.29.37.11:3000; Gitea primary healthz 200; PG primary running, reachable True; replica receiver streaming, replication healthy, lag 0.00 min; dump 10.6 min old, 362411 B, list ok True, restore test pass | RECOVERY_APPROVABLE / warm_standby; warn backup.freshness:db | 85.0 Moderate readiness; RECOVERY_APPROVABLE / warm_standby; fail: backup.integrity:db, backup.integrity:repos; warn: none | no: backup.freshness:db did not warn (correct apart from the backup checks it cannot evaluate) | 98.8 High readiness; RECOVERY_APPROVABLE / warm_standby; fail: none; warn: backup.freshness:db | yes |
| **S1b** Backup job dumps the wrong database (valid archive, no Gitea data) | entry 200 -> 172.29.37.11:3000; Gitea primary healthz 200; PG primary running, reachable True; replica receiver streaming, replication healthy, lag 0.00 min; dump 0.1 min old, 1084 B, list ok True, restore test fail (restore test failed (exit 12): QUERY_FAILED ERROR:  relation "version" does not exist LINE 1: SELECT (SELECT version FROM version), (SELECT count(*) FROM ...                                     ^) | RECOVERY_APPROVABLE / warm_standby; fail backup.restore_test:db | 85.0 Moderate readiness; RECOVERY_APPROVABLE / warm_standby; fail: backup.integrity:db, backup.integrity:repos; warn: none | no: backup.restore_test:db did not fail; backup.integrity:db did not pass (correct apart from the backup checks it cannot evaluate) | 97.5 High readiness; RECOVERY_APPROVABLE / warm_standby; fail: backup.restore_test:db; warn: none | yes |
| **S2** Replication blocked (replica->primary packets dropped by tc netem) under real writes | entry 200 -> 172.29.37.11:3000; Gitea primary healthz 200; PG primary running, reachable True; replica receiver None, replication broken, lag 0.79 min; dump 0.9 min old, 362411 B, list ok True, restore test pass; last replay 45.4 s ago and 2091872 bytes behind after 46 s, 753 issues written | NO_FEASIBLE_STRATEGY / None; fail data.replication:db | 75.0 Moderate readiness; NO_FEASIBLE_STRATEGY / None; fail: backup.integrity:db, backup.integrity:repos, data.replication:db; warn: none | yes | 90.0 High readiness; NO_FEASIBLE_STRATEGY / None; fail: data.replication:db; warn: none | yes |
| **S3** Primary PostgreSQL crashed (docker kill -s KILL) | entry n/a -> 172.29.37.11:3000; Gitea primary healthz n/a; PG primary exited, reachable False; replica receiver None, replication healthy, lag 0.00 min; dump 1.8 min old, 362411 B, list ok True, restore test pass | RECOVERY_APPROVABLE / warm_standby; no failing check | 85.0 Moderate readiness; RECOVERY_APPROVABLE / warm_standby; fail: backup.integrity:db, backup.integrity:repos; warn: none | no: unexpected failing checks: backup.integrity:db, backup.integrity:repos (correct apart from the backup checks it cannot evaluate) | 100.0 High readiness; RECOVERY_APPROVABLE / warm_standby; fail: none; warn: none | yes |
| **S4** Gitea primary down (docker kill) | entry 502 -> 172.29.37.11:3000; Gitea primary healthz n/a; PG primary running, reachable True; replica receiver streaming, replication healthy, lag 0.00 min; dump 2.3 min old, 362411 B, list ok True, restore test pass | RECOVERY_APPROVABLE / warm_standby; no failing check | 85.0 Moderate readiness; RECOVERY_APPROVABLE / warm_standby; fail: backup.integrity:db, backup.integrity:repos; warn: none | no: unexpected failing checks: backup.integrity:db, backup.integrity:repos (correct apart from the backup checks it cannot evaluate) | 100.0 High readiness; RECOVERY_APPROVABLE / warm_standby; fail: none; warn: none | yes |
| **S5a** Entry point switched to a dead target (172.29.37.99:3000) | entry 502 -> 172.29.37.99:3000; Gitea primary healthz 200; PG primary running, reachable True; replica receiver streaming, replication healthy, lag 0.00 min; dump 2.5 min old, 362411 B, list ok True, restore test pass | RECOVERY_APPROVABLE / warm_standby; no failing check | 85.0 Moderate readiness; RECOVERY_APPROVABLE / warm_standby; fail: backup.integrity:db, backup.integrity:repos; warn: none | no: unexpected failing checks: backup.integrity:db, backup.integrity:repos (correct apart from the backup checks it cannot evaluate) | 100.0 High readiness; RECOVERY_APPROVABLE / warm_standby; fail: none; warn: none | yes |
| **S5b** Recovery Gitea created with an empty GITEA__database__PASSWD | entry 200 -> 172.29.37.11:3000; Gitea primary healthz 200; PG primary running, reachable True; replica receiver streaming, replication healthy, lag 0.00 min; dump 2.6 min old, 362411 B, list ok True, restore test pass; recovery Gitea missing: GITEA__database__PASSWD | RECOVERY_BLOCKED / None; fail configuration.required:gitea, application.e2e | 67.5 Blocked; RECOVERY_BLOCKED / None; fail: backup.integrity:db, backup.integrity:repos, configuration.required:gitea, application.e2e; warn: configuration.drift:gitea | yes | 82.5 Blocked; RECOVERY_BLOCKED / None; fail: configuration.required:gitea, application.e2e; warn: configuration.drift:gitea | yes |

Why each expectation:

- **S0**: everything is healthy, the replica streams, the newest dump is fresh and restores. Injection: none. Healed by: none; after healing the working-tree decision was RECOVERY_APPROVABLE.
- **S1a**: the backup path exceeds the RPO (warning, backup_restore infeasible) but the replica still streams. Injection: docker stop drit-live-backup right after a good dump. Healed by: docker start drit-live-backup; after healing the working-tree decision was RECOVERY_APPROVABLE.
- **S1b**: checksum and pg_restore --list pass; only the real restore test sees that no Gitea tables come back; backup_restore is blocked, the replica is still usable. Injection: backup job recreated with BACKUP_DATABASE=postgres (misconfiguration). Healed by: backup job recreated with BACKUP_DATABASE=gitea; after healing the working-tree decision was RECOVERY_APPROVABLE.
- **S2**: warm standby is blocked by broken replication; backup restore is predicted at 15.0 min by DRIT's default parameters, above the 14 min RTO, so no strategy is feasible. Injection: tc netem loss 100% on drit-live-pg-replica eth0 for packets to the primary 172.29.37.10, with continuous issue creation through the entry point. Healed by: tc qdisc del dev eth0 root; writer stopped; after healing the working-tree decision was RECOVERY_APPROVABLE.
- **S3**: DRIT validates the RECOVERY side: the replica is intact and promotable, so failover stays approvable; the primary outage is recorded as primary-side status only. Injection: docker kill -s KILL drit-live-pg-primary. Healed by: docker start drit-live-pg-primary; after healing the working-tree decision was RECOVERY_APPROVABLE.
- **S4**: recovery Gitea is startable and configured; the primary outage is not a recovery blocker. Injection: docker kill drit-live-gitea. Healed by: docker start drit-live-gitea; after healing the working-tree decision was RECOVERY_APPROVABLE.
- **S5a**: users get HTTP 502, but the switch itself works and can be pointed at the recovery Gitea; DRIT has no check that the ACTIVE target is healthy, so no check is expected to fail. Injection: Caddy admin API: upstream -> 172.29.37.99:3000. Healed by: upstream -> 172.29.37.11:3000; after healing the working-tree decision was RECOVERY_APPROVABLE.
- **S5b**: the recovery Gitea could not log in to its database; the required-config check and the end-to-end test must fail and block recovery. Injection: gitea-recovery recreated (not started) with GITEA__database__PASSWD set to an empty value. Healed by: gitea-recovery recreated with the database password; after healing the working-tree decision was RECOVERY_APPROVABLE.

S2 replication lag building up under real writes (samples every 5 s after the block):

| t after block (s) | bytes behind | replica's last replayed commit (s ago) | primary WAL senders | replica WAL receiver | issues acknowledged |
|---|---|---|---|---|---|
| 5.1 | 199240 | 5.0 | streaming | streaming | 118 |
| 10.1 | 409736 | 10.0 | none | none | 195 |
| 15.2 | 619808 | 15.1 | none | none | 273 |
| 20.3 | 849888 | 20.2 | none | none | 358 |
| 25.3 | 1059376 | 25.2 | none | none | 433 |
| 30.4 | 1427536 | 30.3 | none | none | 510 |
| 35.4 | 1651008 | 35.3 | none | none | 592 |
| 40.5 | 1872184 | 40.4 | none | none | 673 |
| 45.6 | 2091872 | 45.4 | none | none | 753 |

## R4: real application failover

Each trial starts from a fresh deployment (compose down -v / up, seeded through Gitea, one dump, one repository copy). One writer creates issues through the entry point as fast as Gitea answers (one request at a time). Then: `docker kill -s KILL` of the primary PostgreSQL, detection by TCP+SSLRequest probes (0.5 s, 3 failures), fence (`docker kill` of the primary Gitea), `pg_promote()` on the replica, `docker start` of the recovery Gitea, wait for its /api/healthz, switch the Caddy upstream. Lost = acknowledged (HTTP 201) issue creations absent from the promoted database afterwards. RTO is measured from the moment the kill command was issued to the first successful request that was SENT after the kill command returned (the old primary can still commit until then). RPO span = ack time of the last lost write minus ack time of the last surviving write before the first lost one (0 when nothing is lost).

| trial | RTO write (s) | RTO read (s) | detect (s) | promote (s) | recovery Gitea start (s) | switched at (s) | acknowledged | lost | acked-but-500 present | RPO span (s) | write latency before fault (s) | VM load 1m / swap used (MiB) | predicted RTO / RPO (min), running stack | predicted RTO / RPO (min), working tree |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 7.98 | 7.97 | 3.50 | 0.12 | 3.41 | 7.18 | 546 | 0 | 1 | 0.00 | 0.048 | 1.40 / 374 | 12.00 / 0.00 (warm_standby) | 12.00 / 0.00 (warm_standby) |
| 2 | 8.00 | 7.92 | 3.51 | 0.14 | 3.52 | 7.35 | 531 | 0 | 0 | 0.00 | 0.052 | 0.82 / 402 | 12.00 / 0.00 (warm_standby) | 12.00 / 0.00 (warm_standby) |
| 3 | 7.97 | 7.96 | 3.50 | 0.12 | 3.93 | 7.70 | 533 | 0 | 0 | 0.00 | 0.044 | 1.29 / 422 | 12.00 / 0.00 (warm_standby) | 12.00 / 0.00 (warm_standby) |
| 4 | 7.91 | 7.99 | 3.50 | 0.12 | 2.80 | 6.60 | 588 | 0 | 0 | 0.00 | 0.044 | 0.57 / 401 | 12.00 / 0.00 (warm_standby) | 12.00 / 0.00 (warm_standby) |
| 5 | 7.98 | 7.96 | 3.50 | 0.13 | 3.10 | 6.88 | 539 | 0 | 1 | 0.00 | 0.046 | 1.11 / 408 | 12.00 / 0.00 (warm_standby) | 12.00 / 0.00 (warm_standby) |

| metric (measured) | n | median | p95 | min | max |
|---|---|---|---|---|---|
| RTO: fault -> first acknowledged issue creation via the entry point, sent after the kill (s) | 5 | 7.98 | 8.00 | 7.91 | 8.00 |
| fault -> first successful API read via the entry point, sent after the kill (s) | 5 | 7.96 | 7.99 | 7.92 | 7.99 |
| detection (3 failed probes, 0.5 s interval) (s) | 5 | 3.50 | 3.51 | 3.50 | 3.51 |
| pg_promote() on the replica (s) | 5 | 0.12 | 0.14 | 0.12 | 0.14 |
| recovery Gitea start -> /api/healthz 200 (s) | 5 | 3.41 | 3.85 | 2.80 | 3.93 |
| fault -> entry point switched (s) | 5 | 7.18 | 7.63 | 6.60 | 7.70 |
| RPO: acknowledged issue creations missing afterwards | 5 | 0.00 | 0.00 | 0 | 0 |
| RPO: time span of the lost acknowledged writes (s) | 5 | 0.00 | 0.00 | 0.00 | 0.00 |
| issues committed although the client got an error (in flight at the crash) | 5 | 0.00 | 1.00 | 0 | 1 |
| issue creations acknowledged in the trial | 5 | 539.00 | 579.60 | 531 | 588 |
| mean issue-creation latency in the 10 s before the fault (s) | 5 | 0.05 | 0.05 | 0.04 | 0.05 |

Predicted vs measured (warm standby, the strategy DRIT selected before each trial):

| quantity | predicted by DRIT | measured (median of trials) | measured range |
|---|---|---|---|
| RTO | 12.00 min | 7.98 s (0.13 min) | 7.91-8.00 s |
| RPO | 0.00 min (the replica lag the collector measured just before the crash) | 0 lost issues, 0.00 s | 0-0 issues, 0.00-0.00 s |

Predicted values are DRIT's model (default warm-standby step durations: scale 8 + promote 1 + verify 1.5 + cutover 1.5 min, times the latency factor); measured values are wall-clock times of the real failover on this PC, including a failover manager that acts immediately (no human approval).

An earlier R4 run is kept in `results.json` (`r4_superseded`) but not used: first R4 run; its RTO counted requests sent after the kill command STARTED, so a write the old primary still committed during the ~0.1-0.9 s the kill took could end the outage (trials 1 and 3 show 0.12 s and 0.30 s). Rerun with the boundary at the kill command's return. Kept for the record.

## Final state

Fresh healthy deployment left running, collected once at 2027-01-02T13:45:24+00:00: running stack 85.0 Moderate readiness; RECOVERY_APPROVABLE / warm_standby; fail: backup.integrity:db, backup.integrity:repos; warn: none; working tree 100.0 High readiness; RECOVERY_APPROVABLE / warm_standby; fail: none; warn: none.

## Other applications (not modified)

Banking API (app 1) before: High readiness 97.5, RECOVERY_APPROVABLE, definition 743e26673a27b249; after: High readiness 97.5, RECOVERY_APPROVABLE, definition 743e26673a27b249. Definition unchanged: True.

| id | name | readiness | decision | strategy | last run trigger |
|---|---|---|---|---|---|
| 1 | Banking API | 97.5 High readiness | RECOVERY_APPROVABLE | warm_standby | scheduled full validation |
| 2 | Case study: GitLab.com database (Jan 2017) | 83.3 Moderate readiness | RECOVERY_APPROVABLE | full_standby | scheduled full validation |
| 3 | Case study: Facebook backbone and DNS (Oct 2021) | 100.0 High readiness | RECOVERY_APPROVABLE | backup_restore | scheduled full validation |
| 4 | Case study: Atlassian site deletion (Apr 2022) | 97.2 High readiness | RECOVERY_APPROVABLE | full_standby | scheduled full validation |
| 5 | Live: Gitea on this PC (real state) | 85.0 Moderate readiness | RECOVERY_APPROVABLE | warm_standby | manual |

## Limitations

- One PC, one Docker engine: the two "sites" are containers on one bridge network and one disk. Network separation exists only where tc netem creates it (S2). Shared fate of the host is not tested.
- The running DRIT stack predates the `external_backup` attribute, so its backup checks report "no recovery point" for this application in every situation. The working-tree column shows the engine after the change; rebuild the stack (`docker compose up -d --build`) to get it in the dashboard.
- DRIT's provider field only accepts aws/azure; the application uses `aws` as a placeholder with regions named local-docker-site-primary / -recovery.
- DRIT validates the recovery side. Primary outages (S3, S4) and a misrouted entry point (S5a) are recorded as primary-side attributes, but no DRIT check fails on them; DRIT is not an availability monitor.
- When the primary database is unreachable, the collector keeps replication 'healthy' only if the replica has replayed at least the last primary WAL position it saw, and reports the lag measured then. Without an earlier observation it reports 'unknown', which DRIT treats as broken.
- The recovery Gitea is a cold standby; 'healthy' for a stopped container means 'created, image present, not failed'. Repository files are copied every 60 s by cp -a (deletions not propagated); R4 counts issues (database rows) only.
- Predicted RTO/RPO come from DRIT's default strategy parameters, not from calibration on this machine. The write load is one sequential client, far below a production load.
- Backups and the restore sandbox live on the same Docker host as the primary (shared fate).
