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
| Recovery service principal revoked | 6 | 31 | 1.188 | 5.34 | True | True |
| Recovery role loses permissions | 6 | 31 | 0.761 | 4.273 | True | True |
| Recovery capacity reduced to 2 vCPU | 6 | 31 | 1.45 | 5.663 | True | True |
| Backend API: recovery image missing | 4 | 31 | 1.28 | 5.185 | True | True |
| Authentication Service: recovery secret rotated | 2 | 31 | 2.204 | 7.503 | True | True |
| Authentication Service: recovery image missing | 5 | 31 | 1.167 | 4.151 | True | True |
| Accounts Database: recovery secret rotated | 2 | 31 | 1.367 | 9.419 | True | True |
| Accounts Database: schema migrated on primary only | 6 | 31 | 4.497 | 4.79 | True | True |
| Accounts Database: recovery image missing | 5 | 31 | 0.88 | 4.571 | True | True |
| Frontend: recovery image missing | 3 | 31 | 0.796 | 3.353 | True | True |
| Frontend: failover DNS record removed | 3 | 31 | 0.729 | 4.735 | True | True |
| Payment API (3rd party): recovery secret rotated | 2 | 31 | 1.788 | 5.477 | True | True |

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

## H6: DRIT strategy selection vs simple fixed policies (simulated)

**Hypothesis.** DRIT never selects a plan that violates a constraint, selects a plan whenever at least one strategy is feasible, and is never more expensive than a fixed policy whose plan is also feasible.

5292 cases = 14 states (healthy + every scenario with default parameters) x 378 policies (max RTO [5, 8, 10, 12, 15, 20, 30, 45, 60] x max RPO [1, 2, 5, 15, 30, 60, 120] x budget [100, 300, 500, 800, 1200, 2000]; engine/sensitivity.py RTO_GRID x RPO_GRID x BUDGET_GRID). Banking API, illustrative pricing. Definition: case = one scenario (or the healthy state) x one (max RTO, max RPO, budget) policy; max risk stays at the application's value. Every policy picks one of the same three evaluated strategies. 'meets' shares are over ALL cases (a policy that picks no plan does not meet anything); 'fully feasible' also requires the risk limit and no mandatory blocker for that strategy; a violation is one violated constraint of the chosen plan (RTO, RPO, Budget, Risk, Mandatory). Saving of DRIT vs a baseline = baseline cost - DRIT cost, averaged over cases where BOTH plans are fully feasible (denominator both_feasible); 'DRIT cheaper' = saving >= 1% of the baseline cost.

Shares are of all cases, with the count in brackets.

| Policy | Plan chosen | Meets RTO | Meets RPO | Meets budget | Meets RTO+RPO+budget | Fully feasible | Cases with a violation | Violations RTO/RPO/Budget/Risk/Mandatory (total) | Mean cost of chosen plans |
|---|---|---|---|---|---|---|---|---|---|
| DRIT optimizer | 0.3583 (1896) | 0.3583 (1896) | 0.3583 (1896) | 0.3583 (1896) | 0.3583 (1896) | 0.3583 (1896) | 0 | 0/0/0/0/0 (0) | 448.56 |
| Always full standby | 1.0000 (5292) | 1.0000 (5292) | 0.9388 (4968) | 0.3333 (1764) | 0.3129 (1656) | 0.1939 (1026) | 4266 | 0/324/3528/0/1890 (5742) | 1014.7 |
| Always warm standby | 1.0000 (5292) | 0.6508 (3444) | 0.9388 (4968) | 0.8333 (4410) | 0.5121 (2710) | 0.2740 (1450) | 3842 | 1848/324/882/0/2268 (5322) | 285.7 |
| Always backup restore | 1.0000 (5292) | 0.2143 (1134) | 0.2653 (1404) | 0.8333 (4410) | 0.0472 (250) | 0.0208 (110) | 5182 | 4158/3888/882/0/3024 (11952) | 137.1 |
| Cheapest, ignoring constraints | 1.0000 (5292) | 0.2143 (1134) | 0.2653 (1404) | 0.8333 (4410) | 0.0472 (250) | 0.0208 (110) | 5182 | 4158/3888/882/0/3024 (11952) | 137.1 |

Cost saving of DRIT vs each baseline, over the cases where BOTH plans are fully feasible (the denominator):

