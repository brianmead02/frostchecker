# frostchecker

Scrapes the [National Weather Service](https://forecast.weather.gov/) forecast page and sends **email-to-SMS alerts** for frost and severe weather.

## Features

- **Frost alerts** when the current temperature is at or below a configurable threshold
- **Severe/hazardous weather alerts** — warnings, watches, advisories, statements, and emergencies
- **Multiple recipients** via carrier email-to-SMS gateways
- **Shortened forecast link** (TinyURL) included in each message
- **CSV history** logging every run for later review

## How it works

Each run fetches the NWS forecast page for a fixed location, parses the current temperature and any active alert panels, and sends messages over SMTP to your carrier's email-to-SMS gateway. There's no API key — it scrapes the public forecast page.

The location is hard-coded in `NWS_URL` near the top of [`frostchecker2.py`](frostchecker2.py#L31-L34):

```python
NWS_URL = (
    "https://forecast.weather.gov/MapClick.php"
    "?lat=41.4925964&lon=-87.0945374"
)
```

To change location, open your area's page on [forecast.weather.gov](https://forecast.weather.gov/) and copy the `lat` / `lon` values from the resulting URL into `NWS_URL`.

## Requirements

- **Python 3.9+** (the code uses `list[str]` type hints)
- Dependencies in [`requirements.txt`](requirements.txt): `requests`, `beautifulsoup4`, `python-dotenv`

## Quickstart

```bash
git clone https://github.com/brianmead02/frostchecker.git
cd frostchecker

python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate

pip install -r requirements.txt

cp .env.example .env            # then edit .env with your SMTP + recipient details
python frostchecker2.py
```

`.env` holds your credentials and is git-ignored — create it from [`.env.example`](.env.example) and never commit it.

## Configuration

All settings are read from `.env` (see [`.env.example`](.env.example)):

| Variable | Required | Default | Notes |
| --- | --- | --- | --- |
| `SMTP_HOST` | no | `smtp.gmail.com` | SMTP server |
| `SMTP_PORT` | no | `587` | SMTP port (STARTTLS) |
| `SMTP_USER` | **yes** | — | SMTP username / from-address |
| `SMTP_PASS` | **yes** | — | Gmail requires an **App Password**, not your account password |
| `RECIPIENT_SMS` | **yes** | — | Comma-separated carrier gateway addresses (multiple supported) |
| `FROST_THRESHOLD` | no | `32` | Alert fires when temp is **at or below** this °F |
| `HISTORY_FILE` | no | `frostchecker_history.csv` | CSV history path (`frostchecker2.py` only) |

### Gmail App Password

If you use Gmail for `SMTP_USER`, generate an App Password at
<https://myaccount.google.com/apppasswords> and use it for `SMTP_PASS`.

### Carrier email-to-SMS gateways

Set `RECIPIENT_SMS` to `<10-digit-number>@<gateway>`:

| Carrier | Gateway |
| --- | --- |
| T-Mobile | `number@tmomail.net` |
| AT&T | `number@txt.att.net` |
| Verizon | `number@vtext.com` |
| Sprint | `number@messaging.sprintpcs.com` |

For multiple recipients, comma-separate them:
`RECIPIENT_SMS=5551234567@tmomail.net,5559876543@vtext.com`

## The two scripts

| Script | Description |
| --- | --- |
| **`frostchecker2.py`** *(recommended)* | Frost **and** severe-weather alerts, multiple recipients, shortened links, and CSV history logging |
| `frostchecker.py` | Minimal frost-only alerter, single recipient — kept for reference |

## Deployment (Linux + cron)

Clone to a stable path and schedule with cron, using the venv's Python by **absolute path** (cron runs with a minimal environment):

```bash
crontab -e
```

Add a line — this example runs at 7:00 AM and 7:00 PM daily (matching the included [`crontab`](crontab)):

```
0 7,19 * * * /home/USER/frostchecker/venv/bin/python /home/USER/frostchecker/frostchecker2.py >> /home/USER/frostchecker/frostchecker2.log 2>&1
```

- Replace `USER` and the paths to match your install.
- Adjust the schedule fields (`minute hour day month weekday`) as needed.
- `stdout`/`stderr` append to `frostchecker2.log`, which is git-ignored.

## Output & logging

Each run prints its status to the console (current temp, whether alerts fired) and appends a row to the CSV history:

| Column | Example |
| --- | --- |
| `timestamp` | `2026-04-02 07:37:43` |
| `temperature_f` | `40` |
| `frost_alert` | `YES` / `NO` |
| `weather_alerts` | `Wind Advisory ...` or `None` |

Under cron, all console output is also captured in `frostchecker2.log`.

## Project layout

```
frostchecker/
├── frostchecker2.py   # recommended: frost + severe-weather alerts, CSV history
├── frostchecker.py    # minimal frost-only variant
├── requirements.txt   # Python dependencies
├── crontab            # example system crontab entry
├── .env.example       # template for your .env (copy and fill in)
└── README.md
```

Generated CSV history and `.log` files are created at runtime and are git-ignored.
