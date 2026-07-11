"""
config.py
Environment-based configuration.

Secrets and infrastructure settings live in the environment (loaded from
`.env` in development, injected by docker-compose in production):
  - SMTP credentials (never stored in the DB or shown in the UI)
  - DATABASE_URL
  - CHECK_CRON schedule for the worker

Application settings that the user edits in the web UI (frost threshold,
location, recipients) live in PostgreSQL — see `models.py` and
`get_settings()` / `get_active_recipients()` below.
"""

import os

from dotenv import load_dotenv

load_dotenv()

# --- Database ---
DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg://frost:changeme@db:5432/frostchecker",
)

# --- SMTP (secrets — env only) ---
SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASS = os.getenv("SMTP_PASS", "")

# --- Scheduler ---
CHECK_CRON = os.getenv("CHECK_CRON", "0 7,19 * * *")

# --- Defaults used to seed the settings row on first startup ---
DEFAULT_FROST_THRESHOLD = int(os.getenv("FROST_THRESHOLD", "32"))
DEFAULT_NWS_LAT = float(os.getenv("NWS_LAT", "41.4925964"))
DEFAULT_NWS_LON = float(os.getenv("NWS_LON", "-87.0945374"))


def build_nws_url(lat: float, lon: float) -> str:
    """Build the NWS forecast page URL for a given latitude/longitude."""
    return (
        "https://forecast.weather.gov/MapClick.php"
        f"?lat={lat}&lon={lon}"
    )
