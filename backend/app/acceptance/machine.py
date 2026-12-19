"""The acceptance flow as a pure state machine.

"Pure" means this file never reads the clock, the database or the network.
Every method is told the current time (`now`, in seconds) and returns the
events that happened. Because of that:
  - unit tests can jump 90 seconds ahead instantly,
  - the evaluation script can run hundreds of cases on a virtual clock,
  - runner.py / service.py are the only places that deal with real time.

Rules (from the project brief):
  * Ask the top `fan_out` (3) hospitals at the same time.
  * If the best-ranked hospital still in play accepts, confirm it at once.
  * If a lower-ranked one accepts first, wait up to `late_accept_wait` (30 s)
    for a higher-ranked reply, then confirm the best acceptance.
  * If nobody accepts within `response_timeout` (90 s), mark the silent ones
    timed_out, alert the coordinator and ask the next 3.
    (If all 3 refuse before the timeout we move on immediately.)
  * If nobody is left, recommend the nearest ER for stabilisation.
  * Once confirmed, every other open request gets "stood_down".

Request states: pending, accepted, rejected, timed_out, stood_down.
"""
from dataclasses import dataclass, field

# Request states
PENDING = "pending"
ACCEPTED = "accepted"
REJECTED = "rejected"
TIMED_OUT = "timed_out"
STOOD_DOWN = "stood_down"

# Flow states
WAITING = "waiting"                     # requests out, no destination yet
AWAITING_CREW = "awaiting_crew_approval"  # reallocation: hospital accepted, crew must tap approve
CONFIRMED = "confirmed"
EXHAUSTED = "exhausted"                 # nobody accepted: go to nearest ER
RELEASED = "released"                   # confirmed hospital became full; a new flow takes over


@dataclass
class Timers:
    response_timeout: float = 90.0
    late_accept_wait: float = 30.0

    def scaled(self, demo_speed: float) -> "Timers":
        """DEMO_SPEED=10 turns 90 s into 9 s, so the demo video stays short."""
        return Timers(self.response_timeout / demo_speed, self.late_accept_wait / demo_speed)


@dataclass
class Request:
    hospital_id: int
    rank: int          # position in the ranking, 1 = best
    batch: int         # 1 for the first 3 asked, 2 for the next 3, ...
    sent_at: float
    state: str = PENDING
    responded_at: float | None = None
    reason: str | None = None


@dataclass
class Event:
    """One logged state change. The evaluation reads these."""
    at: float
    kind: str
    hospital_id: int | None = None
    detail: str = ""


