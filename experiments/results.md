# DR-Intelligence simulation experiments

_SIMULATION results computed on an isolated digital-twin copy of this application. They are inputs to the research evaluation, not real AWS/Azure measurements._

## H1: blockers missed by infrastructure-health-only monitoring

| Scenario | DR-Intelligence | Infra-only says recoverable | Missed by infra-only |
|---|---|---|---|
| AWS region / service outage | RECOVERY_APPROVABLE | True | no |
| Primary application service failure | RECOVERY_APPROVABLE | True | no |
| Database failure | RECOVERY_APPROVABLE | True | no |
| Network interruption | RECOVERY_BLOCKED | False | no |
| High network latency | NO_FEASIBLE_STRATEGY | True | **yes** |
| Invalid or expired credentials | RECOVERY_BLOCKED | True | **yes** |
| Missing DNS configuration | RECOVERY_BLOCKED | True | **yes** |
| Replication delay | NO_FEASIBLE_STRATEGY | True | **yes** |
| Recovery-cloud capacity shortage | NO_FEASIBLE_STRATEGY | True | **yes** |
| Authentication dependency outage | RECOVERY_BLOCKED | False | no |
| Backup corruption / untrusted recovery point | RECOVERY_APPROVABLE | True | no |
| Missing recovery configuration | RECOVERY_BLOCKED | True | **yes** |

Infra-only monitoring would approve recovery in **6 of 12** scenarios that DR-Intelligence blocks or rejects.

## H2: selected strategy cost vs always-full-standby (illustrative pricing)

| Scenario | Selected | Selected cost | Full standby cost | Full standby feasible |
|---|---|---|---|---|
| aws_region_outage | warm_standby | 285.7 | 1014.7 | False |
| primary_service_failure | warm_standby | 285.7 | 1014.7 | False |
| database_failure | warm_standby | 285.7 | 1014.7 | False |
| network_interruption | none | - | 1014.7 | False |
| high_latency | none | - | 1014.7 | False |
| invalid_credentials | none | - | 1014.7 | False |
| missing_dns | none | - | 1014.7 | False |
| replication_delay | none | - | 1014.7 | False |
| capacity_shortage | none | - | 1014.7 | False |
| auth_outage | none | - | 1014.7 | False |
| backup_corruption | warm_standby | 285.7 | 1014.7 | False |
| missing_configuration | none | - | 1014.7 | False |

## H3: change-triggered targeted validation vs full validation

| Change | Targeted checks | Full checks | Targeted ms | Full ms | Same blockers | Same decision |
|---|---|---|---|---|---|---|
| Recovery service principal revoked | 6 | 31 | 1.113 | 4.844 | True | True |
| Recovery role loses permissions | 6 | 31 | 0.772 | 3.053 | True | True |
| Recovery capacity reduced to 2 vCPU | 6 | 31 | 0.63 | 2.945 | True | True |
| Backend API: recovery image missing | 4 | 31 | 0.673 | 3.462 | True | True |
| Authentication Service: recovery secret rotated | 2 | 31 | 1.434 | 3.989 | True | True |
| Authentication Service: recovery image missing | 5 | 31 | 0.8 | 2.921 | True | True |
| Accounts Database: recovery secret rotated | 2 | 31 | 0.677 | 2.841 | True | True |
| Accounts Database: schema migrated on primary only | 6 | 31 | 6.66 | 3.351 | True | True |
| Accounts Database: recovery image missing | 5 | 31 | 0.698 | 2.939 | True | True |
| Frontend: recovery image missing | 3 | 31 | 0.69 | 2.963 | True | True |
| Frontend: failover DNS record removed | 3 | 31 | 1.213 | 4.559 | True | True |
| Payment API (3rd party): recovery secret rotated | 2 | 31 | 0.747 | 2.964 | True | True |

Targeted validation executed **50** checks vs **372** for full validation (86.6% fewer) and found the same blockers in **12 of 12** changes.

Timings are in-process milliseconds on a small simulated workload. Check *counts* are the meaningful metric; time savings matter when checks are expensive (real restores, cloud API calls).

## H2b: parametric strategy search vs three fixed strategies

Over 28 policies (max RTO x budget): the parametric search found a feasible plan for **25**, the fixed strategies for **22** (**3** feasible only with the search). Where both were feasible the search was cheaper in **18 of 22** policies, by **181.15** per month on average (linear interpolation between anchors).