| Baseline | Both feasible (denominator) | Mean saving of DRIT | DRIT cheaper (>= 1%) | Same cost | DRIT more expensive |
|---|---|---|---|---|---|
| Always full standby | 1026 | 418.48 | 580 | 446 | 0 |
| Always warm standby | 1450 | 11.27 | 110 | 1340 | 0 |
| Always backup restore | 110 | 0.0 | 0 | 110 | 0 |
| Cheapest, ignoring constraints | 110 | 0.0 | 0 | 110 | 0 |

In **3396 of 5292** cases no strategy is feasible: DRIT selects no plan (recovery is not approved), while every fixed policy still returns a plan that violates at least one constraint. 'Cheapest, ignoring constraints' picked the same strategy as 'always backup restore' in 5292 of 5292 cases.

**Verdict: held.** DRIT plans violating a constraint: 0; cases with a feasible strategy where DRIT selected none: 0; cases where a feasible baseline plan was cheaper than DRIT's: 0. DRIT searches the same three strategies exhaustively, so (i)-(iii) hold by construction if the implementation is correct; the experiment checks that and quantifies what the fixed policies cost or violate.

Counter-examples: none found.

| Scenario | Cases | With a feasible strategy | DRIT plan full / warm / backup / none | Violating plans: always full / always warm / always backup / cheapest |
|---|---|---|---|---|
| no_failure | 378 | 252 | 42 / 190 / 20 / 126 | 252 / 168 / 358 / 358 |
| aws_region_outage | 378 | 252 | 42 / 190 / 20 / 126 | 252 / 168 / 358 / 358 |
| primary_service_failure | 378 | 252 | 42 / 190 / 20 / 126 | 252 / 168 / 358 / 358 |
| database_failure | 378 | 252 | 42 / 190 / 20 / 126 | 252 / 168 / 358 / 358 |
| network_interruption | 378 | 0 | 0 / 0 / 0 / 378 | 378 / 378 / 378 / 378 |
| high_latency | 378 | 150 | 50 / 90 / 10 / 228 | 288 / 278 / 368 / 368 |
| invalid_credentials | 378 | 0 | 0 / 0 / 0 / 378 | 378 / 378 / 378 / 378 |
| missing_dns | 378 | 0 | 0 / 0 / 0 / 378 | 378 / 378 / 378 / 378 |
| replication_delay | 378 | 108 | 18 / 70 / 20 / 270 | 324 / 288 / 358 / 358 |
| capacity_shortage | 378 | 126 | 126 / 0 / 0 / 252 | 252 / 378 / 378 / 378 |
| auth_outage | 378 | 0 | 0 / 0 / 0 / 378 | 378 / 378 / 378 / 378 |
| backup_corruption | 378 | 252 | 42 / 210 / 0 / 126 | 252 / 168 / 378 / 378 |
| missing_configuration | 378 | 0 | 0 / 0 / 0 / 378 | 378 / 378 / 378 / 378 |
| silent_backup_corruption | 378 | 252 | 42 / 210 / 0 / 126 | 252 / 168 / 378 / 378 |

## H7: generalisation across applications (simulated)

**Hypothesis.** On applications it was not tuned on, the decision logic produces the outcome each scenario's documented intent prescribes (simulator.SCENARIOS[...]['expected'], made explicit as conditions), and the dependency-aware recovery order agrees with the graph's stages.

