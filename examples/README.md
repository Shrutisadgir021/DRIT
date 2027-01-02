# API examples

Small scripts that call the DR-Intelligence REST API of a running stack (start it with `docker compose up -d --build`,
see [RUN_GUIDE.md](../RUN_GUIDE.md)). The full API reference is at http://127.0.0.1:8000/docs.

All of them read these environment variables:

| Variable | Default |
|---|---|
| `DRI_URL` | `http://127.0.0.1:8000` |
| `DRI_USER`, `DRI_PASSWORD` | `viewer` / `viewer123` (`operator` / `operator123` for `run_scenario.py`) |

Every request after login sends `Authorization: Bearer <token>`; each script logs out at the end to revoke its token.

## quickstart.py (read-only)

Python 3.9+ standard library only. Logs in, lists the applications (`GET /api/applications`) and, for each one,
prints the readiness score and decision of its latest validation run (`GET /api/applications/{id}/readiness`).

```powershell
python examples/quickstart.py      # or: make examples
```

## run_scenario.py (writes a simulation record)

Python 3.9+ standard library only. Runs one failure scenario (`POST /api/applications/{id}/simulations`) and prints
the decision, the readiness score and every check that did not pass. The scenario changes only an isolated copy of
the application state, but the run and its evidence record are stored, so this needs the `operator` or `admin`
role. All results are simulated predictions, not measured cloud recoveries.

```powershell
python examples/run_scenario.py --list                                   # GET /api/scenarios, read-only
python examples/run_scenario.py aws_region_outage                        # application 1
python examples/run_scenario.py replication_delay --app 1 --param lag_min=45
```

Replay a stored run with `POST /api/simulations/{id}/replay`; it reports whether the outcome hash matches.

## curl.sh (read-only)

The quickstart with `curl` and `jq`, commented step by step. Needs a POSIX shell (Linux, macOS, WSL or Git Bash).

```sh
sh examples/curl.sh
```
