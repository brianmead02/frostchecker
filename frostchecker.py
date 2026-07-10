"""
frostchecker.py
Fetches the current temperature from the NWS forecast page and sends an
SMS alert (via email-to-SMS gateway) when the temperature is at or below
the configured frost threshold.

Usage:
    python frostchecker.py

Configuration:
    Copy .env.example to .env and fill in your values before running.
"""

import re
import smtplib
import sys
from email.mime.text import MIMEText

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

load_dotenv()

SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASS = os.getenv("SMTP_PASS", "")
RECIPIENT_SMS = os.getenv("RECIPIENT_SMS", "")
FROST_THRESHOLD = int(os.getenv("FROST_THRESHOLD", "32"))


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def fetch_temperature() -> int:
    """Scrape the current temperature (°F) from the NWS forecast page."""
    try:
        response = requests.get(NWS_URL, timeout=15)
        response.raise_for_status()
    except requests.RequestException as exc:
        print(f"ERROR: Could not reach NWS forecast page: {exc}")
        sys.exit(1)

    soup = BeautifulSoup(response.text, "html.parser")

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


def send_sms_alert(temp: int) -> None:
    """Send an SMS alert via email-to-SMS gateway."""
    if not SMTP_USER or not SMTP_PASS or not RECIPIENT_SMS:
        print(
            "ERROR: SMTP_USER, SMTP_PASS, and RECIPIENT_SMS must all be set in .env"
        )
        sys.exit(1)

    subject = "FROST ALERT"
    body = f"FROST ALERT: Current temp is {temp}°F — at or below frost threshold ({FROST_THRESHOLD}°F)."

    msg = MIMEText(body)
    msg["Subject"] = subject
    msg["From"] = SMTP_USER
    msg["To"] = RECIPIENT_SMS

    try:
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as server:
            server.ehlo()
            server.starttls()
            server.login(SMTP_USER, SMTP_PASS)
            server.sendmail(SMTP_USER, [RECIPIENT_SMS], msg.as_string())
        print(f"Alert sent to {RECIPIENT_SMS} — {temp}°F")
    except smtplib.SMTPException as exc:
        print(f"ERROR: Failed to send SMS alert: {exc}")
        sys.exit(1)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    temp = fetch_temperature()
    print(f"Current temperature: {temp}°F  (frost threshold: {FROST_THRESHOLD}°F)")

    if temp <= FROST_THRESHOLD:
        send_sms_alert(temp)
    else:
        print("No alert — temperature is above frost threshold.")


if __name__ == "__main__":
    main()
