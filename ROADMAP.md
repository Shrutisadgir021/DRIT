# Roadmap

Every planned priority up to v3.2.0 has shipped, each with tests, documentation, figures and a verification run.
The items after v3.2.0 come from the [documented limitations](README.md#important-limitations). They are
**proposals, not commitments**, and each one would ship the same way: tests that assert its own values, simulated
and measured numbers labelled, and no paid service.

| Version | Theme | Status |
|---|---|---|
| v3.0 | Simulation-first MVP: readiness validation over a dependency graph, constrained strategy selection, 12 PRD scenarios, approved failover and failback, tamper-evident evidence chain, PDF/JSON reports, RBAC, Docker stack with PostgreSQL, Redis, Celery, Prometheus and Grafana | Released |
| v3.1 | Recovery trust (backup manifests and restore tests), dependency discovery from configuration, parametric strategy search, digital twin (predict, rehearse with hidden faults, calibrate), experiments H2b/H4/H5, *silent backup corruption* scenario | Released |
| v3.2 priorities | PostgreSQL scratch-database restore tests with a least-privilege role and guaranteed cleanup, one cost/RPO/risk model for all strategies, conformal intervals and Brier score, epoch fencing and split-brain detection, pinned dependencies, reproducibility manifest and `--check` | Released |
| **v3.2.0** | Transaction-level reconciliation, recovery state machine with checkpoints, timeouts, retries, compensation and manual intervention, sensitivity analysis, seven runtime fault types, decision record | **Current** |
| unreleased | Real failover, fault and restore measurements (R1–R3), baseline comparison (H6), two more reference applications (H7), webhook alerts, drift since last approval, login rate limiting, default-password warning, optional HTTPS, recorded online demo, Codespaces | Done, not yet tagged |
| next | Check types suggested by the real-world case studies: backup job health and coverage, shared fate between sites, group (multi-tenant) restore tests, drill coverage, logical data integrity ([details](experiments/case_studies/results.md)) | Proposed |
| next | External anchoring of the evidence chain | Proposed |
| planned | Read-only AWS and Azure adapters | Proposed (needs a cloud account) |
| planned | Fault injection inside the product's drills (R2 already measures real faults in a separate harness) | Proposed |
| planned | Measured price inputs from public price lists | Proposed |

Only v3.2.0 is a tagged GitHub release: the repository history starts at v3.2.0, so earlier versions are described
in the [Changelog](CHANGELOG.md) but not tagged.

## Next: external anchoring of the evidence chain

**Problem.** The evidence chain is tamper-evident, not tamper-proof. Someone with database access can rewrite every
record and recompute every hash, and `GET /api/evidence-chain/verify` would still pass.

**Plan.** Periodically publish the chain head (record count and SHA-256) to a store the database administrator does
not control: a signed Git tag, a public append-only log, or a file in a separate repository. Verification then also
checks that the current chain extends the last published head.

**Done when.** A test rewrites the chain in the database and verification fails against the published head.

## Planned: read-only AWS and Azure adapters

**Problem.** Every cloud resource is simulated, so the results show the decision logic, not real recovery.

**Plan.** Adapters that *read* real backups, replicas, IAM roles, capacity and DNS records into the same application
state the simulator produces. Write access (actual failover) stays out of scope until read-only validation has been
compared with real incidents.

**Done when.** The same 31 checks run against a real account in a free tier, with recorded fixtures for CI.

## Planned: fault injection inside the product's drills

**Problem.** The seven runtime faults are modelled by the orchestrator and the twin. The separate harness in
[experiments/real/](experiments/real/README.md) already injects real latency, packet loss and hangs into a throwaway
PostgreSQL pair and measures them (R2), but the product's own drills do not use it yet.

**Plan.** Let a drill start the same throwaway containers, inject the chosen fault with `tc`/`netem` or
`docker pause`, and record the measured step time next to the modelled one. Never on the main stack. Slow disk,
partial database availability, authentication faults and start-up timeouts are not measured yet.

**Done when.** A drill reports both the modelled and the measured step time for each fault type, with cleanup verified.

## Planned: measured price inputs

**Problem.** The cost model uses illustrative prices.

**Plan.** Read published prices (for example the Azure Retail Prices API and the AWS Price List API, both public)
for the instance, storage and transfer types each strategy uses, record the date, and keep the current values as a
labelled fallback. Choosing the instance types that represent each strategy is a design decision to document.

**Done when.** The optimizer's cost breakdown cites a dated price source for every line.

## Also welcome

Kubernetes workloads as components, message-queue lag as an RPO check, an active-active strategy family, measured
price inputs from free public price lists, and more reference applications. See the
[Call for contributors](README.md#call-for-contributors).
