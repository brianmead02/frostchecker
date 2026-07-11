# frostchecker

Scrapes the [National Weather Service](https://forecast.weather.gov/) forecast page and sends **email-to-SMS alerts** for frost and severe weather — with a web UI to configure it and review history, backed by PostgreSQL and deployed with Docker Compose.

## Features

- **Frost alerts** when the current temperature is at or below a configurable threshold
- **Severe/hazardous weather alerts** — warnings, watches, advisories, statements, and emergencies
- **Web UI** to set the threshold, location (lat/lon), and SMS recipients — no file editing
- **History dashboard** to review past runs and the alerts they fired
- **Scheduled worker** runs checks automatically on a cron schedule
- **PostgreSQL-backed** — settings and run history persist across restarts

## Architecture

Four containers, orchestrated by [`docker-compose.yml`](docker-compose.yml):

| Service | Stack | Role |
| --- | --- | --- |
| `nginx` | Nginx | reverse proxy, publishes port **80** |
| `web` | FastAPI + Uvicorn | config editor + history dashboard |
| `worker` | APScheduler | runs the check on the `CHECK_CRON` schedule |
| `db` | PostgreSQL 16 | stores settings, recipients, and run history |

`web` and `worker` share one image built from [`app/`](app/). Application settings (threshold, location, recipients) live in the database and are edited in the UI; **SMTP secrets stay in `.env`** and are never shown in the browser.

See **[ARCHITECTURE.md](ARCHITECTURE.md)** for component and data-model diagrams and the design rationale, and **[DEPLOYMENT.md](DEPLOYMENT.md)** for full deployment, operations, backup, and hardening guidance.

## Requirements

- Docker + Docker Compose

## Quickstart

```bash
git clone https://github.com/brianmead02/frostchecker.git
cd frostchecker

cp .env.example .env       # set POSTGRES_PASSWORD and your SMTP credentials
docker compose up -d --build
```

Then open **http://localhost** and:

1. Go to **Settings** → set the frost threshold and your location (lat/lon).
2. Add one or more **SMS recipients** (carrier email-to-SMS gateway addresses).
3. Click **Run check now** to test, or let the scheduled worker run it.

## Configuration

Infrastructure and secrets are set in `.env` (see [`.env.example`](.env.example)); everything else is managed in the web UI.

### Environment (`.env`)

| Variable | Purpose |
| --- | --- |
| `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_DB` | PostgreSQL credentials |
| `DATABASE_URL` | App connection string (must match the Postgres creds; host is `db`) |
| `SMTP_HOST` / `SMTP_PORT` | SMTP server (defaults: `smtp.gmail.com` / `587`) |
| `SMTP_USER` / `SMTP_PASS` | SMTP login — **Gmail requires an [App Password](https://myaccount.google.com/apppasswords)** |
| `CHECK_CRON` | Worker schedule, 5-field cron in **UTC** (default `0 7,19 * * *`) |
| `FROST_THRESHOLD` / `NWS_LAT` / `NWS_LON` | Seed values for the first run only; edit live values in the UI |

### Managed in the UI

- **Frost threshold** (°F) — alert fires at or below this value
- **Location** — latitude/longitude (copy them from your area's URL on forecast.weather.gov)
- **SMS recipients** — add/remove carrier gateway addresses

### Carrier email-to-SMS gateways

Recipients use the form `<10-digit-number>@<gateway>`:

| Carrier | Gateway |
| --- | --- |
| T-Mobile | `number@tmomail.net` |
| AT&T | `number@txt.att.net` |
| Verizon | `number@vtext.com` |
| Sprint | `number@messaging.sprintpcs.com` |

## Web UI

| Page | What it does |
| --- | --- |
| **Dashboard** (`/`) | Current settings, recent runs, and a **Run check now** button |
| **Settings** (`/settings`) | Edit threshold + location; add/remove SMS recipients |
| **History** (`/history`) | Paginated run history with the weather alerts each run detected |

> **No authentication.** The UI is intended for a trusted/private network. Do not expose port 80 to the public internet without adding your own auth or network restrictions.

## Operations

```bash
docker compose up -d --build     # start / rebuild
docker compose logs -f worker    # watch scheduled checks
docker compose logs -f web       # watch the web app
docker compose down              # stop (data persists in the pgdata volume)
docker compose down -v           # stop and DELETE the database volume
```

Change the schedule by editing `CHECK_CRON` in `.env` and running `docker compose up -d`.

For **backups, data persistence, production hardening (TLS/auth), troubleshooting, and legacy CSV import**, see **[DEPLOYMENT.md](DEPLOYMENT.md)**.

## Project layout

```
frostchecker/
├── docker-compose.yml       # 4-service stack (nginx, web, worker, db)
├── .env.example             # DB + SMTP + schedule config template
├── nginx/
│   └── default.conf         # reverse proxy → web:8000
├── app/                     # shared image for web + worker
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── worker.py            # APScheduler entrypoint
│   └── frostchecker/
│       ├── config.py        # env config + NWS URL builder
│       ├── db.py            # SQLAlchemy engine/session
│       ├── models.py        # Settings, Recipient, RunHistory, WeatherAlert
│       ├── bootstrap.py     # create tables, seed, optional CSV import
│       ├── checker.py       # scraping + SMS + run logging
│       └── web/             # FastAPI app + Jinja2 templates
├── frostchecker.py          # legacy standalone script (pre-Docker)
├── requirements.txt         # legacy deps for frostchecker.py
├── crontab                  # legacy host-cron example for the standalone script
├── ARCHITECTURE.md          # components, data model, design decisions
├── DEPLOYMENT.md            # deploy, operate, back up, harden
└── README.md
```

## Legacy standalone script

The original single-file version, [`frostchecker.py`](frostchecker.py), still works without Docker — configured entirely via `.env` (`FROST_THRESHOLD`, `RECIPIENT_SMS`) and scheduled with the host [`crontab`](crontab), logging to a local CSV. It's kept for reference; the Dockerized stack above is the recommended way to run frostchecker.
