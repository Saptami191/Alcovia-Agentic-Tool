# Alcovia Agentic Tool

[![Tests](https://github.com/Saptami191/Alcovia-Agentic-Tool/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Saptami191/Alcovia-Agentic-Tool/actions/workflows/ci.yml)

FastAPI exposes eight tools for teens, parents and coaches to read programme records, move sessions, request coach help and leave feedback.

**Hosted demo** — pending deployment.

## Run locally

Use Python 3.14 in an activated virtual environment from the repository root.

```sh
python -m pip install -r requirements-dev.txt
python -m uvicorn app.main:app
```

Open [Swagger UI](http://127.0.0.1:8000/docs) to try sample calls. [GET /tools](http://127.0.0.1:8000/tools) lists argument schemas. Send `caller_id`, `role` and `args` to `POST /tools/{tool_name}`.

**93 tests passed locally.** Run `python -m pytest -q` to repeat the suite.

## Decisions

- The registry generates routes and schemas from the same models. Access is limited to self or reciprocal family and coach links. Responses omit contacts and internal notes. Internal FAQs have no explicit caller entitlement, so all roles see only public entries.
- The store uses `meta.json` for time. It collapses identical S057 rows, parses day-first log dates and verifies L010’s student against its coach. Roadmaps are dated snapshots. L057 disputes ST002’s prototype completion. ST015 has no roadmap.
- Session lists compare instants. Past includes stale S006. Only unfiltered history includes cancellations. FAQ search favors the newest matching question and asks for clarification on ambiguity.
- F017’s 12-hour notice applies to the original booking. Active students get three successful moves per IST action month across callers. New slots must be future, avoid student and mentor overlaps and stay outside 30 Dec 2026 through 3 Jan 2027 IST. Existing S068 remains visible.

## Shared synthetic demo

Anyone can assert a demo identity. Use fictional text only. Actions send nothing externally. One worker on one instance serializes updates and replays `actions_log.jsonl` on restart. Retries can duplicate submissions. Ephemeral hosting may lose state. `POST /reset` restores bookings and clears everyone’s actions and quotas.
