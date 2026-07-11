"""
main.py
FastAPI application: settings editor, recipient management, run-history
review, and an on-demand "Run now" action. No authentication (intended
for a trusted/private network).
"""

from pathlib import Path

from fastapi import Depends, FastAPI, Form, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import checker
from ..bootstrap import init_db
from ..config import CHECK_CRON
from ..db import SessionLocal
from ..models import Recipient, RunHistory, Settings

BASE_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))

app = FastAPI(title="frostchecker")


@app.on_event("startup")
def _startup() -> None:
    init_db()


def get_db() -> Session:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _redirect(path: str, flash: str | None = None) -> RedirectResponse:
    url = f"{path}?flash={flash}" if flash else path
    return RedirectResponse(url=url, status_code=303)


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------

@app.get("/")
def dashboard(request: Request, flash: str | None = None, db: Session = Depends(get_db)):
    settings = checker.get_settings(db)
    db.commit()  # persist settings row if it was just seeded
    recipients = db.scalars(select(Recipient).order_by(Recipient.id)).all()
    recent = db.scalars(
        select(RunHistory).order_by(RunHistory.checked_at.desc()).limit(10)
    ).all()
    return templates.TemplateResponse(
        "dashboard.html",
        {
            "request": request,
            "settings": settings,
            "recipients": recipients,
            "recent": recent,
            "check_cron": CHECK_CRON,
            "flash": flash,
        },
    )


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------

@app.get("/settings")
def settings_form(request: Request, flash: str | None = None, db: Session = Depends(get_db)):
    settings = checker.get_settings(db)
    db.commit()
    recipients = db.scalars(select(Recipient).order_by(Recipient.id)).all()
    return templates.TemplateResponse(
        "settings.html",
        {
            "request": request,
            "settings": settings,
            "recipients": recipients,
            "flash": flash,
        },
    )


@app.post("/settings")
def update_settings(
    frost_threshold: int = Form(...),
    nws_lat: float = Form(...),
    nws_lon: float = Form(...),
    db: Session = Depends(get_db),
):
    settings = checker.get_settings(db)
    settings.frost_threshold = frost_threshold
    settings.nws_lat = nws_lat
    settings.nws_lon = nws_lon
    db.commit()
    return _redirect("/settings", "Settings saved.")


# ---------------------------------------------------------------------------
# Recipients
# ---------------------------------------------------------------------------

@app.post("/recipients")
def add_recipient(address: str = Form(...), db: Session = Depends(get_db)):
    address = address.strip()
    if not address:
        return _redirect("/settings", "Address cannot be empty.")
    exists = db.scalars(select(Recipient).where(Recipient.address == address)).first()
    if exists:
        return _redirect("/settings", "Recipient already exists.")
    db.add(Recipient(address=address, active=True))
    db.commit()
    return _redirect("/settings", "Recipient added.")


@app.post("/recipients/{recipient_id}/delete")
def delete_recipient(recipient_id: int, db: Session = Depends(get_db)):
    recipient = db.get(Recipient, recipient_id)
    if recipient:
        db.delete(recipient)
        db.commit()
    return _redirect("/settings", "Recipient removed.")


# ---------------------------------------------------------------------------
# History
# ---------------------------------------------------------------------------

@app.get("/history")
def history(request: Request, page: int = 1, db: Session = Depends(get_db)):
    page = max(page, 1)
    per_page = 25
    runs = db.scalars(
        select(RunHistory)
        .order_by(RunHistory.checked_at.desc())
        .offset((page - 1) * per_page)
        .limit(per_page)
    ).all()
    has_next = len(runs) == per_page
    return templates.TemplateResponse(
        "history.html",
        {
            "request": request,
            "runs": runs,
            "page": page,
            "has_next": has_next,
        },
    )


# ---------------------------------------------------------------------------
# Run now
# ---------------------------------------------------------------------------

@app.post("/run-now")
def run_now(db: Session = Depends(get_db)):
    try:
        result = checker.run_check(db)
        db.commit()
    except Exception as exc:  # surface any scrape/SMTP error to the UI
        db.rollback()
        return _redirect("/", f"Run failed: {exc}")

    summary = f"Checked: {result.temperature_f}°F"
    if result.frost_alert:
        summary += " — FROST"
    if result.weather_alerts:
        summary += f" — {len(result.weather_alerts)} weather alert(s)"
    summary += f" — {result.messages_sent} SMS sent"
    if result.notes:
        summary += f" ({'; '.join(result.notes)})"
    return _redirect("/", summary)
