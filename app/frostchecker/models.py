"""
models.py
Database schema for frostchecker.

  - Settings:      single-row app configuration (threshold + location)
  - Recipient:     SMS gateway addresses to notify
  - RunHistory:    one row per check run
  - WeatherAlert:  severe/hazardous alerts detected during a run (many per run)
"""

from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Settings(Base):
    __tablename__ = "settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    frost_threshold: Mapped[int] = mapped_column(Integer, nullable=False, default=32)
    nws_lat: Mapped[float] = mapped_column(Float, nullable=False)
    nws_lon: Mapped[float] = mapped_column(Float, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


class Recipient(Base):
    __tablename__ = "recipients"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    address: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class RunHistory(Base):
    __tablename__ = "run_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    checked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
    temperature_f: Mapped[int] = mapped_column(Integer, nullable=False)
    frost_alert: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    alerts: Mapped[list["WeatherAlert"]] = relationship(
        back_populates="run",
        cascade="all, delete-orphan",
        order_by="WeatherAlert.id",
    )


class WeatherAlert(Base):
    __tablename__ = "weather_alerts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[int] = mapped_column(
        ForeignKey("run_history.id", ondelete="CASCADE"), nullable=False
    )
    alert_text: Mapped[str] = mapped_column(String(500), nullable=False)

    run: Mapped["RunHistory"] = relationship(back_populates="alerts")
