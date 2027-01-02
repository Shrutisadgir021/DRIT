# How I built a disaster-recovery system that refuses to approve itself

*Draft for dev.to or Medium. Publishing needs your own account; copy the text, add the GIF
(`docs/images/demo-tour.gif`) at the top, and link the live demo.*

Most disaster-recovery plans are documents. They say "fail over to the standby region", and nobody finds out whether
that works until the day it has to. Studies of cloud outages keep finding the same thing: the failover itself is
often what fails.

I wanted a tool that treats recovery readiness as something to **measure**, and that says "no" when the evidence is
missing. That became [DR-Intelligence](https://github.com/Shrutisadgir021/DRIT).

## What it does

You describe an application: its components, where they run, and which ones depend on which. DR-Intelligence then:

1. **Builds the dependency graph** and works out the recovery order (auth, database and payment first, then the API,
   then the frontend).
2. **Runs 31 checks** of 18 types: backups, replication, DNS, credentials, capacity, configuration and dependencies.
3. **Picks the cheapest recovery strategy** that meets the RTO, RPO, budget and risk limits, and explains why the
   others were rejected.
4. **Proves backups** by restoring them into a throwaway PostgreSQL database and running test transactions.
5. **Predicts** each plan's outcome with a digital twin, and measures how wrong the twin is.
6. **Writes every decision** to a hash-chained evidence log.

You can click through a read-only recording of the dashboard here:
https://shrutisadgir021.github.io/DRIT/demo/

## The part I'm proudest of: it says no

Thirteen failure scenarios run against the demo banking application. Five end in *approvable*, five in *blocked* and
three in *no feasible strategy*. A plain infrastructure-health check would have approved 6 of 12 scenarios that
cannot actually recover, for example when DNS for the entry point is missing or the recovery cloud's network is
unreachable.

## Simulation, and then reality

The clouds in DR-Intelligence are simulated, which makes the decision logic easy to test but says nothing about real
timings. So I built a second harness that runs a **real** PostgreSQL 16 primary and streaming replica in local
containers, kills the primary, promotes the replica and measures what happens:

- median time from crash to the first commit on the new primary: **3.94 s**, of which **3.47 s** is just noticing
  the failure;
- median data loss: **0 acknowledged commits**; with 100 ms of latency on the replication link: **30**;
- restoring a 995 MiB database: **11 s**.

The surprise was how far some of my model's assumptions were from reality. I had modelled replica promotion as
60 seconds; it took 0.16 s. Failure detection, which I hadn't modelled at all, was 88% of the total. Measuring is
humbling, and it's the only way to know.

## Things I learned

- **Say what is simulated.** Every simulated number in the project is labelled, and the limitations are in the
  README, not hidden.
- **Make results reproducible.** `run_experiments.py --check` reruns every experiment and compares hashes; CI does it
  on every push.
- **Test the safety code hardest.** Fencing, the recovery state machine and reconciliation have the most tests,
  because a bug there loses data.

## Try it

```
git clone https://github.com/Shrutisadgir021/DRIT.git
cd DRIT
docker compose up -d --build
```

Then open http://127.0.0.1:8000. Everything is free and runs on one PC. Issues labelled *good first issue* are a good
place to start if you want to contribute.
