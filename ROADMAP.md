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
| next | External anchoring of the evidence chain | Proposed |
| planned | Read-only AWS and Azure adapters | Proposed |
| planned | OS-level fault injection in isolated sandboxes | Proposed |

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

## Planned: OS-level fault injection in isolated sandboxes

**Problem.** The seven runtime faults are modelled by the orchestrator and the twin, not injected into the network or
disks.

**Plan.** Real latency, packet loss and slow disks with `tc`/`netem` inside throwaway containers that are created and
destroyed per drill, never on the main stack. Each modelled effect is then measured against its real counterpart.

**Done when.** A drill reports both the modelled and the measured step time for each fault type, with cleanup verified.

## Also welcome

Kubernetes workloads as components, message-queue lag as an RPO check, an active-active strategy family, measured
price inputs from free public price lists, and more reference applications. See the
[Call for contributors](README.md#call-for-contributors).
