"""Glue between the pure state machine and the rest of the app.

CaseService keeps one AcceptanceFlow per active case in memory, and after
every change it:
  1. writes the request states and new events to the database (event log),
  2. updates the case row (status, confirmed hospital, expected arrival),
  3. returns WebSocket messages for every screen to update live.

Every public method returns a list of messages; the caller broadcasts them.
All methods run on the server's single event loop, so they never race.

Known POC limit: flows live in memory, so a server restart closes open cases.
"""
import time
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import config_loader, settings
from ..db import SessionLocal
from ..engine.ranking import rank_hospitals
from ..models import AcceptanceRequest, Case, EventLog, Hospital
from ..routing.eta import fallback_etas
from ..routing.osrm import point_along
from .machine import (AWAITING_CREW, CONFIRMED, EXHAUSTED, RELEASED, WAITING,
                      AcceptanceFlow, Event, Timers)

ACTIVE_STATUSES = ("requesting", "reallocating", "awaiting_crew_approval", "confirmed", "exhausted")


def iso(ts: float | None) -> str | None:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat() if ts else None


class CaseService:
    def __init__(self, session_factory=SessionLocal, clock=time.time,
                 demo_speed: float = settings.DEMO_SPEED, eta_provider=fallback_etas,
                 route_provider=None):
        cfg = config_loader.scoring()["acceptance"]
        self.timers = Timers(cfg["response_timeout_s"], cfg["late_accept_wait_s"]).scaled(demo_speed)
        self.fan_out = cfg["fan_out"]
        self.demo_speed = demo_speed
        self.session_factory = session_factory
        self.clock = clock
        self.eta_provider = eta_provider      # OSRM table, or the fallback estimate
        self.route_provider = route_provider  # OSRM route geometry (optional)
        self.flows: dict[str, AcceptanceFlow] = {}

    # ================================================================ public
    def compute_etas(self, lat: float, lon: float) -> dict:
        """Travel times to every hospital. May call OSRM (slow), so the API
        runs this in a worker thread, before create_case()."""
        with self.session_factory() as s:
            return self.eta_provider(lat, lon, list(s.scalars(select(Hospital))))

    def create_case(self, lat: float, lon: float, assessment: dict,
                    etas: dict | None = None) -> tuple[dict, list[dict]]:
        """Rank hospitals, store the case and send the first requests."""
        now = self.clock()
        with self.session_factory() as s:
            hospitals = list(s.scalars(select(Hospital)))
            etas = etas or self.eta_provider(lat, lon, hospitals)
            result = rank_hospitals(assessment, hospitals, etas)
            case = Case(lat=lat, lon=lon, origin_lat=lat, origin_lon=lon, assessment=assessment,
                        severity=result.severity, mode=result.mode, ranking=result.as_dict(),
                        fallback_hospital_id=self._nearest_er(hospitals, etas), flags=[])
            s.add(case)
            s.flush()  # assigns case.id
            self._log(s, case, [Event(now, "case_created", None, f"{result.severity}, mode {result.mode}")])
            flow = self._new_flow(case, needs_crew_approval=False)
            self._apply(s, case, flow, flow.start(now), now)
            s.commit()
            snap = self.snapshot(s, case)
        return snap, [{"type": "case", "case": snap}]

    def respond(self, case_id: str, hospital_id: int, accept: bool, reason: str | None) -> list[dict]:
        now = self.clock()
        with self.session_factory() as s:
            case, flow = self._get(s, case_id)
            self._apply(s, case, flow, flow.respond(hospital_id, accept, now, reason), now)
            s.commit()
            return [{"type": "case", "case": self.snapshot(s, case)}]

    def tick(self) -> list[dict]:
        """Fire due timers for every active case, and mark arrivals."""
        now = self.clock()
        messages = []
        with self.session_factory() as s:
            for case_id, flow in list(self.flows.items()):
                case = s.get(Case, case_id)
                events = flow.tick(now)
                if case.status == "confirmed" and case.expected_arrival and now >= case.expected_arrival:
                    case.status = "arrived"
                    events.append(Event(now, "arrived", case.confirmed_hospital_id))
                    self.flows.pop(case_id)
                if events:
                    self._apply(s, case, flow, events, now)
                    messages.append({"type": "case", "case": self.snapshot(s, case)})
            s.commit()
        return messages

    def approve_reallocation(self, case_id: str) -> list[dict]:
        now = self.clock()
        with self.session_factory() as s:
            case, flow = self._get(s, case_id)
            self._apply(s, case, flow, flow.crew_approve(now), now)
            s.commit()
            return [{"type": "case", "case": self.snapshot(s, case)}]

    def update_hospital_status(self, hospital_id: int, changes: dict) -> list[dict]:
        """Status panel save. Going to zero free beds counts as 'full'."""
        now = self.clock()
        with self.session_factory() as s:
            h = s.get(Hospital, hospital_id)
            if h is None:
                raise KeyError(hospital_id)
            for key, value in changes.items():
                setattr(h, key, value)
            h.status_updated_at = datetime.now(timezone.utc)
            s.add(EventLog(case_id=None, at=now, kind="hospital_status_updated",
                           hospital_id=hospital_id, detail=str(changes)[:300]))
            messages = [{"type": "hospital", "hospital_id": hospital_id}]
            if h.er_beds_free == 0 and h.icu_beds_free == 0:
                messages += self._reallocate_away_from(s, hospital_id, now)
            s.commit()
        return messages

    def mark_full(self, hospital_id: int) -> list[dict]:
        return self.update_hospital_status(hospital_id, {"er_beds_free": 0, "icu_beds_free": 0})

    def active_cases(self) -> list[dict]:
        with self.session_factory() as s:
            cases = s.scalars(select(Case).where(Case.status.in_(ACTIVE_STATUSES + ("arrived",)))
                              .order_by(Case.created_at.desc()))
            return [self.snapshot(s, c) for c in cases]

    def case(self, case_id: str) -> dict | None:
        with self.session_factory() as s:
            case = s.get(Case, case_id)
            return self.snapshot(s, case) if case else None

    def close_stale_cases(self) -> None:
        """On startup: cases from a previous run have no flow in memory any more."""
        with self.session_factory() as s:
            for case in s.scalars(select(Case).where(Case.status.in_(ACTIVE_STATUSES))):
                case.status = "closed"
            s.commit()

    # ============================================================= internals
    def _get(self, s: Session, case_id: str) -> tuple[Case, AcceptanceFlow]:
        case = s.get(Case, case_id)
        flow = self.flows.get(case_id)
        if case is None or flow is None:
            raise KeyError(case_id)
        return case, flow

    def _new_flow(self, case: Case, needs_crew_approval: bool) -> AcceptanceFlow:
        flow = AcceptanceFlow(
            ranked_ids=[r["hospital_id"] for r in case.ranking["ranked"]],
            timers=self.timers, fan_out=self.fan_out,
            fallback_hospital_id=case.fallback_hospital_id,
            needs_crew_approval=needs_crew_approval,
        )
        self.flows[case.id] = flow
        return flow

    @staticmethod
    def _nearest_er(hospitals, etas) -> int | None:
        with_er = [h for h in hospitals if h.er_beds_free > 0]
        return min(with_er, key=lambda h: etas[h.id].minutes).id if with_er else None

    def _eta_minutes(self, case: Case, hospital_id: int) -> float | None:
        for r in case.ranking["ranked"]:
            if r["hospital_id"] == hospital_id:
                return r["eta_min"]
        return None

    def _apply(self, s: Session, case: Case, flow: AcceptanceFlow, events: list[Event], now: float) -> None:
        """Copy the flow's state into the database and log the new events."""
        self._log(s, case, events)
        self._sync_requests(s, case, flow)

        if flow.status == CONFIRMED and case.confirmed_hospital_id != flow.confirmed_id:
            case.confirmed_hospital_id = flow.confirmed_id
            case.proposed_hospital_id = None
            case.confirmed_at = now
            eta = self._eta_minutes(case, flow.confirmed_id) or 0
            # The arrival countdown runs on the demo clock, like the timers.
            case.expected_arrival = now + eta * 60 / self.demo_speed
        if flow.status == AWAITING_CREW:
            case.proposed_hospital_id = flow.confirmed_id
        if flow.status == EXHAUSTED:
            case.recommended_hospital_id = flow.recommended_id

        if case.status != "arrived":
            case.status = {
                WAITING: "reallocating" if case.flow_no > 1 else "requesting",
                AWAITING_CREW: "awaiting_crew_approval",
                CONFIRMED: "confirmed",
                EXHAUSTED: "exhausted",
                RELEASED: "reallocating",
            }[flow.status]

    def _sync_requests(self, s: Session, case: Case, flow: AcceptanceFlow) -> None:
        rows = {r.hospital_id: r for r in s.scalars(select(AcceptanceRequest).where(
            AcceptanceRequest.case_id == case.id, AcceptanceRequest.flow_no == case.flow_no))}
        for req in flow.requests:
            row = rows.get(req.hospital_id)
            if row is None:
                row = AcceptanceRequest(case_id=case.id, flow_no=case.flow_no, hospital_id=req.hospital_id)
                s.add(row)
            row.rank, row.batch, row.state = req.rank, req.batch, req.state
            row.sent_at, row.responded_at, row.reason = req.sent_at, req.responded_at, req.reason

    @staticmethod
    def _log(s: Session, case: Case, events: list[Event]) -> None:
        for e in events:
            s.add(EventLog(case_id=case.id, flow_no=case.flow_no, at=e.at, kind=e.kind,
                           hospital_id=e.hospital_id, detail=e.detail[:300]))

    def estimated_position(self, case: Case, now: float, hospital: Hospital | None) -> tuple[float, float]:
        """Where the ambulance probably is now.

        SIMULATED: we have no live GPS. We move the ambulance along its road
        route (or a straight line if there is no route) in proportion to the
        time elapsed on the demo clock, capped at 95% of the way.
        """
        if hospital is None or not (case.confirmed_at and case.expected_arrival):
            return case.origin_lat, case.origin_lon
        total = max(case.expected_arrival - case.confirmed_at, 1e-6)
        frac = min(max((now - case.confirmed_at) / total, 0), 0.95)
        line = [[case.origin_lat, case.origin_lon], [hospital.lat, hospital.lon]]
        if self.route_provider:
            line = self.route_provider(case.origin_lat, case.origin_lon, hospital.lat, hospital.lon)["coordinates"]
        return point_along(line, frac)

    def route_for(self, case_id: str) -> dict | None:
        """Road route from the ambulance's origin to its current target."""
        with self.session_factory() as s:
            case = s.get(Case, case_id)
            if case is None:
                return None
            target_id = case.confirmed_hospital_id or case.proposed_hospital_id or case.recommended_hospital_id
            h = s.get(Hospital, target_id) if target_id else None
            if h is None:
                return {"coordinates": [], "method": None, "hospital_id": None}
            provider = self.route_provider or (lambda a, b, c, d: {
                "coordinates": [[a, b], [c, d]], "duration_min": None, "distance_km": None, "method": "fallback"})
            return {**provider(case.origin_lat, case.origin_lon, h.lat, h.lon), "hospital_id": h.id}

    def _reallocate_away_from(self, s: Session, hospital_id: int, now: float) -> list[dict]:
        """The hospital is full: re-rank every patient still heading there."""
        messages = []
        cases = s.scalars(select(Case).where(Case.confirmed_hospital_id == hospital_id,
                                             Case.status == "confirmed"))
        for case in list(cases):
            old_flow = self.flows.get(case.id)
            if old_flow is None:
                continue
            self._log(s, case, old_flow.release(now, "hospital marked itself full"))

            lat, lon = self.estimated_position(case, now, s.get(Hospital, hospital_id))
            hospitals = list(s.scalars(select(Hospital)))
            etas = self.eta_provider(lat, lon, hospitals)
            result = rank_hospitals(case.assessment, hospitals, etas)

            case.flow_no += 1
            case.origin_lat, case.origin_lon = lat, lon
            case.ranking, case.mode = result.as_dict(), result.mode
            case.fallback_hospital_id = self._nearest_er(hospitals, etas)
            case.confirmed_hospital_id = case.confirmed_at = case.expected_arrival = None
            case.flags = list(case.flags or []) + [
                f"reallocated: hospital {hospital_id} became full before arrival"]
            self._log(s, case, [Event(now, "reallocation_started", hospital_id,
                                      f"re-ranked from {lat:.4f},{lon:.4f}")])

            flow = self._new_flow(case, needs_crew_approval=True)
            self._apply(s, case, flow, flow.start(now), now)
            s.flush()
            messages.append({"type": "case", "case": self.snapshot(s, case)})
        return messages

    # ============================================================== snapshot
    def snapshot(self, s: Session, case: Case) -> dict:
        """Everything a screen needs to draw one case. Times are Unix ms for JS."""
        hospitals = {h.id: h for h in s.scalars(select(Hospital))}
        ranked = {r["hospital_id"]: r for r in case.ranking["ranked"]}

        def hospital_info(hid):
            if hid is None or hid not in hospitals:
                return None
            h, r = hospitals[hid], ranked.get(hid, {})
            return {"id": h.id, "name": h.name, "lat": h.lat, "lon": h.lon,
                    "eta_min": r.get("eta_min"), "eta_method": r.get("eta_method")}

        reqs = s.scalars(select(AcceptanceRequest).where(
            AcceptanceRequest.case_id == case.id, AcceptanceRequest.flow_no == case.flow_no)
            .order_by(AcceptanceRequest.rank))
        events = s.scalars(select(EventLog).where(EventLog.case_id == case.id)
                           .order_by(EventLog.id.desc()).limit(20))
        ms = lambda t: int(t * 1000) if t else None  # noqa: E731

        confirmed = hospital_info(case.confirmed_hospital_id)
        if confirmed:
            confirmed["expected_arrival_ms"] = ms(case.expected_arrival)

        return {
            **case.ranking,  # severity, mode, ranked, excluded, matched_rules, flags, ...
            "case_id": case.id,
            "patient_ref": case.patient_ref,
            "status": case.status,
            "created_at": case.created_at.isoformat() if case.created_at else None,
            "assessment": case.assessment,
            "pickup": {"lat": case.lat, "lon": case.lon},
            "origin": {"lat": case.origin_lat, "lon": case.origin_lon},
            "flow_no": case.flow_no,
            "requests": [{
                "hospital_id": r.hospital_id,
                "name": hospitals[r.hospital_id].name if r.hospital_id in hospitals else "?",
                "rank": r.rank, "batch": r.batch, "state": r.state, "reason": r.reason,
                "eta_min": ranked.get(r.hospital_id, {}).get("eta_min"),
                "sent_at_ms": ms(r.sent_at),
                "deadline_ms": ms(r.sent_at + self.timers.response_timeout),
            } for r in reqs],
            "confirmed": confirmed,
            "proposed": hospital_info(case.proposed_hospital_id),
            "recommended_fallback": hospital_info(case.recommended_hospital_id),
            "flags": list(case.ranking.get("flags", [])) + list(case.flags or []),
            "events": [{"at": iso(e.at), "kind": e.kind, "hospital_id": e.hospital_id,
                        "detail": e.detail} for e in events],
            "demo_speed": self.demo_speed,
        }
