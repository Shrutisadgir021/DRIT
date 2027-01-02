# Run guide

Step-by-step installation, first run and troubleshooting. For what the system does, see the [README](README.md).

## 1. Install Docker

| OS | Steps |
|---|---|
| Windows 10/11 | Install [Docker Desktop](https://www.docker.com/products/docker-desktop/). If it asks for WSL 2, open PowerShell **as administrator** and run `wsl --install --no-distribution`, then restart the PC. Start Docker Desktop and wait until it says the engine is running. |
| macOS | Install Docker Desktop and start it. |
| Linux | Install Docker Engine and the Compose plugin from your distribution or docs.docker.com. |

Check it works:

```powershell
docker version          # both Client and Server sections must appear
docker compose version
```

## 2. Get the code and start the stack

```powershell
git clone https://github.com/Shrutisadgir021/DRIT.git
cd DRIT
docker compose up -d --build     # first build takes a few minutes; later starts take about 30 s
docker compose ps                # wait until api and worker show "healthy"
```

The stack has 7 services: `postgres`, `redis`, `api`, `worker`, `beat`, `prometheus` and `grafana`.

## 3. Open it

| What | URL | Login |
|---|---|---|
| Dashboard | http://127.0.0.1:8000 | admin / admin123 |
| API docs | http://127.0.0.1:8000/docs | |
| Grafana | http://127.0.0.1:3000 | admin / admin |
| Prometheus | http://127.0.0.1:9090 | |

Other dashboard users: `operator` / `operator123` (validate, simulate, change) and `viewer` / `viewer123` (read only).

## 4. A first drill (about 5 minutes)

1. Open **Banking API** → **Run full validation**. Expect a readiness score in the high 90s and `RECOVERY_APPROVABLE`.
2. **Backups** → **Take backup now**, then **Restore test**: 500 rows restored into a PostgreSQL scratch database,
   5/5 test transactions.
3. **Failover / failback** → **Create ledger (10,000 transactions)**.
4. **Simulate AWS region outage** → **Fail over to azure/centralindia** (typed confirmation).
5. **Restore primary** → **Fail back**. Reconciliation decides whether failback is allowed.
6. **Evidence & reports** → **Verify chain integrity**.

## 5. Change the passwords

Create a `.env` file next to `docker-compose.yml` **before the first start** (users are created only once):

```
DRI_ADMIN_PASSWORD=...
DRI_OPERATOR_PASSWORD=...
DRI_VIEWER_PASSWORD=...
POSTGRES_PASSWORD=...
GRAFANA_ADMIN_PASSWORD=...
```

If you already started the stack, change passwords in the dashboard (**Users**, **My account**) or reset all data
with `docker compose down -v`.

## 6. Everyday commands

```powershell
docker compose stop                    # stop, keep data
docker compose up -d                   # start again
docker compose logs -f api worker beat # follow logs
docker compose up -d --build           # after changing code
docker compose down -v                 # remove containers AND all data
```

## 7. Run without Docker

Python 3.11+ is enough; Node.js 18+ is only needed to rebuild the dashboard (a built copy is in `frontend/dist`).

```powershell
cd DRIT\backend
python -m pip install -r requirements.txt
python -m dri            # http://127.0.0.1:8000, SQLite, in-process jobs
```

## 8. Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `docker: command not found` or `failed to connect to the docker API` | Docker Desktop is not running. Start it and wait for "engine running". After a PC restart it has to be started again. |
| `requires elevation` or WSL errors on Windows | Run the WSL install command in an administrator PowerShell and restart the PC. |
| Port 8000, 3000 or 9090 already in use | Stop the other program, or the local `python -m dri` run, or change the published port in `docker-compose.yml`. |
| `api` stays `starting` | `docker compose logs api` usually shows a database connection error; wait for `postgres` to be healthy and run `docker compose up -d` again. |
| Dashboard says "Cannot reach the DR-Intelligence server" | The `api` container is down or restarting; check `docker compose ps`. |
| Login fails with the documented password | A `.env` file set other passwords before the first start. Use those, or `docker compose down -v` to start over. |
| Restore test says it used SQLite | PostgreSQL was not reachable from the API; it fell back on purpose and labels the result. Check `postgres` health. |

Still stuck? Open a [bug report](https://github.com/Shrutisadgir021/DRIT/issues/new/choose).

## 9. Optional: HTTPS

`docker-compose.https.yml` adds a [Caddy](https://caddyserver.com/) reverse proxy (`caddy:2-alpine`) that serves the
dashboard and API on **https://localhost:8443** with a certificate from Caddy's own local authority (`tls internal`,
no internet or DNS needed). Plain http://127.0.0.1:8000 keeps working.

```powershell
docker compose -f docker-compose.yml -f docker-compose.https.yml up -d        # whole stack + HTTPS
docker compose -f docker-compose.yml -f docker-compose.https.yml up -d caddy  # add HTTPS to a running stack
curl.exe -k https://localhost:8443/api/health
docker compose -f docker-compose.yml -f docker-compose.https.yml rm -sf caddy # remove HTTPS again
```

Browsers warn until you trust Caddy's root certificate. To trust it on Windows, copy it out and import it as a
trusted root (current user):

```powershell
docker compose -f docker-compose.yml -f docker-compose.https.yml cp caddy:/data/caddy/pki/authorities/local/root.crt caddy-root.crt
Import-Certificate -FilePath caddy-root.crt -CertStoreLocation Cert:\CurrentUser\Root
```

The configuration is in `deploy/caddy/Caddyfile`. Behind the proxy, the login rate limit sees the proxy's address,
so failed logins are counted per user name across all clients.

## 10. Optional: alerts and login limits

Set these in the `.env` file next to `docker-compose.yml` (it passes them to `api` and `worker`), then apply them
with `docker compose up -d`:

| Variable | Default | Meaning |
|---|---|---|
| `DRI_ALERT_WEBHOOK_URL` | empty (off) | http(s) webhook that gets an alert when a validation makes an application worse: the decision drops (for example approvable to blocked), readiness falls by `DRI_ALERT_MIN_DROP` points or more, or a check that passed now fails. Keep it secret; the API never shows it. |
| `DRI_ALERT_FORMAT` | `generic` | `generic` (JSON with all fields), `slack` (`{"text": …}`) or `discord` (`{"content": …}`). |
| `DRI_ALERT_MIN_DROP` | `5` | Readiness drop in points that triggers an alert. |
| `DRI_LOGIN_MAX_FAILURES` | `5` | Failed logins per user name and client address before sign-in is refused with HTTP 429 (`0` turns it off). |
| `DRI_LOGIN_WINDOW_S` | `300` | Time window for those failures, in seconds. |

Alerts are sent with a 3 s timeout; a failed delivery never fails the validation and is recorded in the audit log
(`alert.send`). An admin can send a test message with `POST /api/alerts/test` (API docs). The login limit is kept in
memory per API process and resets when the API restarts.
