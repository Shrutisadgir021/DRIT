---
title: 'DR-Intelligence: dependency-aware, self-validating disaster-recovery readiness for multi-cloud applications'
tags:
  - disaster recovery
  - cloud computing
  - resilience
  - digital twin
  - Python
authors:
  - name: Shruti Sadgir
    orcid: 0000-0000-0000-0000  # TODO: replace with your ORCID iD (free at https://orcid.org)
    affiliation: 1
affiliations:
  - name: TODO institution, city, country
    index: 1
date: 2 January 2027
bibliography: paper.bib
---

<!--
DRAFT for the Journal of Open Source Software (https://joss.theoj.org). Before submitting:
1. fill in the ORCID and affiliation above;
2. archive a tagged release on Zenodo and add the DOI to the README and CITATION.cff;
3. check the JOSS submission requirements (they change over time) and that every claim below still matches
   experiments/results.md and experiments/real/results.md.
JOSS papers are short (roughly 250–1000 words); keep it that way.
-->

# Summary

DR-Intelligence is an open-source system that checks whether an application can actually recover from a disaster
before one happens. It models an application as a dependency graph of components on a primary and a recovery cloud,
runs 31 readiness checks across 18 check types (backups, replication, DNS, credentials, capacity, configuration and
dependencies), and only approves a recovery plan when the evidence supports it. A constrained optimizer selects the
cheapest recovery strategy that meets the recovery time objective (RTO), recovery point objective (RPO), budget and
risk limits; a digital twin predicts each plan's outcome and calibrates itself against rehearsals; backups count
only after they have been restored into an isolated PostgreSQL scratch database and passed test transactions; and
failover runs as a checkpointed state machine with epoch fencing and transaction-level reconciliation. Every
decision is written to a hash-chained evidence log. The system is a FastAPI service with a React dashboard,
PostgreSQL, Celery, Prometheus and Grafana, and runs on one machine with Docker.

# Statement of need

Disaster-recovery (DR) plans are usually documents that are rarely tested, even though outage studies show that
failover itself often fails [@gunawi2016why]. Cloud DR is a trade-off between standby cost and RTO/RPO
[@wood2010disaster; @khoshkholghi2014disaster], and choosing a design under those constraints has been framed as an
optimization problem [@keeton2004designing; @alhazmi2013evaluating]. Practice has moved towards regular recovery
exercises [@krishnan2012weathering] and chaos engineering [@basiri2016chaos; @heorhiadi2016gremlin], but these test
a running system after the fact. DR-Intelligence combines the pieces in one reproducible tool for researchers and
students: dependency-aware readiness checks, constrained strategy selection, a digital twin [@grieves2017digital]
with split-conformal prediction intervals [@angelopoulos2023conformal], fencing to prevent split brain
[@burrows2006chubby; @kleppmann2017designing], and a tamper-evident evidence log [@schneier1999secure].

# Evaluation

Cloud resources are simulated, so most results describe the decision logic, not real cloud performance. Seven
simulated experiments (H1–H7) are deterministic and checked in CI with `run_experiments.py --check`. Among them:
a check of infrastructure health alone would approve 6 of 12 scenarios that cannot recover, which
dependency-aware validation does not approve (H1); over 5,292 policy and scenario combinations the optimizer never selected a plan that violated a
constraint, while an always-full-standby policy violated at least one constraint in 4,266 cases and cost 418.48 more
per month on average where both were feasible (H6); and on two application topologies the logic was not tuned on,
25 of 25 applicable scenario runs produced the expected decision (H7).

A separate harness measures a real PostgreSQL 16 primary/replica failover in local containers
(`experiments/real/`). Over 10 crash trials the median time from killing the primary to the first commit on the
promoted replica was 3.94 s (failure detection 3.47 s, promotion 0.16 s, reconnect 0.31 s), with a median of 0
acknowledged commits lost. Injecting 100 ms of latency on both directions of the replication link raised the median
loss to 30 acknowledged commits, and restoring a 995 MiB database took a median of 11.0 s (90.5 MiB/s). These
measurements show where the model's assumptions are far from reality (replica promotion is modelled as 60 s) and
are reported side by side with the modelled values. Threats to validity are listed in
`docs/THREATS_TO_VALIDITY.md`.

# Acknowledgements

TODO.

# References
