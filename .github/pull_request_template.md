## What this changes

<!-- One or two sentences: the behaviour before, and after. Link the issue: Closes #123 -->

## How it was tested

<!-- Paste the test summary, e.g. "159 passed" on SQLite and with DRI_TEST_PG_ADMIN_URL set. -->

## Checklist

- [ ] `cd backend && python -m pytest -q` passes on SQLite
- [ ] the PostgreSQL tests pass (`DRI_TEST_PG_ADMIN_URL` set), or this change does not touch restore or database code
- [ ] restore tests leave **0** scratch databases and **0** scratch roles; the main `dri` database is untouched
- [ ] `python scripts/run_experiments.py --check` still reports identical results, or the change explains why they moved
- [ ] `python tools/make_figures.py --check` passes (run `python tools/make_figures.py` if figures changed)
- [ ] every new number is labelled **simulated** or **measured**
- [ ] no paid service and no API key is needed
- [ ] irreversible recovery steps are never reversed automatically, and two writers are never active at once
- [ ] `CHANGELOG.md` has an entry