Definition: baseline = cheapest of the application's 3 fixed strategies that meets every constraint, evaluated with the same cost/RPO/risk model; saving = baseline cost - search cost; 'cheaper' = saving >= 1% of the baseline cost; averages and counts are over policies where BOTH the baseline and the search are feasible (denominator h2b_both_feasible)

Under the **conservative** model (no improvement until the next anchor) the search is cheaper in **8 of 22** policies (average saving **88.36**) and is the only feasible option in **0**. The saving attributable to the interpolation assumption is the difference between the two. Both columns use one cost, RPO and risk model (same cost, RPO and risk model for fixed and parametric candidates).

| Max RTO | Budget | Parametric (linear) | Cost | Parametric (conservative) | Cost | Best fixed | Cost |
|---|---|---|---|---|---|---|---|
| 8 | 300 | infeasible | - | infeasible | - | infeasible | - |
| 8 | 500 | infeasible | - | infeasible | - | infeasible | - |
| 8 | 800 | Replication + warm standby at 58.33% capacity | 609.69 | infeasible | - | infeasible | - |
| 8 | 1200 | Replication + warm standby at 58.33% capacity | 609.69 | Replication + full standby at 100% capacity | 1014.7 | Full standby | 1014.7 |
| 10 | 300 | infeasible | - | infeasible | - | infeasible | - |
| 10 | 500 | Replication + warm standby at 41.66% capacity | 447.68 | infeasible | - | infeasible | - |
| 10 | 800 | Replication + warm standby at 41.66% capacity | 447.68 | infeasible | - | infeasible | - |
| 10 | 1200 | Replication + warm standby at 41.66% capacity | 447.68 | Replication + full standby at 100% capacity | 1014.7 | Full standby | 1014.7 |
| 12 | 300 | Replication + warm standby at 25% capacity | 285.69 | Replication + warm standby at 25% capacity | 285.7 | Partial / warm standby | 285.7 |
| 12 | 500 | Replication + warm standby at 25% capacity | 285.69 | Replication + warm standby at 25% capacity | 285.7 | Partial / warm standby | 285.7 |
| 12 | 800 | Replication + warm standby at 25% capacity | 285.69 | Replication + warm standby at 25% capacity | 285.7 | Partial / warm standby | 285.7 |
| 12 | 1200 | Replication + warm standby at 25% capacity | 285.69 | Replication + warm standby at 25% capacity | 285.7 | Partial / warm standby | 285.7 |
| 15 | 300 | Replication + warm standby at 17.5% capacity | 212.79 | Replication + warm standby at 25% capacity | 285.7 | Partial / warm standby | 285.7 |
| 15 | 500 | Replication + warm standby at 17.5% capacity | 212.79 | Replication + warm standby at 25% capacity | 285.7 | Partial / warm standby | 285.7 |
| 15 | 800 | Replication + warm standby at 17.5% capacity | 212.79 | Replication + warm standby at 25% capacity | 285.7 | Partial / warm standby | 285.7 |
| 15 | 1200 | Replication + warm standby at 17.5% capacity | 212.79 | Replication + warm standby at 25% capacity | 285.7 | Partial / warm standby | 285.7 |
| 20 | 300 | Replication + warm standby at 5% capacity | 91.29 | Replication + warm standby at 25% capacity | 285.7 | Partial / warm standby | 285.7 |
| 20 | 500 | Replication + warm standby at 5% capacity | 91.29 | Replication + warm standby at 25% capacity | 285.7 | Partial / warm standby | 285.7 |
| 20 | 800 | Replication + warm standby at 5% capacity | 91.29 | Replication + warm standby at 25% capacity | 285.7 | Partial / warm standby | 285.7 |
| 20 | 1200 | Replication + warm standby at 5% capacity | 91.29 | Replication + warm standby at 25% capacity | 285.7 | Partial / warm standby | 285.7 |
| 30 | 300 | Replication + pilot light at 0% capacity | 42.7 | Replication + pilot light at 0% capacity | 42.7 | Partial / warm standby | 285.7 |
| 30 | 500 | Replication + pilot light at 0% capacity | 42.7 | Replication + pilot light at 0% capacity | 42.7 | Partial / warm standby | 285.7 |
| 30 | 800 | Replication + pilot light at 0% capacity | 42.7 | Replication + pilot light at 0% capacity | 42.7 | Partial / warm standby | 285.7 |
| 30 | 1200 | Replication + pilot light at 0% capacity | 42.7 | Replication + pilot light at 0% capacity | 42.7 | Partial / warm standby | 285.7 |
| 45 | 300 | Replication + pilot light at 0% capacity | 42.7 | Replication + pilot light at 0% capacity | 42.7 | Partial / warm standby | 285.7 |
| 45 | 500 | Replication + pilot light at 0% capacity | 42.7 | Replication + pilot light at 0% capacity | 42.7 | Partial / warm standby | 285.7 |
| 45 | 800 | Replication + pilot light at 0% capacity | 42.7 | Replication + pilot light at 0% capacity | 42.7 | Partial / warm standby | 285.7 |
| 45 | 1200 | Replication + pilot light at 0% capacity | 42.7 | Replication + pilot light at 0% capacity | 42.7 | Partial / warm standby | 285.7 |

