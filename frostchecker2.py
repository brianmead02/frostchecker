"""
frostchecker.py
Fetches the current conditions from the NWS forecast page and:
  1. Sends an SMS alert when the temperature is at or below the frost threshold.
  2. Sends an SMS alert when any severe or hazardous weather alerts are active.

Usage:
    python frostchecker.py

Configuration:
    Copy .env.example to .env and fill in your values before running.
"""

import csv
import re
import smtplib
import sys
from datetime import datetime
from email.mime.text import MIMEText
from pathlib import Path

import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv
import os

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

NWS_URL = (
    "https://forecast.weather.gov/MapClick.php"
    "?lat=41.4925964&lon=-87.0945374"
)

# Alert types that qualify as severe or hazardous
SEVERE_KEYWORDS = (
    "WARNING",
    "WATCH",
    "ADVISORY",
    "EMERGENCY",
    "HAZARD",
    "STATEMENT",
)

load_dotenv()

SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASS = os.getenv("SMTP_PASS", "")
RECIPIENT_SMS = [r.strip() for r in os.getenv("RECIPIENT_SMS", "").split(",") if r.strip()]
FROST_THRESHOLD = int(os.getenv("FROST_THRESHOLD", "32"))
HISTORY_FILE = Path(os.getenv("HISTORY_FILE", "frostchecker_history.csv"))


# ---------------------------------------------------------------------------
# URL Shortener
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

def fetch_page() -> BeautifulSoup:
    """Fetch the NWS forecast page and return a BeautifulSoup object."""
    try:
        response = requests.get(NWS_URL, timeout=15)
        response.raise_for_status()
    except requests.RequestException as exc:
        print(f"ERROR: Could not reach NWS forecast page: {exc}")
        sys.exit(1)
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

    print("ERROR: Could not parse temperature from NWS page.")
    sys.exit(1)


def parse_weather_alerts(soup: BeautifulSoup) -> list[str]:
    """
    Return a list of active severe/hazardous weather alert strings.
    Returns an empty list when conditions are normal.
    """
    alerts = []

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
# History
# ---------------------------------------------------------------------------

CSV_HEADERS = ["timestamp", "temperature_f", "frost_alert", "weather_alerts"]

def log_run(temp: int, frost_alert: bool, weather_alerts: list[str]) -> None:
    """Append a row to the CSV history file, creating it with headers if needed."""
    write_header = not HISTORY_FILE.exists() or HISTORY_FILE.stat().st_size == 0
    with HISTORY_FILE.open("a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if write_header:
            writer.writerow(CSV_HEADERS)
        writer.writerow([
            datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            temp,
            "YES" if frost_alert else "NO",
            " | ".join(weather_alerts) if weather_alerts else "None",
        ])
    print(f"  Run logged to {HISTORY_FILE}")


# ---------------------------------------------------------------------------
# SMS
# ---------------------------------------------------------------------------

def send_sms(subject: str, body: str) -> None:
    """Send a message to all recipients via email-to-SMS gateway."""
    if not SMTP_USER or not SMTP_PASS or not RECIPIENT_SMS:
        print(
            "ERROR: SMTP_USER, SMTP_PASS, and RECIPIENT_SMS must all be set in .env"
        )
        sys.exit(1)

    try:
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as server:
            server.ehlo()
            server.starttls()
            server.login(SMTP_USER, SMTP_PASS)
            for recipient in RECIPIENT_SMS:
                msg = MIMEText(body)
                msg["Subject"] = subject
                msg["From"] = SMTP_USER
                msg["To"] = recipient
                server.sendmail(SMTP_USER, [recipient], msg.as_string())
                print(f"  SMS sent to {recipient}: {subject}")
    except smtplib.SMTPException as exc:
        print(f"ERROR: Failed to send SMS: {exc}")
        sys.exit(1)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    soup = fetch_page()
    short_url = shorten_url(NWS_URL)

    # --- Frost check ---
    temp = parse_temperature(soup)
    print(f"Current temperature: {temp}°F  (frost threshold: {FROST_THRESHOLD}°F)")

    if temp <= FROST_THRESHOLD:
        send_sms(
            subject="FROST",
            body=f"FROST: {temp}°F at or below threshold ({FROST_THRESHOLD}°F). {short_url}",
        )
    else:
        print("  No frost alert — temperature is above threshold.")

    # --- Severe/hazardous weather check ---
    alerts = parse_weather_alerts(soup)

    if alerts:
        print(f"Active weather alerts found: {len(alerts)}")
        for alert_text in alerts:
            # Reserve space for the URL (23 chars) and a space
            body = f"{alert_text[:135]} {short_url}"
            send_sms(subject="WEATHER", body=body)
    else:
        print("  No active severe or hazardous weather alerts.")

    # --- Log run to CSV ---
    log_run(temp, frost_alert=temp <= FROST_THRESHOLD, weather_alerts=alerts)


if __name__ == "__main__":
    main()

