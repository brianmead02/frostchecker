# Deployment

How to deploy, operate, and maintain frostchecker with Docker Compose. For how
the system is put together, see [ARCHITECTURE.md](ARCHITECTURE.md).

## Prerequisites

- Docker Engine 24+ and the Docker Compose plugin (`docker compose version`)
- Outbound network access to `forecast.weather.gov` (scraping) and your SMTP server (port 587)
- SMTP account for sending alerts — for Gmail, an [App Password](https://myaccount.google.com/apppasswords) (not your login password)

## 1. Configure environment

```bash
git clone https://github.com/brianmead02/frostchecker.git
cd frostchecker
cp .env.example .env
```

Edit `.env`:

| Variable | Required | Notes |
| --- | --- | --- |
| `POSTGRES_USER` | yes | Database user. |
| `POSTGRES_PASSWORD` | yes | **Change from the default.** |
| `POSTGRES_DB` | yes | Database name. |
| `DATABASE_URL` | yes | Must match the three vars above; host is `db`. Example: `postgresql+psycopg://frost:PASS@db:5432/frostchecker`. |
| `SMTP_HOST` / `SMTP_PORT` | yes | Defaults: `smtp.gmail.com` / `587`. |
| `SMTP_USER` / `SMTP_PASS` | yes | SMTP login; Gmail uses an App Password. |
| `CHECK_CRON` | yes | 5-field cron in **UTC**. Default `0 7,19 * * *` (07:00 & 19:00 UTC). |
| `FROST_THRESHOLD` / `NWS_LAT` / `NWS_LON` | yes | Seed the first settings row; change live values later in the UI. |

> **Keep `DATABASE_URL` in sync** with `POSTGRES_USER`/`PASSWORD`/`DB`. A mismatch is the most common cause of the app failing to connect.

`.env` is git-ignored and must never be committed.

## 2. Start the stack

```bash
docker compose up -d --build
docker compose ps          # wait until db is healthy and web/worker are up
```

`db` starts first; `web` and `worker` wait for its healthcheck before booting.
On first startup the app creates its tables and seeds the settings row
automatically.

## 3. First-run configuration

Open **http://localhost** and:

1. **Settings** → set the frost threshold and location (lat/lon from your area's URL on forecast.weather.gov).
2. Add one or more **SMS recipients** (`number@gateway`, e.g. `5551234567@tmomail.net`).
3. Click **Run check now** to confirm scraping + SMS work end-to-end.

## 4. Verify

```bash
docker compose logs -f worker      # scheduled runs and their results
docker compose logs -f web         # request log + "Application startup complete"
docker compose exec db psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "select * from run_history order by checked_at desc limit 5;"
```

To test the schedule quickly, temporarily set `CHECK_CRON` to the next minute
(e.g. `*/1 * * * *`), run `docker compose up -d`, watch the worker log, then
revert.

## Day-2 operations

```bash
docker compose up -d --build       # apply code/config changes (rebuild image)
docker compose restart web worker  # restart app services only
docker compose logs -f             # tail all services
docker compose down                # stop; database volume is preserved
docker compose pull && docker compose up -d   # pull newer base images
```

- **Change the schedule:** edit `CHECK_CRON` in `.env`, then `docker compose up -d` (recreates the worker).
- **Change threshold/location/recipients:** use the web UI — no restart needed; changes apply on the next check.

## Data persistence & backups

Database data lives in the named volume `pgdata` and survives `docker compose
down`. It is deleted only by `docker compose down -v`.

**Back up:**
```bash
docker compose exec db pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB" > backup.sql
```

**Restore:**
```bash
cat backup.sql | docker compose exec -T db psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"
```

## Importing legacy CSV history (optional)

If migrating from the standalone script and you have a
`frostchecker_history.csv`:

1. Place the file in the repo root.
2. In [`docker-compose.yml`](docker-compose.yml), uncomment the `volumes` block on the `web` service **before first startup**.
3. `docker compose up -d --build`.

The import runs once, only while `run_history` is empty. Leave the mount
commented out if the file does not exist — Docker would otherwise create a
directory in its place and break startup.

## Production hardening

The default setup has **no authentication** and serves plain HTTP. Before
running it anywhere untrusted:

- **Don't expose port 80 publicly.** Bind it to a private interface (e.g. `127.0.0.1:80:80` in the compose `ports`) or keep it behind a VPN/firewall.
- **Add TLS.** Terminate HTTPS at `nginx` (mount certs + a TLS `server` block) or front the stack with a reverse proxy such as Caddy/Traefik.
- **Add auth.** The UI can change alert settings; add a FastAPI auth dependency in [`app/frostchecker/web/main.py`](app/frostchecker/web/main.py) or enforce HTTP Basic auth at nginx.
- **Rotate secrets.** Use a strong `POSTGRES_PASSWORD` and a dedicated SMTP App Password; keep `.env` off version control (already git-ignored).
- **Set restart policies / resource limits** as needed; services already use `restart: unless-stopped`.

## Troubleshooting

| Symptom | Likely cause / fix |
| --- | --- |
| `web`/`worker` crash-loop on boot | `DATABASE_URL` doesn't match the Postgres creds, or `db` isn't healthy yet — check `docker compose logs db`. |
| UI loads but "Run now" fails with SMTP error | Bad `SMTP_USER`/`SMTP_PASS` (Gmail needs an App Password) or port 587 blocked. |
| "No active recipients" note on runs | Add a recipient under **Settings**. |
| Temperature parse error | NWS page markup changed or the lat/lon is invalid — verify the location in **Settings**. |
| Scheduled checks never run | `CHECK_CRON` is invalid or you expected local time — it is **UTC**. Check `docker compose logs worker`. |
| Data disappeared after restart | You ran `docker compose down -v`, which deletes the `pgdata` volume. |

## Uninstall

```bash
docker compose down            # stop, keep data
docker compose down -v         # stop and delete the database volume
```
