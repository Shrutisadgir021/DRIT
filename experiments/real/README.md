# experiments/real: real measurements (not simulated)

Everything else in DRIT is simulated. This folder holds the project's first real measurements: PostgreSQL 16 failover
and restore, run in local Docker containers. Results are in `results.md` (tables) and `results.json` (raw per-trial
data, summaries, environment). Per-trial commit logs are in `raw/*.csv.gz`.

The numbers describe one PC with Docker Desktop and local containers. They are not cloud numbers.

## Run it

Requirements: Docker with Compose v2 (Docker Desktop on Windows/macOS, or Docker Engine on Linux), internet access for
the first build (pulls `python:3.12-slim`, `docker:27-cli` and `postgres:16`), about 7 GB of free space in Docker's disk
for the 1 GB restore experiment.

From the repository root, in PowerShell or any Linux shell:

```
docker compose -f experiments/real/compose.yaml run --rm --build runner
```

That one command builds the runner image, runs R1, R2 and R3, writes `results.json`, `results.md` and `raw/`, and
removes every container, volume and network it created. The full run recorded in `results.md` took 14.6 min on the
PC used here, not counting the first image build and image pulls.

Options (append after `runner`):

```
docker compose -f experiments/real/compose.yaml run --rm --build runner python harness.py --quick          # ~3 min smoke test
docker compose -f experiments/real/compose.yaml run --rm --build runner python harness.py --only r3 --merge  # redo R3, keep R1/R2 from results.json
docker compose -f experiments/real/compose.yaml run --rm --build runner python harness.py --r1-trials 20 --r2-trials 10
docker compose -f experiments/real/compose.yaml run --rm runner python harness.py --report-only            # re-render results.md
```

Optional host description for the Environment table (the container cannot see the host OS). In PowerShell:

```
$env:DRIT_REAL_HOST_OS = (Get-CimInstance Win32_OperatingSystem).Caption
$env:DRIT_REAL_HOST_CPU = (Get-CimInstance Win32_Processor).Name
$env:DRIT_REAL_HOST_RAM_GB = [math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory/1GB,1)
$env:DRIT_REAL_DOCKER_ENGINE = "WSL2"   # or "Docker VMM", "Hyper-V": Docker Desktop > Settings > General
```

On Linux: `export DRIT_REAL_HOST_OS="$(. /etc/os-release; echo $PRETTY_NAME)"` and so on.

## How it works

`compose.yaml` runs the `drit-real-runner` image (Python 3.12, psycopg 3, Docker CLI, iproute2) with the Docker socket
mounted (`/var/run/docker.sock`), this folder mounted at `/work` and `backend/dri` mounted read-only at `/model`.
`harness.py` drives the host's Docker engine from inside that container:

| file | role |
|---|---|
| `harness.py` | orchestrator: creates the PostgreSQL containers, injects faults, detects, fences, promotes, measures, writes the results |
| `loadgen.py` | load generator: numbered single-row commits at 500/s, logs every acknowledged commit with timestamps and server |
| `Dockerfile`, `compose.yaml` | runner image and the one-command entry point |

- **R1** crash failover: primary + asynchronous streaming replica (`pg_basebackup -X stream -R`), load, `docker kill -s KILL`
  of the primary, health-probe detection, `pg_promote()`, client cutover. 10 trials, each from new volumes.
- **R2** the same under faults, 5 trials each: `tc netem delay 100ms` and `tc netem loss 5%` on the replica's interface
  (egress only, and in a second variant also on the primary->replica direction), and `docker pause` of the primary.
  netem runs in a sidecar container that shares the target's network namespace (`--network container:<name> --cap-add NET_ADMIN`).
- **R3** restore: `pgbench -i -s 7` (~100 MB) and `-s 66` (~1 GB), `pg_dump -Fc`, 3 timed `pg_restore` runs per size.
- The model-vs-measured table reads DRIT's modelled values from `backend/dri` at run time and prints their file:line.
  The model itself is not changed.

## Safety

- The harness only creates and removes containers named `drit-real-pg-*`, `drit-real-netem-*`, `drit-real-r3-*`,
  volumes named `drit-real-vol-*` and the network `drit-real-net`. It refuses any docker command that names the DRIT stack
  (`drit-postgres-1`, `drit-api-1`, ...), and never connects to the DRIT database.
- Cleanup runs at start (leftovers of an interrupted run) and at the end, also after errors. `results.json` lists what was
  left over after cleanup (`cleanup_leftovers`, expected empty).
- The images `drit-real-runner:latest`, `python:3.12-slim`, `docker:27-cli` and `postgres:16` stay on the machine.
  Remove them with `docker image rm drit-real-runner:latest` etc. if you want.
- The runner has access to the Docker socket, which is root-equivalent on the Docker host. Read `harness.py` before
  running it elsewhere.
