# Threats to validity

This page lists what limits the conclusions that can be drawn from DR-Intelligence's results. It covers the
simulated experiments H1–H7 ([experiments/results.md](../experiments/results.md)) and the measured experiments R1–R3
([experiments/real/results.md](../experiments/real/results.md)). A paper about the project should reuse it.

## Construct validity (do we measure what we claim?)

- **"Actual" RTO in H1–H7 is simulated.** It comes from a simulated clock plus modelled step times, runtime faults
  and hidden faults. It shows how the decision logic behaves, not how long a real AWS-to-Azure recovery takes.
- **Expected outcomes in H7 are our reading of each scenario's intent.** The scenario catalogue
  (`engine/simulator.py`) describes intent in words. The pass/fail conditions in `engine/research_ext.py` turn that
  into code, so a wrong reading would go unnoticed by H7.
- **H6 partly holds by construction.** The optimizer searches the same three strategy families exhaustively, so
  "never infeasible when a feasible plan exists" and "never more expensive than a feasible fixed policy" follow from
  a correct implementation. H6 checks the implementation and measures what the fixed policies cost or violate; it
  does not show that the strategy families themselves are the right ones.
- **R1/R2 measure the database layer only.** RTO_db is the time from killing the primary to the first commit on the
  promoted replica. It excludes provisioning, DNS, application start-up and traffic switching, which dominate a real
  cross-cloud failover.
- **Detection time in R1/R2 is set by our probe settings** (0.5 s interval, 1 s timeout, 3 failures), not by
  PostgreSQL. Other settings give other RTOs.

## Internal validity (could something else explain the results?)

- **R1–R3 ran on one PC.** Other processes on the machine, Docker Desktop's VM (Docker VMM engine, linuxkit kernel)
  and the host disk affect the timings. Trials were repeated (10 crash trials, 5 per fault, 3 restores per size) and
  medians and p95 are reported, but the variance between machines is unknown.
- **Network faults were injected on egress only.** The kernel had no `ifb` device, so netem could not shape incoming
  traffic; "both directions" means egress shaping on both containers. Real asymmetric links behave differently.
- **Cutover is a file switch** that the load generator re-reads, not a DNS or virtual-IP move.
- **Model anchors and prices are assumptions.** The optimizer's interpolation anchors, step times and pricing inputs
  are stated in the API response and the UI. R1–R3 show that several anchors are far from local measurements
  (replica promotion: modelled 60 s, measured 0.163 s).

## External validity (does it generalise?)

- **Three reference applications.** H7 adds an e-commerce and a SaaS analytics topology to the Banking API. All
  three have 5–6 components; large microservice graphs (hundreds of services) are untested.
- **Synthetic data.** The restore experiment uses pgbench data, which compresses very well (995 MiB database, 17.7 MiB
  dump); real data with less redundancy gives larger dumps and different restore speeds.
- **Local containers, not clouds.** Latency between local containers is well under 1 ms; cross-region latency is
  tens of milliseconds, which changes replication lag and RPO.
- **Faults are modelled inside the product.** The seven runtime faults of the orchestrator and twin are modelled. Only
  the R2 experiment injects real faults, and only into its own throwaway containers.

## Reliability (can others repeat it?)

- H1–H7 are deterministic: `python scripts/run_experiments.py --check` reruns them on a fresh database and compares
  two hashes (`results_sha256` for H1–H5, `h6_h7_results_sha256` for H6/H7). CI runs the check on every push.
- R1–R3 are timings and will differ on other machines. The harness, raw per-trial data (`experiments/real/raw/`) and
  environment description are in the repository, and one command reruns everything
  (`docker compose -f experiments/real/compose.yaml run --rm --build runner`, about 15 minutes).
