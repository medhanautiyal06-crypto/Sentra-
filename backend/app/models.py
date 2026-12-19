"""ORM models. Later phases add Case, AcceptanceRequest and EventLog here."""
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Float, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base

STALE_AFTER_HOURS = 6


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Hospital(Base):
    __tablename__ = "hospitals"

    # Real data (OpenStreetMap)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    osm_id: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    type: Mapped[str] = mapped_column(String(20))  # government / private / unknown
    tier: Mapped[str] = mapped_column(String(20))  # major / district / medium / small
    lat: Mapped[float] = mapped_column(Float)
    lon: Mapped[float] = mapped_column(Float)

    # SIMULATED capabilities (see scripts/seed_hospitals.py)
    has_ct: Mapped[bool] = mapped_column(Boolean, default=False)
    neurosurgeon_on_duty: Mapped[bool] = mapped_column(Boolean, default=False)
    emergency_surgery: Mapped[bool] = mapped_column(Boolean, default=False)
    blood_bank: Mapped[bool] = mapped_column(Boolean, default=False)
    orthopaedics: Mapped[bool] = mapped_column(Boolean, default=False)
    has_xray: Mapped[bool] = mapped_column(Boolean, default=False)
    operation_theatre: Mapped[bool] = mapped_column(Boolean, default=False)
    icu_beds_free: Mapped[int] = mapped_column(Integer, default=0)
    er_beds_free: Mapped[int] = mapped_column(Integer, default=0)
    empanelled: Mapped[bool] = mapped_column(Boolean, default=False)
    status_updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    simulated: Mapped[bool] = mapped_column(Boolean, default=True)

    def status_age_hours(self, now: datetime | None = None) -> float:
        now = now or utcnow()
        updated = self.status_updated_at
        if updated.tzinfo is None:  # SQLite drops the timezone; we always store UTC
            updated = updated.replace(tzinfo=timezone.utc)
        return (now - updated).total_seconds() / 3600

    def availability(self) -> str:
        """Colour bucket for the map: full / limited / available."""
        beds = self.icu_beds_free + self.er_beds_free
        if beds == 0:
            return "full"
        if beds <= 2:
            return "limited"
        return "available"