Definition: each scenario runs with its default parameters on an isolated copy of each application; 'expected' is a list of explicit conditions per scenario (see engine/research_ext.expectation); a scenario is not applicable when the application lacks the component it targets (ScenarioError). Applications come from seed.py (Banking API, the application the logic was developed on) and experiments/apps/*.json.

| Application | Source | Components | Scenarios run | Approvable / Blocked / No feasible | Baseline readiness | Baseline plan (cost) | Mean readiness over scenarios | Recovery order matches stages | Expected outcome met |
|---|---|---|---|---|---|---|---|---|---|
| Banking API (reference) | backend/dri/seed.py | 5 | 13 | 5 / 5 / 3 | 97.5 (High readiness) | warm_standby (285.7) | 90.98 | True | 13 of 13 |
| E-commerce | experiments/apps/ecommerce.json | 6 | 12 (n/a: auth_outage) | 5 / 4 / 3 | 97.5 (High readiness) | warm_standby (387.6) | 91.43 | True | 12 of 12 |
| SaaS Analytics | experiments/apps/saas_analytics.json | 6 | 13 | 6 / 5 / 2 | 97.5 (High readiness) | warm_standby (627.6) | 91.93 | True | 13 of 13 |

Per scenario: decision, selected plan, readiness score, and whether the expected outcome was met.

| Scenario | Expected decision | Banking API | E-commerce | SaaS Analytics |
|---|---|---|---|---|
| aws_region_outage | unchanged from healthy baseline (RECOVERY_APPROVABLE) | RECOVERY_APPROVABLE, warm_standby, 97.5, ok | RECOVERY_APPROVABLE, warm_standby, 97.5, ok | RECOVERY_APPROVABLE, warm_standby, 97.5, ok |
| primary_service_failure | unchanged from healthy baseline (RECOVERY_APPROVABLE) | RECOVERY_APPROVABLE, warm_standby, 97.5, ok | RECOVERY_APPROVABLE, warm_standby, 97.5, ok | RECOVERY_APPROVABLE, warm_standby, 97.5, ok |
| database_failure | unchanged from healthy baseline (RECOVERY_APPROVABLE) | RECOVERY_APPROVABLE, warm_standby, 97.5, ok | RECOVERY_APPROVABLE, warm_standby, 97.5, ok | RECOVERY_APPROVABLE, warm_standby, 97.5, ok |
| network_interruption | RECOVERY_BLOCKED | RECOVERY_BLOCKED, none, 77.9, ok | RECOVERY_BLOCKED, none, 77.2, ok | RECOVERY_BLOCKED, none, 77.2, ok |
| high_latency | any | NO_FEASIBLE_STRATEGY, none, 96.4, ok | NO_FEASIBLE_STRATEGY, none, 96.6, ok | RECOVERY_APPROVABLE, warm_standby, 96.6, ok |
| invalid_credentials | RECOVERY_BLOCKED | RECOVERY_BLOCKED, none, 84.5, ok | RECOVERY_BLOCKED, none, 83.8, ok | RECOVERY_BLOCKED, none, 83.8, ok |
| missing_dns | RECOVERY_BLOCKED | RECOVERY_BLOCKED, none, 95.4, ok | RECOVERY_BLOCKED, none, 95.6, ok | RECOVERY_BLOCKED, none, 95.6, ok |
| replication_delay | not approvable via a replication strategy | NO_FEASIBLE_STRATEGY, none, 92.5, ok | NO_FEASIBLE_STRATEGY, none, 92.5, ok | NO_FEASIBLE_STRATEGY, none, 92.5, ok |
| capacity_shortage | no plan among ['backup_restore', 'warm_standby'] | NO_FEASIBLE_STRATEGY, none, 94.5, ok | NO_FEASIBLE_STRATEGY, none, 95.0, ok | NO_FEASIBLE_STRATEGY, none, 95.4, ok |
| auth_outage | RECOVERY_BLOCKED | RECOVERY_BLOCKED, none, 85.4, ok | n/a | RECOVERY_BLOCKED, none, 85.6, ok |
| backup_corruption | not approvable via backup_restore | RECOVERY_APPROVABLE, warm_standby, 85.0, ok | RECOVERY_APPROVABLE, warm_standby, 85.0, ok | RECOVERY_APPROVABLE, warm_standby, 94.4, ok |
| missing_configuration | RECOVERY_BLOCKED | RECOVERY_BLOCKED, none, 86.2, ok | RECOVERY_BLOCKED, none, 86.5, ok | RECOVERY_BLOCKED, none, 86.5, ok |
| silent_backup_corruption | not approvable via backup_restore | RECOVERY_APPROVABLE, warm_standby, 92.5, ok | RECOVERY_APPROVABLE, warm_standby, 92.5, ok | RECOVERY_APPROVABLE, warm_standby, 95.0, ok |

Dependency-aware recovery order (graph.recovery_order, used by the orchestrator) vs the graph's stages:

- Banking API: order auth -> database -> payment -> api -> frontend; stages [['auth', 'database', 'payment'], ['api'], ['frontend']]; dependencies first True; stages match independently computed levels True; order follows stages True
- E-commerce: order orders_db -> payment -> queue -> search -> api -> web; stages [['orders_db', 'payment', 'queue', 'search'], ['api'], ['web']]; dependencies first True; stages match independently computed levels True; order follows stages True
- SaaS Analytics: order auth -> cache -> objects -> warehouse -> api -> frontend; stages [['auth', 'cache', 'objects', 'warehouse'], ['api'], ['frontend']]; dependencies first True; stages match independently computed levels True; order follows stages True

Mismatches (failed conditions):

- none

**Verdict: held.** On the applications the logic was not tuned on, **25 of 25** applicable scenario runs met their expected outcome; recovery order matches the stages on all applications: True. Reference application (Banking API): 13 of 13. The expected conditions per run are listed in h7_scenarios.csv.

## Measured on this machine (not simulated)

Restore test of the demo backup, 20 repetitions on SQLite in-memory database (fallback: no PostgreSQL server configured (local SQLite mode)) (20 valid, 500 rows). measured on this machine for the demo dump (500 rows). The twin's restore model is for the modelled 40 GB database; these numbers validate the restore pipeline, not the 40 GB duration.

| Phase | Mean ms | Median ms | p90 ms | 95% CI of mean |
|---|---|---|---|---|
| create | 0.054 | 0.044 | 0.076 | [0.041, 0.07] |
| restore | 0.508 | 0.478 | 0.672 | [0.471, 0.553] |
| verify | 1.295 | 1.266 | 1.492 | [1.178, 1.455] |
| transactions | 0.337 | 0.324 | 0.412 | [0.308, 0.373] |
| drop | 0.023 | 0.021 | 0.033 | [0.02, 0.027] |
| total | 2.707 | 2.7 | 3.126 | [2.509, 2.938] |

These numbers vary between runs and machines and are excluded from results_sha256.

## Reproducibility manifest

- code sha256 `5e7b398123771c3d9b200c04bd30edfcdce862e9c0a39dc968f9881356cb156c` (40 files, backend/dri/**/*.py)
- python 3.12.16; packages {'fastapi': '0.170.0', 'SQLAlchemy': '2.1.10', 'networkx': '3.7', 'pydantic': '2.14.4', 'psycopg': '3.3.11', 'reportlab': '5.2.0', 'celery': '5.7.0'}
- database {'dialect': 'sqlite', 'version': '3.46.1', 'restore_engine': 'SQLite in-memory database (fallback: no PostgreSQL server configured (local SQLite mode))'}; dependencies pinned in backend/requirements.lock
- status: verified by automated tests (see tests/test_research_repro.py) and `run_experiments.py --check`
- reference time 2027-01-02T10:24:27.379567Z; input sha256 `60f25e774058cd686b57c954c2ecd5a3169fbcde550c65fc5c7aa7a3bad98a15`
- seeds {'h4_seed_blocks': [1, 100001, 200001], 'h4_rehearsal_offset_calibrated': 50000, 'monte_carlo': "string seeds '<run seed>:<strategy>'", 'h4_monte_carlo_samples': 500}
- parameters {'h2b_max_rto_min': [8, 10, 12, 15, 20, 30, 45], 'h2b_budget': [300, 500, 800, 1200], 'h4_folds': 4, 'h4_baseline_cases': 8, 'conformal_alpha': 0.2, 'paramopt_step': 0.01}
- results sha256 `d78abc54a365240aab57cd8b54b6a20e0028dd3d7198dfa6e7b61e7d273ae269` (H1-H5; excluding full_ms, manifest, measured, ms, restore_measured, restore_ms, restore_rows_per_s, targeted_ms, timings, *_ms, reference_time)
- H6/H7 results sha256 `ca040679ea9989ecbe23ee4549d7e4b0431d325cba9bc2ddeac054f78015f301` (H6 without its per-case table, which is covered by H6.cases_sha256, and H7); H6 per-case table sha256 `c5c1642f1d90d82004d01fd65530fb1f6c5c1c298faff15fa5699bd0047255ab`
- H7 applications: Banking API (backend/dri/seed.py, input sha256 `60f25e774058cd68`); E-commerce (experiments/apps/ecommerce.json, input sha256 `48e4f354b0529268`, definition sha256 `bf5f95e1b2feef0b`); SaaS Analytics (experiments/apps/saas_analytics.json, input sha256 `c0f7201f67850172`, definition sha256 `d0f0de8f96963525`)

All results come from a simulated environment with a synthetic ground truth (simulated clock, hidden faults). They show how the methods behave, not real AWS/Azure performance.
