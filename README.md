# Alcovia Agentic Tool

[![Tests](https://github.com/Saptami191/Alcovia-Agentic-Tool/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Saptami191/Alcovia-Agentic-Tool/actions/workflows/ci.yml)

Eight FastAPI tools let teens, parents and coaches read records, move sessions, request help and leave feedback. [Try the live Swagger UI](https://alcovia-agentic-tool.onrender.com/docs).

## Run locally

Use Python 3.14 in an activated virtual environment from the repository root.

```sh
python -m pip install --only-binary=:all: -r requirements-dev.txt
python -m uvicorn app.main:app
```

Try [Swagger UI](http://127.0.0.1:8000/docs) or inspect [GET /tools](http://127.0.0.1:8000/tools). Run `python -m pytest -q`. Locally, 97 tests passed with 100% application line and branch coverage.

## Decisions

- Shared models drive routes and schemas. Access requires self or reciprocal family or coach links. Projections omit contacts and private notes. FAQ search uses the newest public policy and clarifies ambiguity.
- The store uses `meta.json` time, deduplicates S057, parses day-first dates and verifies L010’s owner. L057 contradicts ST002’s roadmap snapshot. ST015 lacks a roadmap. S006 is past. Only unfiltered history includes cancellations.
- F017 requires 12 hours’ notice on the original booking. Active students get three moves per IST action month across callers. Future slots must avoid student and mentor overlaps and the 30 Dec 2026–3 Jan 2027 break. S068 stays visible.

## CI/CD

Pushes and PRs run these checks, including contract tests, branch reporting and a 95% line gate. Render is configured to wait for checks on `main`.

```sh
python -m pip check
python scripts/check_repo.py
python -m ruff check app tests scripts
python -m bandit -r app
python -m coverage run --branch --source=app -m pytest -q
python scripts/check_coverage.py
python -m pip_audit --strict --local
```

## Shared synthetic demo

Render’s free tier sleeps when idle, so the first request may be slow. Run `python scripts/smoke.py https://alcovia-agentic-tool.onrender.com` for read-only checks.

Caller identity is trusted. Use fictional text only. Actions send nothing externally. Everyone shares bookings and actions. Retries can duplicate actions. `POST /reset` clears changes for everyone. One worker replays `actions_log.jsonl` when available, but Render’s ephemeral storage can lose changes on restart or redeploy.
