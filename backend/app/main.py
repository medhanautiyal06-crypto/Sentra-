"""FastAPI entry point. Run with: uvicorn app.main:app --reload (from backend/)."""
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import settings
from .db import Base, SessionLocal, engine, get_session
from .engine.ranking import rank_hospitals
from .models import STALE_AFTER_HOURS, Case, Hospital
from .routing.eta import fallback_etas
from .schemas import CaseIn, HospitalOut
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


@app.post("/cases")
def create_case(body: CaseIn, session: Session = Depends(get_session)):
    """Rank hospitals for a new patient and store the case.

    Returns the full explanation: severity, matched rules, must-haves, the
    ranked list with score breakdowns and reasons, and the excluded hospitals.
    """
    hospitals = list(session.scalars(select(Hospital)))
    etas = fallback_etas(body.lat, body.lon, hospitals)  # OSRM is added in Phase 5
    assessment = body.assessment.model_dump()
    result = rank_hospitals(assessment, hospitals, etas)

    case = Case(lat=body.lat, lon=body.lon, assessment=assessment,
                severity=result.severity, mode=result.mode, ranking=result.as_dict())
    session.add(case)
    session.commit()
    return {"case_id": case.id, "patient_ref": case.patient_ref, **result.as_dict()}


@app.get("/cases/{case_id}")
def get_case(case_id: str, session: Session = Depends(get_session)):
    case = session.get(Case, case_id)
    if case is None:
        raise HTTPException(404, "case not found")
    return {"case_id": case.id, "patient_ref": case.patient_ref, "status": case.status,
            "lat": case.lat, "lon": case.lon, "assessment": case.assessment, **case.ranking}
