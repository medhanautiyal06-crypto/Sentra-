"""FastAPI entry point. Run with: uvicorn app.main:app --reload (from backend/)."""
import asyncio
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import settings
from .acceptance.runner import run_ticks
from .acceptance.service import CaseService
from .db import Base, SessionLocal, engine, get_session
from .models import STALE_AFTER_HOURS, EventLog, Hospital
from .routing.osrm import OsrmClient
from .schemas import CaseIn, HospitalOut, HospitalStatusIn, ResponseIn
from .seed_loader import load_hospitals
from .ws import ConnectionManager

osrm = OsrmClient()
service = CaseService(eta_provider=osrm.etas, route_provider=osrm.route)
manager = ConnectionManager()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Create tables and load the seed on first run, so `docker compose up`
    # or `python scripts/dev.py` works on a fresh clone with no extra step.
    Base.metadata.create_all(engine)
    with SessionLocal() as session:
        load_hospitals(session)
    service.close_stale_cases()
    ticker = asyncio.create_task(run_ticks(service, manager))
    yield
    ticker.cancel()


app = FastAPI(title="LifeLink API", version="0.5.0", lifespan=lifespan)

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


# --------------------------------------------------------------------- basics
@app.get("/health")
def health():
    """Simple liveness check used by the dev script, Docker and tests."""
    return {"status": "ok", "demo_speed": settings.DEMO_SPEED}


@app.websocket("/ws")
async def websocket(ws: WebSocket):
    await manager.connect(ws)
    try:
        while True:
            await ws.receive_text()  # we only push; incoming text is ignored
    except WebSocketDisconnect:
        manager.disconnect(ws)


# ------------------------------------------------------------------ hospitals
@app.get("/hospitals", response_model=list[HospitalOut])
def list_hospitals(session: Session = Depends(get_session)):
    return [hospital_out(h) for h in session.scalars(select(Hospital).order_by(Hospital.id))]


@app.get("/hospitals/{hospital_id}", response_model=HospitalOut)
def get_hospital(hospital_id: int, session: Session = Depends(get_session)):
    h = session.get(Hospital, hospital_id)
    if h is None:
        raise HTTPException(404, "hospital not found")
    return hospital_out(h)


@app.patch("/hospitals/{hospital_id}/status")
async def update_hospital_status(hospital_id: int, body: HospitalStatusIn):
    """Hospital status panel. Also refreshes status_updated_at."""
    try:
        messages = service.update_hospital_status(hospital_id, body.model_dump(exclude_none=True))
    except KeyError:
        raise HTTPException(404, "hospital not found")
    await manager.broadcast(messages)
    return {"ok": True, "cases_reallocated": sum(m["type"] == "case" for m in messages)}


@app.post("/hospitals/{hospital_id}/full")
async def mark_hospital_full(hospital_id: int):
    """Demo button: the hospital has no beds left. Triggers reallocation."""
    try:
        messages = service.mark_full(hospital_id)
    except KeyError:
        raise HTTPException(404, "hospital not found")
    await manager.broadcast(messages)
    return {"ok": True, "cases_reallocated": sum(m["type"] == "case" for m in messages)}


# ---------------------------------------------------------------------- cases
@app.post("/cases")
async def create_case(body: CaseIn):
    """Rank hospitals for a new patient, store the case, and ask the top 3.

    Returns the full explanation: severity, matched rules, must-haves, the
    ranked list with score breakdowns and reasons, the excluded hospitals,
    and the live request states.
    """
    # OSRM can take a second or more, so fetch travel times in a worker
    # thread; the timers and WebSockets keep running meanwhile.
    etas = await run_in_threadpool(service.compute_etas, body.lat, body.lon)
    snapshot, messages = service.create_case(body.lat, body.lon, body.assessment.model_dump(), etas)
    await manager.broadcast(messages)
    return snapshot


@app.get("/cases")
def list_cases():
    """Active and recently arrived cases, newest first (coordinator view)."""
    return service.active_cases()


@app.get("/cases/{case_id}")
def get_case(case_id: str):
    snapshot = service.case(case_id)
    if snapshot is None:
        raise HTTPException(404, "case not found")
    return snapshot


@app.get("/cases/{case_id}/route")
def case_route(case_id: str):
    """Road geometry from the ambulance to its destination, for the map.
    Says which method made it: "osrm" (road route) or "fallback" (straight line)."""
    route = service.route_for(case_id)
    if route is None:
        raise HTTPException(404, "case not found")
    return route


@app.get("/routing/status")
def routing_status():
    return {"osrm_enabled": osrm.enabled, "osrm_url": osrm.base_url,
            "in_cooldown": osrm.clock() < osrm.down_until, "requests_made": osrm.requests_made}


@app.post("/cases/{case_id}/responses")
async def respond(case_id: str, body: ResponseIn):
    """A hospital accepts or rejects (rejects carry a reason)."""
    try:
        messages = service.respond(case_id, body.hospital_id, body.accept, body.reason)
    except KeyError:
        raise HTTPException(404, "no active case with that id")
    await manager.broadcast(messages)
    return messages[0]["case"]


@app.post("/cases/{case_id}/approve-reallocation")
async def approve_reallocation(case_id: str):
    """One tap from the crew to accept the new destination."""
    try:
        messages = service.approve_reallocation(case_id)
    except KeyError:
        raise HTTPException(404, "no active case with that id")
    await manager.broadcast(messages)
    return messages[0]["case"]


@app.get("/cases/{case_id}/events")
def case_events(case_id: str, session: Session = Depends(get_session)):
    """The full timestamped event log of one case."""
    rows = session.scalars(select(EventLog).where(EventLog.case_id == case_id).order_by(EventLog.id))
    return [{"at": e.at, "kind": e.kind, "hospital_id": e.hospital_id, "flow_no": e.flow_no,
             "detail": e.detail} for e in rows]
