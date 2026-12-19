"""State machine tests. Time is just a number, so nothing here sleeps."""
from app.acceptance.machine import (ACCEPTED, AWAITING_CREW, CONFIRMED, EXHAUSTED, PENDING,
                                    REJECTED, RELEASED, STOOD_DOWN, TIMED_OUT,
                                    AcceptanceFlow, Timers)

RANKED = [11, 12, 13, 14, 15, 16]  # hospital IDs, best first


def new_flow(**kwargs):
    flow = AcceptanceFlow(ranked_ids=RANKED, timers=Timers(90, 30), fallback_hospital_id=99, **kwargs)
    flow.start(now=0)
    return flow


def states(flow):
    return {r.hospital_id: r.state for r in flow.requests}


def kinds(events):
    return [e.kind for e in events]


def test_start_asks_top_three_at_once():
    flow = new_flow()
    assert states(flow) == {11: PENDING, 12: PENDING, 13: PENDING}
    assert all(r.sent_at == 0 for r in flow.requests)


def test_top_ranked_accept_confirms_immediately_and_stands_down_others():
    flow = new_flow()
    events = flow.respond(11, accept=True, now=5)
    assert flow.status == CONFIRMED and flow.confirmed_id == 11
    assert states(flow) == {11: ACCEPTED, 12: STOOD_DOWN, 13: STOOD_DOWN}
    assert kinds(events) == ["accepted", "confirmed", "stood_down", "stood_down"]


def test_reject_is_recorded_with_reason():
    flow = new_flow()
    flow.respond(11, accept=False, now=3, reason="CT under maintenance")
    assert states(flow)[11] == REJECTED
    assert flow.requests[0].reason == "CT under maintenance"
    assert flow.status == "waiting"


def test_lower_ranked_accept_waits_for_higher_ranked_reply():
    flow = new_flow()
    events = flow.respond(13, accept=True, now=10)
    assert flow.status == "waiting"
    assert "waiting_for_higher_ranked" in kinds(events)
    assert flow.wait_deadline == 40  # 10 + 30 s


def test_late_higher_ranked_accept_within_wait_wins():
    flow = new_flow()
    flow.respond(13, accept=True, now=10)
    flow.respond(12, accept=True, now=25)       # rank 2 accepts, rank 1 still pending
    assert flow.status == "waiting"
    flow.respond(11, accept=True, now=30)       # rank 1 accepts inside the wait
    assert flow.confirmed_id == 11
    assert states(flow) == {11: ACCEPTED, 12: STOOD_DOWN, 13: STOOD_DOWN}


def test_wait_expiry_confirms_best_acceptance_so_far():
    flow = new_flow()
    flow.respond(13, accept=True, now=10)
    flow.respond(12, accept=True, now=20)
    flow.tick(now=39)
    assert flow.status == "waiting"
    flow.tick(now=40)                           # 30 s after the first acceptance
    assert flow.confirmed_id == 12              # best of those who accepted
    assert states(flow) == {11: STOOD_DOWN, 12: ACCEPTED, 13: STOOD_DOWN}


def test_higher_ranked_reject_confirms_lower_accept_without_waiting():
    flow = new_flow()
    flow.respond(12, accept=True, now=10)
    flow.respond(11, accept=False, now=12, reason="no ICU bed")
    assert flow.confirmed_id == 12


def test_timeout_asks_next_three_and_alerts_coordinator():
    flow = new_flow()
    flow.tick(now=89)
    assert states(flow) == {11: PENDING, 12: PENDING, 13: PENDING}
    events = flow.tick(now=90)
    assert [states(flow)[h] for h in (11, 12, 13)] == [TIMED_OUT] * 3
    assert [states(flow)[h] for h in (14, 15, 16)] == [PENDING] * 3
    assert "coordinator_alert" in kinds(events)


def test_all_three_reject_moves_on_without_waiting_for_timeout():
    flow = new_flow()
    for hid in (11, 12, 13):
        flow.respond(hid, accept=False, now=5, reason="full")
    assert states(flow)[14] == PENDING
    assert flow.requests[-1].sent_at == 5


def test_response_after_timeout_is_ignored():
    flow = new_flow()
    flow.tick(now=90)
    events = flow.respond(11, accept=True, now=95)
    assert kinds(events) == ["late_response_ignored"]
    assert flow.confirmed_id is None


def test_everyone_refuses_recommends_nearest_er():
    flow = new_flow()
    for hid in RANKED:
        flow.respond(hid, accept=False, now=1)
    assert flow.status == EXHAUSTED
    assert flow.recommended_id == 99
    assert kinds(flow.history)[-2:] == ["exhausted", "coordinator_alert"]


def test_ranking_shorter_than_fan_out():
    flow = AcceptanceFlow(ranked_ids=[11], timers=Timers(90, 30))
    flow.start(0)
    assert len(flow.requests) == 1
    flow.respond(11, accept=True, now=1)
    assert flow.status == CONFIRMED


def test_reallocation_release_then_crew_approves_new_destination():
    first = new_flow()
    first.respond(11, accept=True, now=5)
    first.release(now=100, reason="hospital marked itself full")
    assert first.status == RELEASED

    # Re-ranked from the ambulance's new position; the full hospital is gone.
    second = AcceptanceFlow(ranked_ids=[12, 14, 15], timers=Timers(90, 30), needs_crew_approval=True)
    second.start(now=100)
    second.respond(12, accept=True, now=104)
    assert second.status == AWAITING_CREW       # not final until the crew taps approve
    second.crew_approve(now=110)
    assert second.status == CONFIRMED and second.confirmed_id == 12


def test_demo_speed_shrinks_timers():
    t = Timers(90, 30).scaled(10)
    assert (t.response_timeout, t.late_accept_wait) == (9, 3)


def test_every_state_change_is_logged_with_a_time():
    flow = new_flow()
    flow.respond(11, accept=True, now=5)
    assert all(isinstance(e.at, (int, float)) for e in flow.history)
    assert kinds(flow.history)[:3] == ["request_sent"] * 3
