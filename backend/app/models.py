"""ORM models: Hospital, Case, AcceptanceRequest, EventLog."""
import secrets
from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String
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


def temp_id(prefix: str) -> str:
    """Short random ID like 'P-7F3A9C'. No real patient data is ever stored."""
    return f"{prefix}-{secrets.token_hex(3).upper()}"


class Case(Base):
    """One crash patient, identified only by a temporary ID."""
    __tablename__ = "cases"

    id: Mapped[str] = mapped_column(String(12), primary_key=True, default=lambda: temp_id("C"))
    patient_ref: Mapped[str] = mapped_column(String(12), default=lambda: temp_id("P"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    lat: Mapped[float] = mapped_column(Float)
    lon: Mapped[float] = mapped_column(Float)
    assessment: Mapped[dict] = mapped_column(JSON)
    severity: Mapped[str] = mapped_column(String(10))
    mode: Mapped[str] = mapped_column(String(30))
    ranking: Mapped[dict] = mapped_column(JSON)   # current RankingResult, for the explanation
    # requesting / confirmed / reallocating / awaiting_crew_approval /
    # exhausted / arrived / closed
    status: Mapped[str] = mapped_column(String(30), default="requesting")

    # Times below are Unix timestamps in seconds (same clock as the state machine).
    flow_no: Mapped[int] = mapped_column(Integer, default=1)  # 2+ after each reallocation
    fallback_hospital_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # nearest ER
    confirmed_hospital_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    proposed_hospital_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    recommended_hospital_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    confirmed_at: Mapped[float | None] = mapped_column(Float, nullable=True)
    expected_arrival: Mapped[float | None] = mapped_column(Float, nullable=True)
    # Where the ambulance was when the current ranking was made (pickup point,
    # or the estimated position at reallocation time).
    origin_lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    origin_lon: Mapped[float | None] = mapped_column(Float, nullable=True)
    flags: Mapped[list] = mapped_column(JSON, default=list)  # extra coordinator warnings


class AcceptanceRequest(Base):
    """One hospital asked to take one patient (one row per flow)."""
    __tablename__ = "acceptance_requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_id: Mapped[str] = mapped_column(ForeignKey("cases.id"), index=True)
    flow_no: Mapped[int] = mapped_column(Integer)
    hospital_id: Mapped[int] = mapped_column(Integer, index=True)
    rank: Mapped[int] = mapped_column(Integer)
    batch: Mapped[int] = mapped_column(Integer)
    state: Mapped[str] = mapped_column(String(20))
    sent_at: Mapped[float] = mapped_column(Float)
    responded_at: Mapped[float | None] = mapped_column(Float, nullable=True)
    reason: Mapped[str | None] = mapped_column(String(200), nullable=True)


class EventLog(Base):
    """Every state change, with a timestamp. Append-only."""
    __tablename__ = "event_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_id: Mapped[str | None] = mapped_column(String(12), index=True, nullable=True)
    flow_no: Mapped[int | None] = mapped_column(Integer, nullable=True)
    at: Mapped[float] = mapped_column(Float)          # Unix seconds
    kind: Mapped[str] = mapped_column(String(40))
    hospital_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    detail: Mapped[str] = mapped_column(String(300), default="")
