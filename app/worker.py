"""
worker.py
Scheduled worker entrypoint. Runs the frost/weather check on the cron
schedule defined by CHECK_CRON (default 0 7,19 * * *), writing results to
PostgreSQL. Shares the same image/codebase as the web service.
"""

import logging
import signal

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

from frostchecker import checker
from frostchecker.bootstrap import init_db
from frostchecker.config import CHECK_CRON
from frostchecker.db import session_scope

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [worker] %(levelname)s %(message)s",
)
log = logging.getLogger("frostchecker.worker")


def run_scheduled_check() -> None:
    """Run one check inside a DB transaction and log the outcome."""
    try:
        with session_scope() as session:
            result = checker.run_check(session)
        log.info(
            "Check complete: %s°F, frost=%s, alerts=%d, sms_sent=%d %s",
            result.temperature_f,
            result.frost_alert,
            len(result.weather_alerts),
            result.messages_sent,
            "; ".join(result.notes),
        )
    except Exception:
        log.exception("Scheduled check failed")


def main() -> None:
    init_db()
    scheduler = BlockingScheduler(timezone="UTC")
    trigger = CronTrigger.from_crontab(CHECK_CRON, timezone="UTC")
    scheduler.add_job(run_scheduled_check, trigger, id="frost_check", max_instances=1)
    log.info("Worker started. Schedule (UTC): %s", CHECK_CRON)

    # Graceful shutdown on SIGTERM (docker stop)
    signal.signal(signal.SIGTERM, lambda *_: scheduler.shutdown(wait=False))
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        pass


if __name__ == "__main__":
    main()