@dataclass
class AcceptanceFlow:
    ranked_ids: list[int]                 # best first
    timers: Timers = field(default_factory=Timers)
    fan_out: int = 3
    fallback_hospital_id: int | None = None  # nearest ER, used if nobody accepts
    needs_crew_approval: bool = False      # True for reallocations

    status: str = WAITING
    requests: list[Request] = field(default_factory=list)
    confirmed_id: int | None = None
    recommended_id: int | None = None      # set when EXHAUSTED
    batch: int = 0
    next_index: int = 0                    # next position in ranked_ids to ask
    wait_deadline: float | None = None     # end of the late-accept wait
    history: list[Event] = field(default_factory=list)

    # ------------------------------------------------------------ public API
    def start(self, now: float) -> list[Event]:
        out: list[Event] = []
        self._send_next_batch(now, out)
        return out

    def respond(self, hospital_id: int, accept: bool, now: float, reason: str | None = None) -> list[Event]:
        """A hospital pressed Accept or Reject."""
        out: list[Event] = []
        req = self._open_request(hospital_id)
        if req is None or self.status != WAITING:
            # Too late (timed out / stood down / already decided): ignore it, but log it.
            self._emit(out, now, "late_response_ignored", hospital_id,
                       "accept" if accept else f"reject: {reason or ''}")
            return out

        req.responded_at, req.reason = now, reason
        if accept:
            req.state = ACCEPTED
            self._emit(out, now, "accepted", hospital_id, f"rank {req.rank}")
        else:
            req.state = REJECTED
            self._emit(out, now, "rejected", hospital_id, reason or "no reason given")
        self._settle(now, out)
        return out

    def tick(self, now: float) -> list[Event]:
        """Called regularly (every 0.5 s by the runner). Fires timers."""
        out: list[Event] = []
        if self.status != WAITING:
            return out

        timed_out = [r for r in self.requests
                     if r.state == PENDING and now - r.sent_at >= self.timers.response_timeout]
        for r in timed_out:
            r.state, r.responded_at = TIMED_OUT, now
            self._emit(out, now, "timed_out", r.hospital_id, f"no reply in {self.timers.response_timeout:.0f} s")

        self._settle(now, out)
        return out

    def crew_approve(self, now: float) -> list[Event]:
        """Reallocation: the crew taps 'Approve' on the proposed new destination."""
        out: list[Event] = []
        if self.status == AWAITING_CREW:
            self.status = CONFIRMED
            self._emit(out, now, "crew_approved", self.confirmed_id)
        return out

    def release(self, now: float, reason: str) -> list[Event]:
        """The confirmed hospital can no longer take the patient (e.g. it is full)."""
        out: list[Event] = []
        if self.status in (CONFIRMED, AWAITING_CREW):
            self._emit(out, now, "released", self.confirmed_id, reason)
            self.status = RELEASED
        return out

    # ------------------------------------------------------------ internals
    def _emit(self, out: list[Event], now: float, kind: str, hospital_id=None, detail="") -> None:
        event = Event(now, kind, hospital_id, detail)
        out.append(event)
        self.history.append(event)

    def _open_request(self, hospital_id: int) -> Request | None:
        return next((r for r in self.requests if r.hospital_id == hospital_id and r.state == PENDING), None)

    def _send_next_batch(self, now: float, out: list[Event]) -> None:
        batch_ids = self.ranked_ids[self.next_index:self.next_index + self.fan_out]
        if not batch_ids:
            self.status = EXHAUSTED
            self.recommended_id = self.fallback_hospital_id
            self._emit(out, now, "exhausted", self.fallback_hospital_id,
                       "nobody accepted - recommend nearest ER for stabilisation")
            self._emit(out, now, "coordinator_alert", None, "no hospital accepted the patient")
            return
        self.batch += 1
        for offset, hid in enumerate(batch_ids):
            rank = self.next_index + offset + 1
            self.requests.append(Request(hid, rank, self.batch, now))
            self._emit(out, now, "request_sent", hid, f"rank {rank}, batch {self.batch}")
        self.next_index += len(batch_ids)
        self.wait_deadline = None

    def _settle(self, now: float, out: list[Event]) -> None:
        """After any change: confirm if we can, or move on to the next batch."""
        if self.status != WAITING:
            return
        accepted = [r for r in self.requests if r.state == ACCEPTED]
        if accepted:
            best = min(accepted, key=lambda r: r.rank)
            higher_pending = [r for r in self.requests if r.state == PENDING and r.rank < best.rank]
            if higher_pending:
                if self.wait_deadline is None:
                    self.wait_deadline = now + self.timers.late_accept_wait
                    self._emit(out, now, "waiting_for_higher_ranked", best.hospital_id,
                               f"waiting up to {self.timers.late_accept_wait:.0f} s")
                if now < self.wait_deadline:
                    return
            self._confirm(best, now, out)
            return
        # Nobody accepted. If nobody is still thinking either, ask the next batch.
        if not any(r.state == PENDING for r in self.requests):
            # (When nobody is left, _send_next_batch raises its own alert.)
            if self.batch and self.next_index < len(self.ranked_ids):
                self._emit(out, now, "coordinator_alert", None,
                           f"batch {self.batch} refused or timed out - asking the next hospitals")
            self._send_next_batch(now, out)

    def _confirm(self, best: Request, now: float, out: list[Event]) -> None:
        self.confirmed_id = best.hospital_id
        self.status = AWAITING_CREW if self.needs_crew_approval else CONFIRMED
        self._emit(out, now, "confirmed" if self.status == CONFIRMED else "proposed_to_crew",
                   best.hospital_id, f"rank {best.rank}")
        for r in self.requests:
            if r is not best and r.state in (PENDING, ACCEPTED):
                r.state = STOOD_DOWN
                self._emit(out, now, "stood_down", r.hospital_id)
