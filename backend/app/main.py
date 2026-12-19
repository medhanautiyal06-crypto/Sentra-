"""FastAPI entry point. Run with: uvicorn app.main:app --reload (from backend/)."""
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import settings
from .db import Base, SessionLocal, engine, get_session
from .models import STALE_AFTER_HOURS, Hospital
from .schemas import HospitalOut
from .seed_loader import load_hospitals


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Create tables and load the seed on first run, so `docker compose up`
    # or `python scripts/dev.py` works on a fresh clone with no extra step.
    Base.metadata.create_all(engine)
    with SessionLocal() as session:
        load_hospitals(session)
    yield


app = FastAPI(title="LifeLink API", version="0.2.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)


def hospital_out(h: Hospital) -> HospitalOut:
    age = h.status_age_hours()
    # Copy every DB column, then add the computed fields.
    columns = {c.name: getattr(h, c.name) for c in Hospital.__table__.columns}
    columns.pop("osm_id")
    columns["status_updated_at"] = h.status_updated_at.isoformat()
    return HospitalOut(
        **columns,
        status_age_hours=round(age, 2),
        stale=age > STALE_AFTER_HOURS,
        availability=h.availability(),
    )


@app.get("/health")
def health():
    """Simple liveness check used by the dev script, Docker and tests."""
    return {"status": "ok", "demo_speed": settings.DEMO_SPEED}


@app.get("/hospitals", response_model=list[HospitalOut])
def list_hospitals(session: Session = Depends(get_session)):
    return [hospital_out(h) for h in session.scalars(select(Hospital).order_by(Hospital.id))]


@app.get("/hospitals/{hospital_id}", response_model=HospitalOut)
def get_hospital(hospital_id: int, session: Session = Depends(get_session)):
    h = session.get(Hospital, hospital_id)
    if h is None:
        raise HTTPException(404, "hospital not found")
    return hospital_out(h)
