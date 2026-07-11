"""
checker.py
Core scraping + alerting logic, refactored from the original standalone
frostchecker.py to read configuration from PostgreSQL and log runs to the
database instead of a CSV file.

Public entry point: run_check(session) -> CheckResult
"""

import re
import smtplib
from dataclasses import dataclass, field
from email.mime.text import MIMEText

import requests
from bs4 import BeautifulSoup
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import config
from .models import Recipient, RunHistory, Settings, WeatherAlert

# Alert types that qualify as severe or hazardous
SEVERE_KEYWORDS = (
    "WARNING",
    "WATCH",
    "ADVISORY",
    "EMERGENCY",
    "HAZARD",
    "STATEMENT",
)


@dataclass
class CheckResult:
    """Summary of a single check run, returned to callers (UI / worker)."""

    temperature_f: int
    frost_alert: bool
    weather_alerts: list[str] = field(default_factory=list)
    messages_sent: int = 0
    notes: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Settings access
# ---------------------------------------------------------------------------

def get_settings(session: Session) -> Settings:
    """Return the singleton Settings row, creating it from defaults if absent."""
    settings = session.scalars(select(Settings).order_by(Settings.id)).first()
    if settings is None:
        settings = Settings(
            frost_threshold=config.DEFAULT_FROST_THRESHOLD,
            nws_lat=config.DEFAULT_NWS_LAT,
            nws_lon=config.DEFAULT_NWS_LON,
        )
        session.add(settings)
        session.flush()
    return settings


def get_active_recipients(session: Session) -> list[str]:
    """Return the list of active recipient gateway addresses."""
    return list(
        session.scalars(
            select(Recipient.address).where(Recipient.active.is_(True))
        )
    )


# ---------------------------------------------------------------------------
# URL shortener
# ---------------------------------------------------------------------------

def shorten_url(url: str) -> str:
    """Return a TinyURL-shortened version of the URL, or the original on failure."""
    try:
        response = requests.get(
            "https://tinyurl.com/api-create.php",
            params={"url": url},
            timeout=5,
        )
        if response.status_code == 200 and response.text.startswith("http"):
            return response.text.strip()
    except requests.RequestException:
        pass
    return url


# ---------------------------------------------------------------------------
# Fetch
# ---------------------------------------------------------------------------

def fetch_page(url: str) -> BeautifulSoup:
    """Fetch the NWS forecast page and return a BeautifulSoup object."""
    response = requests.get(url, timeout=15)
    response.raise_for_status()
    return BeautifulSoup(response.text, "html.parser")


# ---------------------------------------------------------------------------
# Parsers
# ---------------------------------------------------------------------------

def parse_temperature(soup: BeautifulSoup) -> int:
    """Scrape the current temperature (°F) from the parsed page."""
    # Primary selector: large current-conditions temperature
    temp_tag = soup.find("p", class_="myforecast-current-lrg")
    if temp_tag:
        match = re.search(r"(-?\d+)", temp_tag.get_text())
        if match:
            return int(match.group(1))

    # Fallback: search the whole current-conditions section for a °F value
    current_conditions = soup.find(id="current_conditions-summary")
    if current_conditions:
        text = current_conditions.get_text()
        match = re.search(r"(-?\d+)\s*°?F", text)
        if match:
            return int(match.group(1))

    # Last resort: scan full page for temperature pattern near °F
    full_text = soup.get_text()
    match = re.search(r"(-?\d+)\s*°F", full_text)
    if match:
        return int(match.group(1))

    raise ValueError("Could not parse temperature from NWS page.")


def parse_weather_alerts(soup: BeautifulSoup) -> list[str]:
    """
    Return a list of active severe/hazardous weather alert strings.
    Returns an empty list when conditions are normal.
    """
    alerts: list[str] = []

    # Primary: #headline div — shown when active alerts exist
    headline = soup.find(id="headline")
    if headline:
        text = headline.get_text(separator=" ", strip=True)
        if any(kw in text.upper() for kw in SEVERE_KEYWORDS):
            alerts.append(text)

    # Secondary: individual alert anchor tags inside the warnings section
    warnings_div = soup.find(id="warnings_data")
    if warnings_div:
        for link in warnings_div.find_all("a"):
            link_text = link.get_text(strip=True)
            if link_text and any(kw in link_text.upper() for kw in SEVERE_KEYWORDS):
                if link_text not in alerts:
                    alerts.append(link_text)

    # Tertiary: panel-danger / panel-warning Bootstrap panels (NWS uses these for alerts)
    for panel in soup.find_all("div", class_=re.compile(r"panel-(danger|warning)")):
        panel_text = panel.get_text(separator=" ", strip=True)
        if any(kw in panel_text.upper() for kw in SEVERE_KEYWORDS):
            # Truncate long panel text to keep SMS readable
            summary = panel_text[:160]
            if summary not in alerts:
                alerts.append(summary)

    return alerts


# ---------------------------------------------------------------------------
# SMS
# ---------------------------------------------------------------------------

def send_sms(recipients: list[str], subject: str, body: str) -> int:
    """
    Send a message to all recipients via email-to-SMS gateway.
    Returns the number of messages sent. Raises on SMTP/config errors.
    """
    if not config.SMTP_USER or not config.SMTP_PASS:
        raise RuntimeError("SMTP_USER and SMTP_PASS must be set in the environment.")
    if not recipients:
        raise RuntimeError("No active recipients configured.")

    sent = 0
    with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT) as server:
        server.ehlo()
        server.starttls()
        server.login(config.SMTP_USER, config.SMTP_PASS)
        for recipient in recipients:
            msg = MIMEText(body)
            msg["Subject"] = subject
            msg["From"] = config.SMTP_USER
            msg["To"] = recipient
            server.sendmail(config.SMTP_USER, [recipient], msg.as_string())
            sent += 1
    return sent


# ---------------------------------------------------------------------------
# Run
# ---------------------------------------------------------------------------

def run_check(session: Session) -> CheckResult:
    """
    Perform a full check: scrape conditions, send any alerts, and log the run.
    Reads configuration from and writes history to the given DB session.
    """
    settings = get_settings(session)
    recipients = get_active_recipients(session)

    nws_url = config.build_nws_url(settings.nws_lat, settings.nws_lon)
    soup = fetch_page(nws_url)
    short_url = shorten_url(nws_url)

    # --- Frost check ---
    temp = parse_temperature(soup)
    frost_alert = temp <= settings.frost_threshold

    # --- Severe/hazardous weather check ---
    weather_alerts = parse_weather_alerts(soup)

    result = CheckResult(
        temperature_f=temp,
        frost_alert=frost_alert,
        weather_alerts=weather_alerts,
    )

    # --- Send notifications ---
    if not recipients:
        result.notes.append("No active recipients — skipped sending notifications.")
    else:
        if frost_alert:
            result.messages_sent += send_sms(
                recipients,
                subject="FROST",
                body=f"FROST: {temp}°F at or below threshold "
                f"({settings.frost_threshold}°F). {short_url}",
            )
        for alert_text in weather_alerts:
            # Reserve space for the shortened URL and a space
            body = f"{alert_text[:135]} {short_url}"
            result.messages_sent += send_sms(recipients, subject="WEATHER", body=body)

    # --- Log run to the database ---
    run = RunHistory(temperature_f=temp, frost_alert=frost_alert)
    run.alerts = [WeatherAlert(alert_text=a) for a in weather_alerts]
    session.add(run)
    session.flush()

    return result
