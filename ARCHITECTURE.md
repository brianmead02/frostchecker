# Architecture

frostchecker is a small, containerized app that scrapes the National Weather
Service forecast page, sends email-to-SMS alerts for frost and severe weather,
and lets you configure it and review history from a browser. This document
describes how the pieces fit together and why.

## Overview

```mermaid
flowchart LR
    user([User / Browser]) -->|HTTP :80| nginx["nginx (reverse proxy)"]
    nginx -->|:8000| web["web — FastAPI + Jinja2"]
    worker["worker — APScheduler"] -. scheduled .-> nws[(NWS forecast page)]
    web -->|Run now| nws
    web --> db[(PostgreSQL)]
    worker --> db
    web -->|SMTP| gw["Carrier SMS gateway"]
    worker -->|SMTP| gw
```

Four containers defined in [`docker-compose.yml`](docker-compose.yml):

| Service | Stack | Responsibility |
| --- | --- | --- |
| `nginx` | Nginx (alpine) | Public entrypoint on port 80; reverse-proxies to `web`. |
| `web` | FastAPI + Uvicorn | Serves the config editor and history dashboard; runs on-demand checks. |
| `worker` | APScheduler | Runs the check on a cron schedule (`CHECK_CRON`, UTC). |
| `db` | PostgreSQL 16 | Persists settings, recipients, and run history. |

`web` and `worker` are built from the **same image** ([`app/`](app/)); they differ only by entrypoint command (`uvicorn ...` vs `python worker.py`). This keeps a single dependency set and guarantees both run identical checking logic.

## Code layout

```
app/
├── worker.py                     # APScheduler entrypoint -> checker.run_check()
└── frostchecker/
    ├── config.py                 # env-based config (secrets, DB URL, schedule) + NWS URL builder
    ├── db.py                     # SQLAlchemy engine, SessionLocal, Base, session_scope()
    ├── models.py                 # ORM models (schema)
    ├── bootstrap.py              # create tables, seed settings, optional CSV import
    ├── checker.py                # scraping + parsing + SMS + run logging
    └── web/
        ├── main.py               # FastAPI routes
        └── templates/            # dashboard / settings / history (Jinja2)
```

The scraping and SMS core in [`checker.py`](app/frostchecker/checker.py) is a
direct refactor of the original standalone `frostchecker.py`
(`shorten_url`, `fetch_page`, `parse_temperature`, `parse_weather_alerts`,
`send_sms`). Only two things changed: configuration is read from the database
instead of environment variables, and each run is written to Postgres instead
of a CSV file.

## Data model

```mermaid
erDiagram
    settings {
        int id PK
        int frost_threshold
        float nws_lat
        float nws_lon
        timestamptz updated_at
    }
    recipients {
        int id PK
        string address
        bool active
    }
    run_history {
        int id PK
        timestamptz checked_at
        int temperature_f
        bool frost_alert
    }
    weather_alerts {
        int id PK
        int run_id FK
        string alert_text
    }
    run_history ||--o{ weather_alerts : "has"
```

- **`settings`** is a singleton row (seeded on first startup from `FROST_THRESHOLD` / `NWS_LAT` / `NWS_LON`), edited via the UI.
- **`recipients`** holds carrier email-to-SMS gateway addresses; only `active` ones are notified.
- **`run_history`** records one row per check; **`weather_alerts`** holds the zero-or-more severe alerts detected during that run (cascade-deleted with the run).

Tables are created and seeded at startup by
[`bootstrap.init_db()`](app/frostchecker/bootstrap.py), called from both the
web app's startup hook and the worker. There is no migration tool (Alembic) —
the schema is small and created idempotently with `create_all()`.

## Runtime flows

### Scheduled check (worker)

1. APScheduler fires on the `CHECK_CRON` schedule (evaluated in UTC).
2. `checker.run_check(session)` reads `settings` + active `recipients`, builds the NWS URL, and scrapes the current temperature and any active alerts.
3. If the temperature is at/below the threshold, a **FROST** SMS is sent; each severe alert sends a **WEATHER** SMS.
4. A `run_history` row (plus any `weather_alerts`) is written and committed.

### On-demand check (web)

`POST /run-now` calls the same `checker.run_check()` synchronously inside the
request, then redirects to the dashboard with a summary. This shares 100% of
the worker's logic — the only difference is what triggers it.

### Configuration (web)

`GET/POST /settings` and the `/recipients` routes read and mutate the
`settings` and `recipients` tables directly via SQLAlchemy. Changes take effect
on the **next** check (scheduled or manual); no restart is needed.

## Configuration split

| Concern | Where it lives | Why |
| --- | --- | --- |
| SMTP credentials | `.env` (environment) | Secrets — never stored in the DB or shown in the UI. |
| Database URL, cron schedule | `.env` | Infrastructure; set at deploy time. |
| Frost threshold, location, recipients | PostgreSQL (edited in UI) | User-tunable at runtime without redeploying. |
| Seed defaults (`FROST_THRESHOLD`, `NWS_LAT`, `NWS_LON`) | `.env` | Only used to populate the first `settings` row. |

## Design decisions & trade-offs

- **One image for `web` + `worker`.** Simpler builds and guaranteed-identical checking logic, at the cost of the web image carrying the scheduler dependency (negligible).
- **Settings in DB, secrets in env.** Lets the UI change behavior live while keeping credentials out of the database and browser. The trade-off is two config sources to understand (documented above).
- **APScheduler worker instead of host cron.** The schedule ships with the app and is portable across hosts; `CHECK_CRON` is configurable via `.env`. Schedules run in **UTC** for predictability.
- **No authentication.** Intended for a trusted/private network. The dashboard can change alert settings and view recipients, so exposing it publicly requires adding auth or network restrictions — see [DEPLOYMENT.md](DEPLOYMENT.md#production-hardening).
- **No Alembic.** The four-table schema is created idempotently; adding migrations later is straightforward if the schema grows.

## Extension points

- **Alert channels:** `checker.send_sms()` is the single send path; other transports (email, push, webhook) can be added alongside it.
- **Scheduling:** change cadence via `CHECK_CRON`; APScheduler supports more complex triggers if needed.
- **Auth:** add a FastAPI dependency/middleware in [`web/main.py`](app/frostchecker/web/main.py) to gate all routes.
- **Schema growth:** introduce Alembic when the model stabilizes and needs versioned migrations.