## H4: digital-twin prediction accuracy (prediction vs sandbox rehearsal)

29 cases (no failure x8, every scenario, every hidden fault, 4 compound cases), grouped 4-fold cross-validation, repeated over 3 seed blocks [1, 100001, 200001]. Each calibrated prediction uses history learned only from the other folds and is rehearsed with new seeds. Ground truth: synthetic: rehearsal step times = model x deterministic per-seed clock factor in [0.90, 1.25] (the twin's prior is uniform [0.85, 1.15]) plus hidden faults. Measured restore wall-clock time is excluded here so the experiment is bit-for-bit reproducible (it is included in API rehearsals).

| Metric (pooled over seed blocks) | Uncalibrated | Calibrated (cross-validated) |
|---|---|---|
| Decision accuracy | 0.8391 | 0.8276 |
| Brier score of P(success) (lower is better; baseline 0.2497) | 0.1465 | 0.136 |
| Actual RTO inside conformal 80% interval | - | 0.9123 (n=57) |
| Confusion TP/FP/TN/FN | 43/14/30/0 | 42/15/30/0 |
| RTO MAE (min) | 1.908 (95% CI [1.388, 2.474]) | 1.315 (95% CI [0.972, 1.772]) |
| RTO bias (min) | 1.83 | 0.034 |
| Actual RTO inside predicted 80% interval | 0.3684 | 0.7895 |
| RPO MAE (min) | 2.0 | 2.0 |

Paired RTO error reduction per case (uncalibrated − calibrated |error|): mean **0.5934** min, 95% bootstrap CI [0.272, 0.943], improved in 0.6842 of 57 pairs.

Spread across seed blocks (min / mean / max):

- accuracy: uncalibrated 0.8276 / 0.8391 / 0.8621; calibrated 0.8276 / 0.8276 / 0.8276
- rto_mae_min: uncalibrated 1.701 / 1.9077 / 2.129; calibrated 1.211 / 1.3147 / 1.401
- interval_coverage: uncalibrated 0.2632 / 0.3684 / 0.4737; calibrated 0.7368 / 0.7895 / 0.8421
- conformal_coverage: uncalibrated - / - / -; calibrated 0.8421 / 0.9123 / 1.0
- brier: uncalibrated 0.1258 / 0.1465 / 0.1568; calibrated 0.1348 / 0.136 / 0.1372

**Unseen fault types** (calibrated only on cases without hidden faults; evaluated on every hidden-fault case): decision accuracy 0.2778, Brier 0.6794, false positives 13 of 18 runs. Hidden faults are by definition invisible to monitoring, so the twin can only express them as uncertainty (P(unseen failure)), not predict them.

Calibration curve of P(success) (cross-validated runs):

| Bin | n | Mean predicted | Observed rate |
|---|---|---|---|
| 0.0-0.2 | 30 | 0.0 | 0.0 |
| 0.6-0.8 | 57 | 0.6711 | 0.7368 |

Scope: predicts recovery outcomes in this controlled simulation environment; it is NOT a claim about real AWS/Azure recovery


Wrong predictions after calibration (first seed block):

- aws_region_outage + hidden lag: FP (recovery completed but missed objectives: actual RPO 20 min > 5 min (predicted 1.0))
- aws_region_outage + hidden slow provisioning: FP (recovery completed but missed objectives: actual RTO 15.658 min > 15 min (predicted 13.647))
- hidden: dns_propagation_delay: FP (recovery completed but missed objectives: actual RTO 16.638 min > 15 min (predicted 13.434))
- hidden: misreported_replication_lag: FP (recovery completed but missed objectives: actual RPO 20 min > 5 min (predicted 1.0))
- hidden: slow_cloud_provisioning: FP (recovery completed but missed objectives: actual RTO 17.51 min > 15 min (predicted 13.57))

## H5: backup faults detected by checksum vs restore test

6 faulty backups: checksum verification detected **2**, the restore test detected **4**; false alarms: 0.

| Dump | Fault | Checksum valid | Restore test valid | Failed data checks |
|---|---|---|---|---|
| with source manifest | no fault | True | True | - |
| with source manifest | byte flipped after backup | False | False | - |
| with source manifest | truncated dump, checksum taken after damage | True | False | row_count, rows_sha256, control_total |
| with source manifest | altered row, checksum taken after damage | True | False | rows_sha256, control_total |
| legacy dump (no manifest) | no fault | True | True | - |
| legacy dump (no manifest) | byte flipped after backup | False | False | - |
| legacy dump (no manifest) | truncated dump, checksum taken after damage | True | True | - |
| legacy dump (no manifest) | altered row, checksum taken after damage | True | True | - |

## Measured on this machine (not simulated)

Restore test of the demo backup, 20 repetitions on PostgreSQL scratch database on postgres:5432 (20 valid, 500 rows). measured on this machine for the demo dump (500 rows). The twin's restore model is for the modelled 40 GB database; these numbers validate the restore pipeline, not the 40 GB duration.

| Phase | Mean ms | Median ms | p90 ms | 95% CI of mean |
|---|---|---|---|---|
| create | 54.063 | 53.754 | 55.644 | [52.604, 55.662] |
| restore | 17.082 | 16.962 | 18.198 | [16.628, 17.537] |
| verify | 3.554 | 3.453 | 4.315 | [3.304, 3.828] |
| transactions | 12.027 | 12.765 | 14.264 | [11.055, 12.844] |
| drop | 26.487 | 26.363 | 28.191 | [25.865, 27.156] |
| total | 134.788 | 132.887 | 137.889 | [131.374, 139.752] |

These numbers vary between runs and machines and are excluded from results_sha256.

## Reproducibility manifest

- code sha256 `d7cbe9a2f1f831b28a7e31080b52e58b8320d6f65cefe20e9b06ffc7b58cc020` (37 files, backend/dri/**/*.py)
- python 3.12.16; packages {'fastapi': '0.170.0', 'SQLAlchemy': '2.1.10', 'networkx': '3.7', 'pydantic': '2.14.4', 'psycopg': '3.3.11', 'reportlab': '5.2.0', 'celery': '5.7.0'}
- database {'dialect': 'sqlite', 'version': '3.46.1', 'restore_engine': 'PostgreSQL scratch database on postgres:5432'}; dependencies pinned in backend/requirements.lock
- status: verified by automated tests (see tests/test_research_repro.py) and `run_experiments.py --check`
- reference time 2026-12-30T05:37:24.230219Z; input sha256 `60f25e774058cd686b57c954c2ecd5a3169fbcde550c65fc5c7aa7a3bad98a15`
- seeds {'h4_seed_blocks': [1, 100001, 200001], 'h4_rehearsal_offset_calibrated': 50000, 'monte_carlo': "string seeds '<run seed>:<strategy>'", 'h4_monte_carlo_samples': 500}
- parameters {'h2b_max_rto_min': [8, 10, 12, 15, 20, 30, 45], 'h2b_budget': [300, 500, 800, 1200], 'h4_folds': 4, 'h4_baseline_cases': 8, 'conformal_alpha': 0.2, 'paramopt_step': 0.01}
- results sha256 `d78abc54a365240aab57cd8b54b6a20e0028dd3d7198dfa6e7b61e7d273ae269` (excluding full_ms, manifest, measured, ms, restore_measured, restore_ms, restore_rows_per_s, targeted_ms, timings, *_ms, reference_time)

All results come from a simulated environment with a synthetic ground truth (simulated clock, hidden faults). They show how the methods behave, not real AWS/Azure performance.
