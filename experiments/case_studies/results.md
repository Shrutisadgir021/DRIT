# Case studies: DRIT on three public outages

> SIMULATION on models built from public postmortems. They are not the companies' real infrastructure and this work is not affiliated with GitLab, Facebook/Meta or Atlassian. Values marked as assumptions are not from the sources. DRIT's numbers are predictions of its own model, not measurements.

Method: see [README.md](README.md). Each application is registered in a private in-memory database with the normal registration code path; each time point applies DRIT state changes (existing simulator scenarios, attribute changes, recovery points, strategy parameters) to the previous point and runs a full validation (checks, readiness, strategy optimizer, decision). Variant rows (-B) change only what is registered in DRIT; sensitivity rows change one modelling input. Every DRIT statement in the comparison tables is generated from the results and checked against the expected value written in the definition.

## GitLab.com database outage, 31 January 2017

Source: <https://about.gitlab.com/blog/2017/02/10/postmortem-of-database-outage-of-january-31/>  
Definition: `experiments/case_studies/gitlab_2017.json` (sha256 `5c437f48847dedc5`); registered as "Case study: GitLab.com database (Jan 2017)".

Model notes:

- Model built from the public postmortem only. Not affiliated with GitLab. It is not GitLab's real infrastructure.
- Site mapping: DRIT models one primary and one recovery site. Primary = the production PostgreSQL primary host (db1.cluster.gitlab.com). Recovery = the single hot-standby secondary (used by the 'Promote the hot-standby secondary' strategy) plus the backups (used by the 'Restore the database from backup' strategy). Both hosts are in the same GitLab.com environment, not in two clouds; the provider and region strings are labels that DRIT's schema requires.
- Recovery-point catalogue: the postmortem lists pg_dump uploads to S3 as the first backup procedure and says the daily LVM snapshot is 'not really meant to be used for disaster recovery'. The registered application (T0, T1, T2) therefore assumes that DRIT's catalogue for the database contains the pg_dump backups only; the S3 bucket was empty, so no recovery point is registered. Variant rows (-B) register the LVM snapshots instead, because they were the recovery points that actually existed and were used.
- Git repositories and wikis were stored separately and were not affected; they are outside this model.
- Attributes that are not listed in 'application' take DRIT's registration defaults (see results.md, 'DRIT defaults in effect'); they are assumptions of the tool, not facts from the postmortem.

### Time points: what DRIT reports after a full validation

| Time point | State changes from the previous point | Readiness | Decision | Failing / warning checks | Strategies: predicted RTO / RPO |
|---|---|---|---|---|---|
| **T0** [timeline]<br>30 Jan 2017 23:00 UTC (the day before; normal operation, configuration as documented)<br>Day before: hot standby replicating, pg_dump backups silently failing (S3 bucket empty) |  none: the registered T0 state | 83.3 Moderate readiness (approved) | **RECOVERY_APPROVABLE** via full_standby | `backup.integrity:db` FAIL (mandatory; backup_restore): No recovery point exists for PostgreSQL 9.6 database (db1.cluster.gitlab.com). | Promote the hot-standby secondary: RTO 3 min, RPO 1 min, feasible<br>Restore the database from backup: RTO 165 min, RPO unbounded, rejected: RPO: no usable recovery point (RPO unbounded); blocked by `backup.integrity:db` |
| **T0-B** [variant]<br>30 Jan 2017 23:00 UTC<br>T0 with the daily LVM snapshot registered in DRIT as the recovery point | (from T0) Recovery points of PostgreSQL 9.6 database (db1.cluster.gitlab.com): daily LVM snapshot of 30 Jan 01:00 UTC (staging) (1320 min old).<br>Strategy Restore the database from backup: restore_gb_per_min=0.45. | 97.2 High readiness (approved) | **RECOVERY_APPROVABLE** via full_standby | `backup.freshness:db` WARN (advisory; backup_restore): Latest backup is 1320.0 min old; restoring it would exceed the 60 min RPO. | Promote the hot-standby secondary: RTO 3 min, RPO 1 min, feasible<br>Restore the database from backup: RTO 681.67 min, RPO 1320 min, rejected: RTO: predicted RTO 681.67 min > max 240 min; RPO: predicted RPO 1320 min > max 60 min |
| **T1** [timeline]<br>31 Jan 2017 ~23:00 UTC<br>Replication to the secondary broken (WAL segments already removed from the primary) | (from T0) PostgreSQL 9.6 database (db1.cluster.gitlab.com) (recovery): replication_status="broken" | 72.2 At risk (approved) | **NO_FEASIBLE_STRATEGY** | `backup.integrity:db` FAIL (mandatory; backup_restore): No recovery point exists for PostgreSQL 9.6 database (db1.cluster.gitlab.com).<br>`data.replication:db` FAIL (mandatory; full_standby, warm_standby): Replication to the recovery replica of PostgreSQL 9.6 database (db1.cluster.gitlab.com) is broken. | Promote the hot-standby secondary: RTO 3 min, RPO unbounded, rejected: RPO: no usable recovery point (RPO unbounded); blocked by `data.replication:db`<br>Restore the database from backup: RTO 165 min, RPO unbounded, rejected: RPO: no usable recovery point (RPO unbounded); blocked by `backup.integrity:db` |
| **T1-B** [variant]<br>31 Jan 2017 ~23:00 UTC<br>T1 with the LVM snapshots registered (daily 01:00 UTC and manual ~17:20 UTC) | (from T1) Recovery points of PostgreSQL 9.6 database (db1.cluster.gitlab.com): manual LVM snapshot of 31 Jan ~17:20 UTC (340 min old); daily LVM snapshot of 31 Jan 01:00 UTC (staging) (1320 min old).<br>Strategy Restore the database from backup: restore_gb_per_min=0.45. | 86.1 Moderate readiness (approved) | **NO_FEASIBLE_STRATEGY** | `backup.freshness:db` WARN (advisory; backup_restore): Latest backup is 340.0 min old; restoring it would exceed the 60 min RPO.<br>`data.replication:db` FAIL (mandatory; full_standby, warm_standby): Replication to the recovery replica of PostgreSQL 9.6 database (db1.cluster.gitlab.com) is broken. | Promote the hot-standby secondary: RTO 3 min, RPO unbounded, rejected: RPO: no usable recovery point (RPO unbounded); blocked by `data.replication:db`<br>Restore the database from backup: RTO 681.67 min, RPO 340 min, rejected: RTO: predicted RTO 681.67 min > max 240 min; RPO: predicted RPO 340 min > max 60 min |
| **T2** [timeline]<br>31 Jan 2017 ~23:30 UTC<br>Primary data directory wiped by mistake; secondary already wiped, replication broken | (from T1) [scenario database_failure] Primary PostgreSQL 9.6 database (db1.cluster.gitlab.com) down. | 72.2 At risk (approved) | **NO_FEASIBLE_STRATEGY** | `backup.integrity:db` FAIL (mandatory; backup_restore): No recovery point exists for PostgreSQL 9.6 database (db1.cluster.gitlab.com).<br>`data.replication:db` FAIL (mandatory; full_standby, warm_standby): Replication to the recovery replica of PostgreSQL 9.6 database (db1.cluster.gitlab.com) is broken. | Promote the hot-standby secondary: RTO 3 min, RPO unbounded, rejected: RPO: no usable recovery point (RPO unbounded); blocked by `data.replication:db`<br>Restore the database from backup: RTO 165 min, RPO unbounded, rejected: RPO: no usable recovery point (RPO unbounded); blocked by `backup.integrity:db` |
| **T2-B** [variant]<br>31 Jan 2017 ~23:30 UTC<br>T2 with the LVM snapshots registered (the recovery path GitLab actually used) | (from T2) Recovery points of PostgreSQL 9.6 database (db1.cluster.gitlab.com): manual LVM snapshot of 31 Jan ~17:20 UTC (370 min old); daily LVM snapshot of 31 Jan 01:00 UTC (staging) (1350 min old).<br>Strategy Restore the database from backup: restore_gb_per_min=0.45. | 86.1 Moderate readiness (approved) | **NO_FEASIBLE_STRATEGY** | `backup.freshness:db` WARN (advisory; backup_restore): Latest backup is 370.0 min old; restoring it would exceed the 60 min RPO.<br>`data.replication:db` FAIL (mandatory; full_standby, warm_standby): Replication to the recovery replica of PostgreSQL 9.6 database (db1.cluster.gitlab.com) is broken. | Promote the hot-standby secondary: RTO 3 min, RPO unbounded, rejected: RPO: no usable recovery point (RPO unbounded); blocked by `data.replication:db`<br>Restore the database from backup: RTO 681.67 min, RPO 370 min, rejected: RTO: predicted RTO 681.67 min > max 240 min; RPO: predicted RPO 370 min > max 60 min |
| **T2-B-default-rate** [sensitivity]<br>31 Jan 2017 ~23:30 UTC<br>T2-B but with DRIT's default restore rate (2 GB/min), i.e. if the 60 Mbps throttle were not known | (from T2) Recovery points of PostgreSQL 9.6 database (db1.cluster.gitlab.com): manual LVM snapshot of 31 Jan ~17:20 UTC (370 min old); daily LVM snapshot of 31 Jan 01:00 UTC (staging) (1350 min old). | 86.1 Moderate readiness (approved) | **NO_FEASIBLE_STRATEGY** | `backup.freshness:db` WARN (advisory; backup_restore): Latest backup is 370.0 min old; restoring it would exceed the 60 min RPO.<br>`data.replication:db` FAIL (mandatory; full_standby, warm_standby): Replication to the recovery replica of PostgreSQL 9.6 database (db1.cluster.gitlab.com) is broken. | Promote the hot-standby secondary: RTO 3 min, RPO unbounded, rejected: RPO: no usable recovery point (RPO unbounded); blocked by `data.replication:db`<br>Restore the database from backup: RTO 165 min, RPO 370 min, rejected: RPO: predicted RPO 370 min > max 60 min |

