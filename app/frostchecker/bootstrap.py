"""
bootstrap.py
One-time startup tasks shared by the web and worker services:
  - create tables
  - seed the singleton Settings row
  - optionally import a legacy frostchecker_history.csv into run_history
    (only when the history table is empty)
"""

import csv
import os
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import func, select

from . import config
from .db import Base, engine, session_scope
from .models import RunHistory, Settings, WeatherAlert

LEGACY_CSV = Path(os.getenv("LEGACY_HISTORY_CSV", "/legacy/frostchecker_history.csv"))


def init_db() -> None:
    """Create tables, seed defaults, and import legacy history if present."""
    Base.metadata.create_all(bind=engine)
    with session_scope() as session:
        _seed_settings(session)
        _import_legacy_csv(session)


def _seed_settings(session) -> None:
    existing = session.scalars(select(Settings).order_by(Settings.id)).first()
    if existing is None:
        session.add(
            Settings(
                frost_threshold=config.DEFAULT_FROST_THRESHOLD,
                nws_lat=config.DEFAULT_NWS_LAT,
                nws_lon=config.DEFAULT_NWS_LON,
            )
        )


def _import_legacy_csv(session) -> None:
    """Import the old CSV once, only if run_history is empty and the file exists."""
    if not LEGACY_CSV.exists():
        return
    count = session.scalar(select(func.count()).select_from(RunHistory))
    if count:
        return

    with LEGACY_CSV.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            try:
                checked_at = datetime.strptime(
                    row["timestamp"].strip(), "%Y-%m-%d %H:%M:%S"
                ).replace(tzinfo=timezone.utc)
                temp = int(row["temperature_f"])
            except (KeyError, ValueError):
                continue  # skip malformed rows (e.g. stray blank line)

            run = RunHistory(
                checked_at=checked_at,
                temperature_f=temp,
                frost_alert=row.get("frost_alert", "NO").strip().upper() == "YES",
            )
            alerts_field = (row.get("weather_alerts") or "").strip()
            if alerts_field and alerts_field.lower() != "none":
                run.alerts = [
                    WeatherAlert(alert_text=a.strip()[:500])
                    for a in alerts_field.split("|")
                    if a.strip()
                ]
            session.add(run)
