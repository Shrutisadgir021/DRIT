# Security policy

## Supported versions

| Version | Supported |
|---|---|
| 3.2.x | yes |
| < 3.2 | no |

## What this project is, and is not

DR-Intelligence is a **simulation-first research project**. AWS and Azure are simulated locally, and the Docker stack
publishes its ports on `127.0.0.1` only. It ships with **demo passwords** (`admin123`, `operator123`, `viewer123`,
`dri-local-only`, Grafana `admin`) that are documented in the README. Change them with a `.env` file before you run
the stack anywhere other than your own machine. Reports that only say "the demo password is weak" are expected
behaviour, not vulnerabilities.

## Reporting a vulnerability

Please **do not open a public issue** for a security problem.

1. Use GitHub's private reporting: **Security → Report a vulnerability** on
   [github.com/Shrutisadgir021/DRIT](https://github.com/Shrutisadgir021/DRIT/security).
2. Describe the affected component, the steps to reproduce, and the impact.
3. You will get an acknowledgement within 7 days and a plan or fix within 30 days for confirmed issues.

## Areas that are in scope

- Authentication, roles and token handling in `backend/dri/security.py` and the API.
- The restore-test scratch databases: name validation (`^dri_rt_[0-9]{10}_[0-9a-f]{16}$`), the least-privilege
  role, cleanup, and anything that could touch the main `dri` database.
- Fencing and the failover/failback safety gates in `backend/dri/orchestrator.py` and `backend/dri/ledger.py`.
- The evidence chain (`GET /api/evidence-chain/verify`). It is **tamper-evident, not tamper-proof**: someone with
  database access can rewrite the whole chain. Ways to make that detectable are welcome.
- Injection through API inputs, report generation or the dashboard.

## Out of scope

- Findings that need the default demo passwords on a deployment exposed beyond `127.0.0.1`.
- Real cloud credentials: the project never uses any.