Service availability per site from DRIT's dependency graph (component status, reachability and network only; replication and backups are judged by the checks above): T0: primary available, recovery site available; T0-B: primary available, recovery site available; T1: primary available, recovery site available; T1-B: primary available, recovery site available; T2: primary unavailable, recovery site available; T2-B: primary unavailable, recovery site available; T2-B-default-rate: primary unavailable, recovery site available.

### Postmortem vs DRIT

| Question | What the postmortem reports | What DRIT would have reported | Verdict | Depends on an assumption? |
|---|---|---|---|---|
| Would DRIT have shown before the incident that the designated backups did not exist? | The pg_dump backups were not there: the S3 bucket was empty. pg_dump 9.2 ran against a 9.6 database, which errors and terminates. Failure notifications were sent by e-mail but rejected (DMARC not enabled for cron e-mails), so nobody knew backups were failing. | T0: `backup.integrity:db` **FAIL**: No recovery point exists for PostgreSQL 9.6 database (db1.cluster.gitlab.com). | Yes, if the pg_dump/S3 backups are what DRIT catalogues: DRIT reads the recovery-point catalogue itself, so the silent job failure and the rejected e-mails do not hide the missing recovery point. DRIT reports the effect (no recovery point) and blocks backup restoration; it does not know the cause (tool version mismatch). | Depends on the assumption that the pg_dump/S3 backups are DRIT's catalogue for the database. If only the LVM snapshot were catalogued (T0-B), this check passes. |
| Would DRIT have flagged that the recovery points that did exist were far older than the target? | The staging LVM snapshot is taken every 24 h (01:00 UTC) and is "not really meant to be used for disaster recovery". Azure disk snapshots were not enabled for any database server. | T0-B: `backup.integrity:db` **PASS**: Latest backup #1001 is readable and its SHA-256 checksum matches.<br>T0-B: `backup.restore_test:db` **PASS**: Backup #1001 of PostgreSQL 9.6 database (db1.cluster.gitlab.com): 500 rows restored into SQLite in-memory database, 5/5 test transactions passed; row count, content hash and control total match the source manifest.<br>T0-B: `backup.freshness:db` **WARN**: Latest backup is 1320.0 min old; restoring it would exceed the 60 min RPO.<br>T0-B: Restore the database from backup: predicted RTO 681.67 min, RPO 1320 min; rejected: RTO: predicted RTO 681.67 min > max 240 min; RPO: predicted RPO 1320 min > max 60 min | Yes: the snapshot passes the integrity and restore test but DRIT warns that it is 22 h old and rejects backup restoration on RPO. The restore test runs on DRIT's simulated dump, not on GitLab's real snapshot. | The freshness warning and the RPO rejection fire only because the assumed RPO (60 min) is below 1320 min. |
| Would DRIT have shown that the only other recovery path was a single hot standby? | A single PostgreSQL primary and a single secondary in hot-standby mode, used only for failover. No WAL archiving. | T0: decision **RECOVERY_APPROVABLE** (selected: full_standby), readiness 83.3 (Moderate readiness)<br>T0: Promote the hot-standby secondary: predicted RTO 3 min, RPO 1 min; feasible<br>T0: Restore the database from backup: predicted RTO 165 min, RPO unbounded; rejected: RPO: no usable recovery point (RPO unbounded); blocked by `backup.integrity:db` | Partly. DRIT approves recovery at T0 and shows that only one strategy (promote the standby) is feasible, with backup restoration rejected. It has no check that warns when a single replica is the only usable recovery path, and no check for WAL archiving. | The standby's health at T0 uses DRIT defaults (healthy, 1 min lag); the postmortem reports no problem before ~23:00 UTC on 31 Jan. |
| Would DRIT have flagged the replication failure at ~23:00 UTC? | Under load, the secondary's replication lagged and then failed because WAL segments it needed had already been removed from the primary; the secondary needed a manual re-sync, which was not automated nor properly documented in the runbooks. | T1: `data.replication:db` **FAIL**: Replication to the recovery replica of PostgreSQL 9.6 database (db1.cluster.gitlab.com) is broken.<br>T1: decision **NO_FEASIBLE_STRATEGY**, readiness 72.2 (At risk) | Yes, once the replication status is reported as broken: the check is a mandatory failure for standby strategies, and with no backup recovery point DRIT reports that no strategy is feasible, i.e. the application has no recovery path at all from 23:00 UTC. DRIT does not see the lag building up unless the monitored lag exceeds the RPO, and it does not check WAL retention or the re-sync runbook. | The decision relies on the pg_dump catalogue assumption (no recovery point). With the snapshots registered (T1-B) backup restoration is still rejected, on the assumed RPO and RTO. |
| What data loss (RPO) would DRIT predict from the available recovery points, against the ~6 h actually lost? | Recovery used the manual LVM snapshot taken ~17:20 UTC (about 6 h before). Database changes between 17:20 and 23:30 UTC were lost (the post's introduction says 17:20 to 00:00): an estimated at least 5,000 projects, 5,000 comments and roughly 700 users. | T2-B: Restore the database from backup: predicted RTO 681.67 min, RPO 370 min; rejected: RTO: predicted RTO 681.67 min > max 240 min; RPO: predicted RPO 370 min > max 60 min<br>T2: Restore the database from backup: predicted RTO 165 min, RPO unbounded; rejected: RPO: no usable recovery point (RPO unbounded); blocked by `backup.integrity:db` | 370 min (6.2 h) with the snapshots registered, which matches the documented loss window; this agrees by construction, because DRIT's RPO is the age of the newest valid recovery point. Without the snapshots DRIT reports that no usable recovery point exists (RPO unbounded). | None for the value; whether the snapshot is catalogued is the variant assumption. |
| What recovery time (RTO) would DRIT predict for the restore, against the ~18 h it took? | Copying staging to production over network disks throttled to around 60 Mbps took around 18 hours; the database was restored (without webhooks) on 1 Feb at 17:00 UTC, final steps ~18:00 UTC; GitLab.com was down for about 18 hours. | T2-B: Restore the database from backup: predicted RTO 681.67 min, RPO 370 min; rejected: RTO: predicted RTO 681.67 min > max 240 min; RPO: predicted RPO 370 min > max 60 min<br>T2-B-default-rate: Restore the database from backup: predicted RTO 165 min, RPO 370 min; rejected: RPO: predicted RPO 370 min > max 60 min<br>T2-B: break-even at 0.45 GB/min restore and 15 min fixed steps: RTO 240 min needs >= 101.2 GB (0.34 x the modelled 300 GB); RTO 1080 min needs >= 479.2 GB (1.6 x the modelled 300 GB) | DRIT underestimates: about 11.4 h with the documented 60 Mbps throughput and 2.75 h with its default 2 GB/min, against about 18 h. DRIT models restore time as size / throughput plus fixed steps; the postmortem does not break the 18 h down further, so the rest of the difference is not explained here. | The predicted RTO depends on the 300 GB size (derived from '~300 GB removed'), the 60 Mbps throughput (documented) and DRIT's default fixed step times (assumption). |
| What would DRIT have decided at ~23:30 UTC? | Replication was already broken and the secondary had been wiped, so neither host could be restored from. Snapshots available: the 24-hourly staging LVM snapshot (almost 24 h old) and a manual LVM snapshot taken ~17:20 UTC. | T2: decision **NO_FEASIBLE_STRATEGY**, readiness 72.2 (At risk)<br>T2-B: decision **NO_FEASIBLE_STRATEGY**, readiness 86.1 (Moderate readiness)<br>T2-B: Promote the hot-standby secondary: predicted RTO 3 min, RPO unbounded; rejected: RPO: no usable recovery point (RPO unbounded); blocked by `data.replication:db` | No recovery approved. The standby is blocked (replication broken). Backup restoration has no recovery point (T2) or, with the snapshots, exceeds the target RPO and RTO (T2-B); DRIT's decision record lists the smallest policy changes that would make it acceptable. DRIT cannot prevent the mistaken deletion; it shows that no safe recovery path was left. | The T2-B rejection of backup restoration comes from the assumed 60 min RPO and 240 min RTO. |

### Gaps: documented failure factors without a (full) DRIT check

| Documented factor | Covered today? | What DRIT has / lacks | Check that would be needed |
|---|---|---|---|
| Backup failure notifications were sent by e-mail and rejected (DMARC not enabled for cron e-mails), so nobody knew backups were failing. | partial | DRIT reads the recovery-point catalogue directly, so a missing recovery point is reported regardless of the backup job's e-mails (backup.integrity). DRIT's own alert webhook records sent/failed in the audit log, but no readiness check fails when alerts cannot be delivered. | alerting.delivery: the last alert or test alert was delivered (heartbeat), otherwise warn. |
| The backup job used pg_dump 9.2 against a PostgreSQL 9.6 database, which errors and terminates. | partial | The effect (no new recovery point) is caught by backup.integrity / backup.freshness; the cause is invisible to DRIT. | backup.job_health: last backup-job exit status and backup-tool / database version compatibility. |
| No WAL archiving, and Azure disk snapshots were not enabled for any database server. | partial | backup.freshness warns when the newest recovery point is older than the RPO; DRIT does not know which backup mechanisms exist per data store. | backup.coverage: each data component has at least N independent recovery mechanisms, including point-in-time recovery (WAL archiving) where the RPO needs it. |
| WAL segments the secondary needed had already been removed from the primary; max_wal_senders (default 3) had to be raised to 32; max_connections was 8000 ('way too high'). | partial | data.replication warns when the reported lag exceeds the RPO and fails when replication is not healthy; it does not read database settings. | data.wal_retention and configuration.db_limits: retained WAL covers the replica's lag; replication and connection settings within reviewed limits. |
| Re-syncing the secondary was not automated nor properly documented in the runbooks. | none | DRIT's recovery plan covers promote/restore/cutover; replica re-seeding is not a planned or checked step. | runbook.coverage: every recovery and repair step (including replica re-seed) has a tested, automated runbook. |
| Restoring from staging took about 18 hours: staging was on slower Azure VMs in a different region, network disks throttled to around 60 Mbps. | partial | DRIT's RTO uses a configured restore throughput, and the twin's hidden fault slow_restore_throughput can rehearse a slower rate; DRIT does not measure the throughput of the real copy path from where the recovery point is stored. | backup.restore_throughput: measured restore time from the recovery point's actual location, compared with the RTO. |
| An engineer wiped the data directory on the primary by mistake (meant the secondary). | none | Out of DRIT's scope: DRIT does not prevent human error. It shows (T1/T2) that no recovery path was left. | None proposed inside DRIT; a destructive-command guard belongs to the operations tooling. |

### Assumptions in this model

- `primary.provider`: DRIT's schema only accepts aws or azure. 'azure' is used because the postmortem describes Azure disk snapshots for GitLab.com servers and staging on Azure classic; the value has no effect on any check.
- `primary.region`: the region string is a label for the primary host; DRIT requires a region.
- `primary.account_reference`: placeholder label; no account is referenced.
- `recovery.provider`: same reasoning as primary.provider; the secondary is in the same environment as the primary.
- `recovery.region`: the region string is a label for the secondary host.
- `recovery.account_reference`: placeholder label.
- `policy.max_rto_min`: the postmortem states no RTO. 240 min (4 h) is a generic target chosen for all three case studies before running them; every predicted RTO is reported so readers can apply their own target.
- `policy.max_rpo_min`: the postmortem states no RPO. 60 min is a generic target chosen for all three case studies before running them; checks that fire only because of it are marked in the comparison.
- `policy.budget`: set very high so that DRIT's illustrative cost model never decides feasibility; these case studies test recovery gaps, not cost.
- `policy.max_risk`: DRIT's default risk limit (60).
- `policy.currency`: DRIT default; the cost model is illustrative and not a real price.
- `components.app`: the postmortem is about the database; an application tier serving GitLab.com is implied ('GitLab.com down') but not described. Modelled as one compute component.
- `components.app.type`: compute (DRIT type for a stateless service).
- `components.app.recovery_vcpu`: placeholder size; DRIT's capacity check is not meaningful at GitLab.com scale. Chosen so the default 16 vCPU recovery quota is not the deciding factor.
- `components.db.recovery_vcpu`: placeholder size (see components.app.recovery_vcpu).
- `dependencies.app->db`: the application cannot serve GitLab.com without its database; implied by GitLab.com being down until the database was restored, not stated as a dependency.
- `strategies.full_standby`: step durations (promote, verify, cutover: 1 min each) are DRIT defaults, not from the source.
- `strategies.backup_restore`: provision (10 min), verify (3 min) and cutover (2 min) durations and the 2 GB/min restore rate are DRIT defaults unless a time point changes them.
- `create_initial_backups`: DRIT's recovery-point catalogue for the database is the pg_dump/S3 backups (see notes), so no recovery point is registered.
- `time point T0`: a representative pre-incident moment chosen 24 h before T1. The postmortem does not describe 30 Jan; replication is taken as healthy with DRIT's default 1 min lag because no problem is reported before ~23:00 UTC on 31 Jan.
- `time point T0-B`: the snapshot is registered in DRIT although GitLab did not treat it as a DR backup.
- `time point T1, change 1 (set_attributes)`: 'broken' is DRIT's encoding of a replica that no longer replicates; the lag value before the failure is not given, so it is not modelled.
- `time point T1-B`: both snapshots are registered in DRIT.
- `time point T2, change 1 (scenario)`: DRIT's existing 'database_failure' scenario on the primary side encodes the lost primary data. The wiped secondary stays encoded as 'replication broken' (from T1): its host is up but holds no usable copy.
- `time point T2-B`: both snapshots are registered in DRIT.
- `time point T2-B-default-rate`: sensitivity row: shows what DRIT would predict without the documented throughput.

## Facebook backbone and DNS outage, 4 October 2021

Source: <https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/>  
Definition: `experiments/case_studies/facebook_2021.json` (sha256 `3a8b49402dd1d107`); registered as "Case study: Facebook backbone and DNS (Oct 2021)".

Model notes:

- Model built from the public engineering post only. Not affiliated with Facebook or Meta. It is not Facebook's real infrastructure.
- Site mapping: DRIT models one primary and one recovery site. Primary = the data centers serving traffic; recovery = the rest of the data-center fleet. The post does not describe a cross-data-center failover design; the mapping is used because both 'sites' are connected by the same global backbone, which is the documented fact that matters. The provider and region strings are labels that DRIT's schema requires; Facebook runs its own data centers.
- DRIT has no 'network' component type, so the backbone, the authoritative DNS servers, the internal tools and the out-of-band access path are modelled as compute components. Internal tools and out-of-band access are operational prerequisites of recovery, not part of the user-facing service; DRIT can only represent them as components of the application.
- There is no data store in the model: the post describes no data loss. DRIT's 'Backup restoration' strategy therefore means re-provisioning the services in the recovery site.
- The post gives no timestamps and no outage duration; the time points are described relative to the maintenance command.
- Attributes that are not listed in 'application' take DRIT's registration defaults (see results.md, 'DRIT defaults in effect').

### Time points: what DRIT reports after a full validation

| Time point | State changes from the previous point | Readiness | Decision | Failing / warning checks | Strategies: predicted RTO / RPO |
|---|---|---|---|---|---|
| **T0** [timeline]<br>4 Oct 2021, before the routine-maintenance command<br>Normal operation; the audit tool that should stop a harmful command has a latent bug |  none: the registered T0 state | 100 High readiness (approved) | **RECOVERY_APPROVABLE** via backup_restore | none (all checks pass) | Full standby: RTO 2 min, RPO 0 min, feasible<br>Partial / warm standby: RTO 11 min, RPO 0 min, feasible<br>Backup restoration: RTO 15 min, RPO 0 min, feasible |
| **T1** [timeline]<br>4 Oct 2021, after the command<br>Backbone down, data centers disconnected globally, DNS withdrawn, out-of-band access down | (from T0) [scenario network_interruption] Primary cloud network unreachable.<br>[scenario network_interruption] Recovery cloud network unreachable.<br>Global backbone network (primary): status="down"<br>Global backbone network (recovery): status="down"<br>Authoritative DNS servers (edge facilities) (primary): reachable=false<br>Authoritative DNS servers (edge facilities) (recovery): reachable=false<br>Out-of-band network access (primary): status="down"<br>Out-of-band network access (recovery): status="down" | 66.7 Blocked (not approved) | **RECOVERY_BLOCKED** | `application.e2e` FAIL (mandatory; all strategies): Synthetic test transaction in the recovery environment failed: Out-of-band network access: network down; Authoritative DNS servers (edge facilities): network down; Global backbone network: network down; Facebook apps and services (in the data centers): network down; Internal tools used to investigate and resolve outages: network down.<br>`network.dependency:authdns->backbone` FAIL (mandatory; all strategies): Critical dependency Authoritative DNS servers (edge facilities) -> Global backbone network unavailable: Global backbone network is down; recovery network is down.<br>`network.dependency:services->authdns` FAIL (mandatory; all strategies): Critical dependency Facebook apps and services (in the data centers) -> Authoritative DNS servers (edge facilities) unavailable: Authoritative DNS servers (edge facilities) is not reachable from the recovery network (firewall/route); recovery network is down.<br>`network.dependency:services->backbone` FAIL (mandatory; all strategies): Critical dependency Facebook apps and services (in the data centers) -> Global backbone network unavailable: Global backbone network is down; recovery network is down.<br>`network.dependency:tools->authdns` FAIL (mandatory; all strategies): Critical dependency Internal tools used to investigate and resolve outages -> Authoritative DNS servers (edge facilities) unavailable: Authoritative DNS servers (edge facilities) is not reachable from the recovery network (firewall/route); recovery network is down.<br>`network.environment` FAIL (mandatory; all strategies): Recovery cloud network is unreachable. | Full standby: RTO 2 min, RPO 0 min, rejected: blocked by `network.environment`, `network.dependency:services->backbone`, `network.dependency:services->authdns`, `network.dependency:authdns->backbone`, `network.dependency:tools->authdns`, `application.e2e`<br>Partial / warm standby: RTO 11 min, RPO 0 min, rejected: blocked by `network.environment`, `network.dependency:services->backbone`, `network.dependency:services->authdns`, `network.dependency:authdns->backbone`, `network.dependency:tools->authdns`, `application.e2e`<br>Backup restoration: RTO 15 min, RPO 0 min, rejected: blocked by `network.environment`, `network.dependency:services->backbone`, `network.dependency:services->authdns`, `network.dependency:authdns->backbone`, `network.dependency:tools->authdns`, `application.e2e` |

Service availability per site from DRIT's dependency graph (component status, reachability and network only; replication and backups are judged by the checks above): T0: primary available, recovery site available; T1: primary unavailable, recovery site unavailable.

### Postmortem vs DRIT

| Question | What the postmortem reports | What DRIT would have reported | Verdict | Depends on an assumption? |
|---|---|---|---|---|
| Would DRIT have flagged anything before the maintenance command? | During routine maintenance, a command issued to assess global backbone capacity unintentionally took down all connections in the backbone network. An audit tool meant to stop such commands had a bug. | T0: decision **RECOVERY_APPROVABLE** (selected: backup_restore), readiness 100 (High readiness) | No. With the documented configuration every DRIT check passes and recovery is approvable. DRIT validates recovery readiness; it does not see the maintenance command or the audit tool. | All components are assumed healthy at T0 (nothing in the post says otherwise). |
| Would DRIT's dependency model have shown the blast radius of a backbone failure in advance? | Authoritative name servers withdraw their BGP advertisements when they cannot reach the data centers (a health rule); with the backbone gone they all withdrew and the rest of the internet could not find Facebook's servers. The total loss of DNS broke many of the internal tools. | T0: what-if `backbone` fails -> unavailable: authdns, backbone, services, tools; entry points lost: services, tools; still available: oob | Yes for DNS and the internal tools, but only because the model declares the documented dependencies (DNS health rule -> backbone, tools -> DNS). DRIT's what-if impact analysis then lists services, DNS and tools as lost. It does not list out-of-band access, because the post does not say what that path depended on, so no dependency is declared. | Depends on the dependencies being declared in DRIT; DRIT discovers undeclared dependencies only from configuration references (none here). |
| What would DRIT have reported during the outage? | Data centers were not reachable by normal means; primary and out-of-band network access was down; engineers were sent on site and physical/system security slowed access. | T1: decision **RECOVERY_BLOCKED**, readiness 66.7 (Blocked)<br>T1: `network.environment` **FAIL**: Recovery cloud network is unreachable.<br>T1: `network.dependency:tools->authdns` **FAIL**: Critical dependency Internal tools used to investigate and resolve outages -> Authoritative DNS servers (edge facilities) unavailable: Authoritative DNS servers (edge facilities) is not reachable from the recovery network (firewall/route); recovery network is down.<br>T1: `application.e2e` **FAIL**: Synthetic test transaction in the recovery environment failed: Out-of-band network access: network down; Authoritative DNS servers (edge facilities): network down; Global backbone network: network down; Facebook apps and services (in the data centers): network down; Internal tools used to investigate and resolve outages: network down. | Recovery blocked: the recovery network is unreachable, every critical dependency (including tools -> DNS) fails and the synthetic transaction fails. This is correct (there was no reachable site to fail over to) but gives no guidance for the actual recovery (restoring the backbone on site). | The recovery site being on the same backbone is the site-mapping assumption. |
| Would DRIT have covered the recovery drill the company had not run? | Services were brought back gradually to avoid a load surge; 'storm' drills had prepared for that, but they had "never previously run a storm that simulated our global backbone being taken offline". | T1: decision **RECOVERY_BLOCKED**, readiness 66.7 (Blocked) | Partly. DRIT's existing network_interruption scenario, applied to both sites, is a backbone-loss drill on the model (that is how T1 is built) and could have been run in advance; it reports the blocked recovery. DRIT does not track which scenarios have been drilled, and it has no model of the restart load surge. | None beyond the site mapping. |
| Outage duration and predicted RTO | The post gives no outage duration. | T1: decision **RECOVERY_BLOCKED**, readiness 66.7 (Blocked) | No comparison possible: the source gives no duration, and DRIT predicts no RTO while recovery is blocked. | None. |

### Gaps: documented failure factors without a (full) DRIT check

| Documented factor | Covered today? | What DRIT has / lacks | Check that would be needed |
|---|---|---|---|
| A capacity-assessment command took down the whole backbone; the audit tool meant to stop such commands had a bug. | none | Out of DRIT's scope: DRIT validates recovery readiness, not changes before they are applied. | change.preflight: evaluate a planned network change against the dependency graph (what-if impact) before it runs. |
| All data centers share one global backbone; losing it disconnected them all, so no site could take over. | partial | DRIT models each component once per site and cannot express that the primary and the recovery site share one component. The what-if impact analysis shows the loss only within one side. | network.independence: the recovery site must not share a critical component (network, DNS, identity) with the primary. |
| The DNS health rule withdrew every BGP advertisement when the data centers were unreachable, making operational DNS servers unreachable. | partial | If the dependency DNS -> backbone is declared, the impact analysis shows DNS lost with the backbone; DRIT has no notion of a health rule that fails closed everywhere at once. | network.fail_closed_scope: health-based withdrawals must not be able to remove all entry points at once. |
| Primary and out-of-band network access was down. | none | DRIT does not model the operators' access path to the infrastructure; as a component, out-of-band access has no declared dependency, so DRIT cannot see that it shares fate with the backbone. | access.out_of_band: the recovery access path is independent of the production network and DNS, and is tested. |
| The total loss of DNS broke many of the internal tools normally used to investigate and resolve outages. | partial | With tools -> DNS declared, the impact analysis and network.dependency show the tools lost; DRIT does not treat recovery tooling as a prerequisite of recovery. | recovery.tooling_dependencies: tools needed to recover must not depend on the components they are used to repair. |
| Engineers were sent on site; physical and system security slowed access. | none | Not modelled. | access.break_glass: an emergency physical / system access procedure exists and is drilled. |
| Services were brought back gradually to avoid a load surge. | none | DRIT's recovery plan starts components in dependency order but has no load model. | capacity.restart_surge: a staged restart plan keeps load within capacity. |
| They had never previously run a storm drill that simulated the global backbone being taken offline. | partial | DRIT can simulate the scenario (network_interruption on both sides) and keeps simulation records, but no check warns when a critical scenario has never been drilled. | drill.coverage: every scenario that removes a critical shared component was drilled within a set period. |

### Assumptions in this model

- `primary.provider`: DRIT's schema only accepts aws or azure; Facebook runs its own data centers. The value is a placeholder and has no effect on any check.
- `primary.region`: label for the data centers serving traffic.
- `primary.account_reference`: placeholder label.
- `recovery.provider`: placeholder, as primary.provider.
- `recovery.region`: the recovery site is mapped to the rest of the data-center fleet; the post does not describe a failover design (see notes).
- `recovery.account_reference`: placeholder label.
- `policy.max_rto_min`: the post states no RTO. 240 min is the generic target used for all three case studies.
- `policy.max_rpo_min`: the post states no RPO. 60 min is the generic target used for all three case studies; there is no data store in this model, so it has no effect.
- `policy.budget`: set very high so that DRIT's illustrative cost model never decides feasibility.
- `policy.max_risk`: DRIT's default risk limit (60).
- `policy.currency`: DRIT default; the cost model is illustrative.
- `components.services.type`: compute (no finer DRIT type applies).
- `components.services.recovery_vcpu`: placeholder size; DRIT's capacity model is not meaningful at Facebook scale. Sizes keep the total within the default 16 vCPU recovery quota.
- `components.backbone.type`: DRIT has no network component type; modelled as compute (see notes).
- `components.backbone.recovery_vcpu`: placeholder size.
- `components.authdns.type`: modelled as compute (see notes).
- `components.authdns.recovery_vcpu`: placeholder size.
- `components.tools.type`: modelled as compute (see notes).
- `components.tools.recovery_vcpu`: placeholder size.
- `components.oob.type`: modelled as compute (see notes).
- `components.oob.recovery_vcpu`: placeholder size.
- `dependencies.services->authdns`: encoded as the services depending on DNS (clients must resolve the names to reach them).
- `strategies`: DRIT's default strategy set (full standby, warm standby, backup restoration) with default step times; the post describes no failover strategy.
- `time point T0`: all components healthy before the command; the bug is latent and not visible in any attribute DRIT reads.
- `time point T1, change 2 (scenario)`: under the site mapping, the rest of the fleet is on the same backbone, so the recovery site is disconnected too.
- `time point T1, change 4 (set_attributes)`: encoded as reachable=false with status left healthy ('still operational').

## Atlassian site deletion outage, 5 April 2022

Source: <https://www.atlassian.com/blog/atlassian-engineering/post-incident-review-april-2022-outage>  
Definition: `experiments/case_studies/atlassian_2022.json` (sha256 `80278ddf06702b8d`); registered as "Case study: Atlassian site deletion (Apr 2022)".

Model notes:

- Model built from the public post-incident review only. Not affiliated with Atlassian. It is not Atlassian's real infrastructure.
- Scope mapping: DRIT has no notion of tenants. The modelled application is the set of deleted customer sites (883 sites, 775 customers): everything in it was deleted, which is how DRIT can represent a partial, per-tenant loss.
- Site mapping: DRIT models one primary and one recovery site. Primary = the availability zone serving the sites; recovery = the replica in another availability zone (used by 'Fail over to the replica in another availability zone') plus the backups (used by 'Restore each data store from backup'). The provider and region strings are labels that DRIT's schema requires; the excerpt does not name the cloud provider.
- A customer site spans many services and data stores (metadata, identity, product databases, apps); they are modelled as five components. Their sizes are assumptions; the predicted restore time scales with them, so results.md also reports the data size at which the predicted RTO would reach the target and the documented outage length.
- Attributes that are not listed in 'application' take DRIT's registration defaults (see results.md, 'DRIT defaults in effect').

### Time points: what DRIT reports after a full validation

| Time point | State changes from the previous point | Readiness | Decision | Failing / warning checks | Strategies: predicted RTO / RPO |
|---|---|---|---|---|---|
| **T0** [timeline]<br>5 Apr 2022, before 07:38 UTC<br>Normal operation; DR programme as documented (cross-zone replicas, restore-tested point-in-time backups) |  none: the registered T0 state | 100 High readiness (approved) | **RECOVERY_APPROVABLE** via backup_restore | none (all checks pass) | Fail over to the replica in another availability zone: RTO 3 min, RPO 1 min, feasible<br>Restore each data store from backup (point in time): RTO 70 min, RPO 5 min, feasible |
| **T1** [timeline]<br>5 Apr 2022, 08:01 UTC<br>883 sites deleted between 07:38 and 08:01 UTC through a standard workflow; internal monitoring sees nothing | (from T0) no change to DRIT's inputs | 100 High readiness (approved) | **RECOVERY_APPROVABLE** via backup_restore | none (all checks pass) | Fail over to the replica in another availability zone: RTO 3 min, RPO 1 min, feasible<br>Restore each data store from backup (point in time): RTO 70 min, RPO 5 min, feasible |
| **T2** [timeline]<br>5 Apr 2022, 08:17 UTC<br>Major incident declared; operators record the deleted sites' data as lost on the primary and in the replicas | (from T1) [scenario database_failure] Primary Site metadata store down.<br>[scenario database_failure] Primary Product databases down.<br>Site metadata store (recovery): replication_status="deleted_data_replicated"<br>Product databases (recovery): replication_status="deleted_data_replicated" | 88.9 Moderate readiness (approved) | **RECOVERY_APPROVABLE** via backup_restore | `data.replication:metadata` FAIL (mandatory; full_standby, warm_standby): Replication to the recovery replica of Site metadata store is deleted_data_replicated.<br>`data.replication:product_db` FAIL (mandatory; full_standby, warm_standby): Replication to the recovery replica of Product databases is deleted_data_replicated. | Fail over to the replica in another availability zone: RTO 3 min, RPO unbounded, rejected: RPO: no usable recovery point (RPO unbounded); blocked by `data.replication:metadata`, `data.replication:product_db`<br>Restore each data store from backup (point in time): RTO 70 min, RPO 5 min, feasible |

Service availability per site from DRIT's dependency graph (component status, reachability and network only; replication and backups are judged by the checks above): T0: primary available, recovery site available; T1: primary available, recovery site available; T2: primary unavailable, recovery site available.

### Postmortem vs DRIT

| Question | What the postmortem reports | What DRIT would have reported | Verdict | Depends on an assumption? |
|---|---|---|---|---|
| Would DRIT have flagged the recovery gap before the deletion? | The DR program had replication across availability zones with regular failover testing, immutable backups with restore testing, and point-in-time restore of any individual data store. But "we did not have the ability to select a large set of customer sites and restore all of their inter-connected products from backups"; the capabilities covered infrastructure, data corruption, single-service events or single-site deletions, with no runbooks that could be quickly automated at this scale. | T0: decision **RECOVERY_APPROVABLE** (selected: backup_restore), readiness 100 (High readiness)<br>T0: `data.replication:product_db` **PASS**: Replica lag 1 min is within the 60 min RPO.<br>T0: `backup.restore_test:product_db` **PASS**: Backup #2 of Product databases: 500 rows restored into SQLite in-memory database, 5/5 test transactions passed; row count, content hash and control total match the source manifest.<br>T0: `backup.restore_test:metadata` **PASS**: Backup #1 of Site metadata store: 500 rows restored into SQLite in-memory database, 5/5 test transactions passed; row count, content hash and control total match the source manifest. | No. DRIT shows the same green picture as the DR programme: replicas healthy, each data store's backup restore-tested, recovery approvable. DRIT's restore test is per data store, like the capability that existed; it has no check for restoring many tenants across inter-connected stores together. | Healthy replicas and 5-minute recovery points follow the documented DR programme; sizes are assumptions but do not affect this verdict. |
| Would DRIT have detected the deletion while it happened? | 883 sites were deleted between 07:38 and 08:01 UTC; "internal monitoring did not detect an issue because the sites were deleted via a standard workflow"; the first customer ticket arrived at 07:46 UTC and the major incident process started at 08:17 UTC. | T1: identical to T0 (readiness, decision, every check and every strategy estimate) | No. The attributes DRIT reads do not change when data is deleted through a normal API, so DRIT reports exactly what it reported at T0. | Depends on the assumption that DRIT's inputs are the same kind of infrastructure signals as the monitoring that missed it. |
| What would DRIT have decided once the loss was declared? | Restoring took up to 14 days for a subset of customers; the first sites were restored on 8 Apr and all by 18 Apr. | T2: decision **RECOVERY_APPROVABLE** (selected: backup_restore), readiness 88.9 (Moderate readiness)<br>T2: `data.replication:product_db` **FAIL**: Replication to the recovery replica of Product databases is deleted_data_replicated.<br>T2: Fail over to the replica in another availability zone: predicted RTO 3 min, RPO unbounded; rejected: RPO: no usable recovery point (RPO unbounded); blocked by `data.replication:metadata`, `data.replication:product_db`<br>T2: Restore each data store from backup (point in time): predicted RTO 70 min, RPO 5 min; feasible | DRIT would have approved a backup restoration (the standby is blocked because the replicas hold the deletion). That approval would have been wrong in practice: the capability to restore this set of sites together did not exist, and DRIT has no input that tells it so. | The blocked standby comes from the assumption that the deletion was replicated. The approval depends on the assumed sizes and RTO target. |
| What recovery time (RTO) would DRIT have predicted, against up to 14 days? | "we missed our RTO but met our RPO"; outage up to 14 days for a subset; the RTO value is not given in the source. | T2: Restore each data store from backup (point in time): predicted RTO 70 min, RPO 5 min; feasible<br>T2: break-even at 2 GB/min restore and 15 min fixed steps: RTO 240 min needs >= 450 GB (4.09 x the modelled 110 GB); RTO 20160 min needs >= 40290 GB (366.27 x the modelled 110 GB) | 70 min, against up to 14 days. DRIT models restore time as data size / throughput plus fixed steps. Its prediction would reach 14 days only with about 366 times the modelled data; the documented cause (no way to select and restore many sites with their inter-connected products, no automatable runbooks) is not a term in DRIT's model. | The 70 min depends on the assumed sizes (110 GB in total) and DRIT's default 2 GB/min restore rate and step times; the break-even analysis shows how far they would have to move. |
| What data loss (RPO) would DRIT have predicted, against the documented outcome? | No customer lost more than five minutes of data; "we missed our RTO but met our RPO". | T2: Restore each data store from backup (point in time): predicted RTO 70 min, RPO 5 min; feasible | 5 min, matching the documented outcome; this agrees by construction, because the recovery points are modelled 5 min old from that same statement. | The 5 min recovery-point age is derived from the outcome, so this row is a consistency check, not a prediction. |

### Gaps: documented failure factors without a (full) DRIT check

| Documented factor | Covered today? | What DRIT has / lacks | Check that would be needed |
|---|---|---|---|
| The deletion script was given site IDs instead of app IDs, and the deletion API accepted both without a warning. | none | Out of DRIT's scope: DRIT does not validate operational scripts or API calls. | change.preflight: destructive bulk operations show their blast radius (which tenants and stores) and need confirmation. |
| The script was tested in staging, where those IDs did not exist. | none | Not modelled. | None proposed inside DRIT; test-data representativeness belongs to the change process. |
| Internal monitoring did not detect an issue because the sites were deleted via a standard workflow; the first signal was a customer ticket. | none | DRIT reads infrastructure state. Its backup manifests carry row counts and content hashes, but only for backups, not for the live data. | data.logical_integrity: tenant / row counts of the live data against the last backup manifest; alert on large unexpected drops. |
| No ability to select a large set of customer sites and restore all of their inter-connected products from backups; capabilities covered single-service events or single-site deletions. | partial | DRIT restores all data components of one application in one plan, in dependency order, and restore-tests each backup on its own; it has no tenant granularity and no test that restores several stores together and checks them against each other. | backup.group_restore_test: restore a selected set of tenants across every store they span, then run the end-to-end transaction; time it against the RTO. |
| No runbooks that could be quickly automated at this scale. | none | DRIT's own recovery plan is automated, but it only covers whole-application failover / restore. | runbook.coverage: each recovery scenario in the DR scope (including bulk tenant restore) has a tested, automated runbook. |
| Some customer contact information was deleted too. | none | Not modelled. | incident.communication_path: the data needed to contact affected customers is not stored with (and lost with) the data being recovered. |

### Assumptions in this model

- `primary.provider`: DRIT's schema only accepts aws or azure; the excerpt does not name the provider. Placeholder with no effect on any check.
- `primary.region`: label for the serving availability zone.
- `primary.account_reference`: placeholder label.
- `recovery.provider`: placeholder, as primary.provider.
- `recovery.region`: label for the replica's availability zone.
- `recovery.account_reference`: placeholder label.
- `policy.max_rto_min`: the excerpt says the RTO was missed but does not give its value. 240 min is the generic target used for all three case studies; any target below the documented outage (up to 14 days) was missed.
- `policy.max_rpo_min`: the excerpt says the RPO was met but does not give its value. 60 min is the generic target used for all three case studies; it is consistent with 'no customer lost more than five minutes of data'.
- `policy.budget`: set very high so that DRIT's illustrative cost model never decides feasibility.
- `policy.max_risk`: DRIT's default risk limit (60).
- `policy.currency`: DRIT default; the cost model is illustrative.
- `components.product`: the product services of a site are modelled as one compute component.
- `components.product.type`: compute.
- `components.product.recovery_vcpu`: placeholder size; keeps the total within the default 16 vCPU recovery quota.
- `components.apps.type`: compute.
- `components.apps.recovery_vcpu`: placeholder size.
- `components.identity.type`: DRIT's identity type; whether identity data was deleted is not stated, so it stays healthy in every time point.
- `components.identity.recovery_vcpu`: placeholder size.
- `components.metadata.type`: database.
- `components.metadata.recovery_vcpu`: placeholder size.
- `components.metadata.data_size_gb`: not in the source; 10 GB chosen before running. The predicted RTO scales with it (see the break-even analysis).
- `components.product_db`: the product databases are modelled as one data store.
- `components.product_db.type`: database.
- `components.product_db.recovery_vcpu`: placeholder size.
- `components.product_db.data_size_gb`: not in the source; 100 GB chosen before running. The predicted RTO scales with it (see the break-even analysis).
- `dependencies.product->metadata`: a site cannot work without its metadata; the source lists the data stores a site spans but not their criticality.
- `dependencies.product->identity`: users cannot sign in without identity; criticality not stated in the source.
- `dependencies.product->product_db`: the products cannot work without their databases; criticality not stated in the source.
- `dependencies.product->apps`: apps extend the products; modelled as optional. Criticality not stated in the source.
- `strategies.full_standby`: step durations are DRIT defaults.
- `strategies.backup_restore`: step durations and the 2 GB/min restore rate are DRIT defaults.
- `strategies.backup_restore.params.backup_interval_min`: point-in-time restore is modelled as a recovery point every 5 min, consistent with 'no customer lost more than five minutes of data'; used by DRIT's cost model only.
- `time point T0`: all components healthy with DRIT's default replica lag (1 min).
- `time point T1`: DRIT's inputs are infrastructure attributes of the same kind as that monitoring (status, reachability, replication, backups); a deletion through the standard workflow leaves them unchanged, so the state DRIT sees is the T0 state.
- `time point T2, change 1 (scenario)`: DRIT's existing 'database_failure' scenario on the primary side encodes that the modelled sites' data is gone.
- `time point T2, change 2 (scenario)`: as above.
- `time point T2, change 3 (set_attributes)`: the excerpt does not say what happened to the cross-zone replicas. A deletion through a standard workflow is assumed to be replicated, so failing over would not bring the sites back; recovery in the source was from backups.
- `time point T2, change 4 (set_attributes)`: as above.

## Consolidated gaps (roadmap candidates; no check was added in this work)

| Theme | Cases | Covered today? | Checks that would be needed |
|---|---|---|---|
| alert_delivery | gitlab_2017 | partial | alerting.delivery: the last alert or test alert was delivered (heartbeat), otherwise warn. |
| backup_job_health | gitlab_2017 | partial | backup.job_health: last backup-job exit status and backup-tool / database version compatibility.<br>backup.coverage: each data component has at least N independent recovery mechanisms, including point-in-time recovery (WAL archiving) where the RPO needs it. |
| change_safety | gitlab_2017, facebook_2021, atlassian_2022 | none | None proposed inside DRIT; a destructive-command guard belongs to the operations tooling.<br>change.preflight: evaluate a planned network change against the dependency graph (what-if impact) before it runs.<br>change.preflight: destructive bulk operations show their blast radius (which tenants and stores) and need confirmation.<br>None proposed inside DRIT; test-data representativeness belongs to the change process. |
| communication | atlassian_2022 | none | incident.communication_path: the data needed to contact affected customers is not stored with (and lost with) the data being recovered. |
| drill_coverage | facebook_2021 | partial | drill.coverage: every scenario that removes a critical shared component was drilled within a set period. |
| logical_data_loss | atlassian_2022 | none | data.logical_integrity: tenant / row counts of the live data against the last backup manifest; alert on large unexpected drops. |
| recovery_access_path | facebook_2021 | partial | access.out_of_band: the recovery access path is independent of the production network and DNS, and is tested.<br>recovery.tooling_dependencies: tools needed to recover must not depend on the components they are used to repair.<br>access.break_glass: an emergency physical / system access procedure exists and is drilled. |
| replication_internals | gitlab_2017 | partial | data.wal_retention and configuration.db_limits: retained WAL covers the replica's lag; replication and connection settings within reviewed limits. |
| restart_load | facebook_2021 | none | capacity.restart_surge: a staged restart plan keeps load within capacity. |
| restore_at_scale | gitlab_2017, atlassian_2022 | partial | backup.restore_throughput: measured restore time from the recovery point's actual location, compared with the RTO.<br>backup.group_restore_test: restore a selected set of tenants across every store they span, then run the end-to-end transaction; time it against the RTO. |
| runbooks | gitlab_2017, atlassian_2022 | none | runbook.coverage: every recovery and repair step (including replica re-seed) has a tested, automated runbook.<br>runbook.coverage: each recovery scenario in the DR scope (including bulk tenant restore) has a tested, automated runbook. |
| shared_fate | facebook_2021 | partial | network.independence: the recovery site must not share a critical component (network, DNS, identity) with the primary.<br>network.fail_closed_scope: health-based withdrawals must not be able to remove all entry points at once. |

## DRIT defaults in effect

Values a definition does not set take DRIT's registration defaults. They are assumptions of the tool, not facts from the postmortems:

```json
{
  "recovery_environment": {
    "network_up": true,
    "latency_ms": 40,
    "available_vcpu": 16,
    "credential_valid": true,
    "required_permissions": [
      "compute.start",
      "network.configure",
      "storage.read",
      "database.promote",
      "dns.write"
    ],
    "granted_permissions": [
      "compute.start",
      "network.configure",
      "storage.read",
      "database.promote",
      "dns.write"
    ],
    "serving_traffic": false,
    "credential_expires_at": "registration time + 90 days"
  },
  "recovery_resources": {
    "compute": {
      "status": "healthy",
      "reachable": true,
      "can_start": true
    },
    "database": {
      "status": "healthy",
      "reachable": true,
      "can_start": true,
      "schema_version": "v1",
      "credential_valid": true,
      "replication_status": "healthy",
      "replication_lag_min": 1.0
    },
    "identity": {
      "status": "healthy",
      "reachable": true,
      "can_start": true,
      "credential_valid": true
    }
  },
  "entry_point_recovery_resources": {
    "dns_configured": true
  },
  "strategies": {
    "full_standby": {
      "standby_fraction": 1.0,
      "uses_replication": true,
      "promote_min": 1.0,
      "verify_min": 1.0,
      "cutover_min": 1.0,
      "base_risk": 10
    },
    "warm_standby": {
      "standby_fraction": 0.25,
      "uses_replication": true,
      "scale_min": 8.0,
      "promote_min": 1.0,
      "verify_min": 1.5,
      "cutover_min": 1.5,
      "base_risk": 20
    },
    "backup_restore": {
      "standby_fraction": 0.0,
      "uses_replication": false,
      "provision_min": 10.0,
      "restore_gb_per_min": 2.0,
      "verify_min": 3.0,
      "cutover_min": 2.0,
      "base_risk": 35,
      "backup_interval_min": 60.0
    }
  },
  "pricing": {
    "label": "Illustrative pricing inputs for algorithm demonstration. Not actual AWS or Azure prices.",
    "currency": "INR",
    "period": "month",
    "period_hours": 720,
    "vcpu_hour": 0.15,
    "storage_gb_month": 0.5,
    "transfer_gb": 1.0,
    "monthly_change_ratio": 0.5,
    "backup_retention_copies": 3,
    "drills_per_period": 1,
    "recovery_drill_hours": 2,
    "backup_operation": 0.02
  },
  "restore_test": "the latest backup of each data component is restored into an in-memory SQLite database and checked against its manifest (row count, content hash, control total) plus test transactions"
}
```

## Reproducibility

- results sha256 `a139d20f7c540fb31c474824b12c546a462395fc18d60d1adef3b0a6943b7e49` (everything in results.json except the manifest)
- input sha256 `e4c8d3bfb985627b2072881a74c934fdf711d6a3251654fb310bc5ad03b57a6f` (the three definition files)
- `gitlab_2017.json` `5c437f48847dedc5`; `facebook_2021.json` `3a8b49402dd1d107`; `atlassian_2022.json` `80278ddf06702b8d`
- rerun: `python scripts/run_case_studies.py --check` (second run on a fresh database must give the same hash)
