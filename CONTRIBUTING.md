# Contributing to DR-Intelligence

Thank you for your interest. Bug reports, fixes, new failure scenarios, new checks and research improvements are all welcome.

## Before you start

- Open an issue describing the problem or the idea, so the approach can be agreed first.
- Keep the project free of paid APIs and services.
- Label results honestly: say whether a number is **simulated** or **measured**.

## Set up

```powershell
git clone https://github.com/Shrutisadgir021/DRIT.git
cd DRIT
docker compose up -d --build
```

Or without Docker: see *Run locally without Docker* in the README.

## Make a change

1. Create a branch: `git checkout -b fix/short-description`.
2. Follow the existing code style. Decision logic goes in `backend/dri/engine/` (pure functions, no database access); API and persistence go in `backend/dri/`.
3. Add or update tests in `backend/tests/` for every behaviour you change.
4. Run the tests on SQLite and, if you touched restore or database code, on PostgreSQL:

   ```powershell
   cd backend
   python -m pytest -q
   ```

5. If you changed `frontend/src`, rebuild the dashboard (`cd frontend; npm install; npm run build`).
6. If you changed anything used by the experiments, run `python scripts/run_experiments.py --check` and confirm the reproducibility check passes.
7. Add an entry to `CHANGELOG.md`.

## Pull requests

- One topic per pull request.
- Describe what changed, why, and how you tested it (paste the test summary).
- Never commit secrets, `.env` files, database files or `node_modules`.

## Safety rules for database code

- Restore tests must only create and drop databases matching `dri_rt_<epoch>_<hex>`.
- Never modify or drop the main `dri` database in tests or tools.

## Licence

By contributing you agree that your contribution is licensed under the Apache License 2.0 (see `LICENSE`).
