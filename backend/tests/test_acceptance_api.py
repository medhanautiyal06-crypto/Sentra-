"""End-to-end acceptance flow through the API and the service."""
from fastapi.testclient import TestClient

from app.acceptance.service import CaseService
from app.main import app

# Clock Tower, Dehradun; bleeding is critical and needs surgery + blood bank.
BODY = {"lat": 30.3245, "lon": 78.0418, "assessment": {"conscious": True, "heavy_bleeding": True}}


def pending(case):
    return [r for r in case["requests"] if r["state"] == "pending"]


def test_new_case_asks_top_three():
    with TestClient(app) as client:
        case = client.post("/cases", json=BODY).json()
    assert case["status"] == "requesting"
    assert [r["rank"] for r in pending(case)] == [1, 2, 3]
    assert case["requests"][0]["hospital_id"] == case["ranked"][0]["hospital_id"]


def test_top_accept_confirms_and_logs_every_change():
    with TestClient(app) as client:
        case = client.post("/cases", json=BODY).json()
        top = case["requests"][0]["hospital_id"]
        after = client.post(f"/cases/{case['case_id']}/responses",
                            json={"hospital_id": top, "accept": True}).json()
        events = client.get(f"/cases/{case['case_id']}/events").json()
    assert after["status"] == "confirmed"
    assert after["confirmed"]["id"] == top
    assert after["confirmed"]["expected_arrival_ms"] > 0
    assert sorted(r["state"] for r in after["requests"]) == ["accepted", "stood_down", "stood_down"]
    kinds = [e["kind"] for e in events]
    assert kinds[:4] == ["case_created", "request_sent", "request_sent", "request_sent"]
    assert "confirmed" in kinds and all(e["at"] > 0 for e in events)


def test_reject_reason_is_stored():
    with TestClient(app) as client:
        case = client.post("/cases", json=BODY).json()
        hid = case["requests"][1]["hospital_id"]
        after = client.post(f"/cases/{case['case_id']}/responses",
                            json={"hospital_id": hid, "accept": False, "reason": "no surgeon"}).json()
    rejected = [r for r in after["requests"] if r["state"] == "rejected"]
    assert rejected[0]["reason"] == "no surgeon"


def test_reallocation_when_confirmed_hospital_becomes_full():
    with TestClient(app) as client:
        case = client.post("/cases", json=BODY).json()
        cid, first = case["case_id"], case["requests"][0]["hospital_id"]
        client.post(f"/cases/{cid}/responses", json={"hospital_id": first, "accept": True})

        result = client.post(f"/hospitals/{first}/full").json()
        assert result["cases_reallocated"] >= 1
        moved = client.get(f"/cases/{cid}").json()
        assert moved["status"] == "reallocating" and moved["flow_no"] == 2
        assert first not in [r["hospital_id"] for r in moved["requests"]]
        assert any("reallocated" in f for f in moved["flags"])

        new_top = moved["requests"][0]["hospital_id"]
        proposed = client.post(f"/cases/{cid}/responses",
                               json={"hospital_id": new_top, "accept": True}).json()
        assert proposed["status"] == "awaiting_crew_approval"
        assert proposed["proposed"]["id"] == new_top

        approved = client.post(f"/cases/{cid}/approve-reallocation").json()
        assert approved["status"] == "confirmed"
        assert approved["confirmed"]["id"] == new_top

        # Put the hospital back so other tests are unaffected.
        client.patch(f"/hospitals/{first}/status", json={"er_beds_free": 5, "icu_beds_free": 5})


def test_status_panel_update_refreshes_timestamp():
    with TestClient(app) as client:
        before = client.get("/hospitals/5").json()
        client.patch("/hospitals/5/status", json={"er_beds_free": 7, "neurosurgeon_on_duty": True})
        after = client.get("/hospitals/5").json()
    assert after["er_beds_free"] == 7 and after["neurosurgeon_on_duty"] is True
    assert after["status_updated_at"] >= before["status_updated_at"]
    assert after["stale"] is False


def test_unknown_case_returns_404():
    with TestClient(app) as client:
        res = client.post("/cases/C-NOPE/responses", json={"hospital_id": 1, "accept": True})
    assert res.status_code == 404


# ---- timers, with a fake clock (no sleeping) --------------------------------
def make_service(start=1_000_000.0, demo_speed=10):
    clock = {"now": start}
    svc = CaseService(clock=lambda: clock["now"], demo_speed=demo_speed)
    return svc, clock


def test_timeout_moves_to_next_batch_on_demo_clock():
    svc, clock = make_service(demo_speed=10)   # 90 s becomes 9 s
    case, _ = svc.create_case(BODY["lat"], BODY["lon"], BODY["assessment"])
    clock["now"] += 9
    svc.tick()
    after = svc.case(case["case_id"])
    states = [r["state"] for r in after["requests"]]
    assert len(case["ranked"]) > 3, "test location should have more than 3 capable hospitals"
    assert states[:3] == ["timed_out"] * 3
    assert states[3:] and all(s == "pending" for s in states[3:])
    assert any(e["kind"] == "timed_out" for e in after["events"])


def test_confirmed_case_is_marked_arrived_after_eta():
    svc, clock = make_service(demo_speed=10)
    case, _ = svc.create_case(BODY["lat"], BODY["lon"], BODY["assessment"])
    top = case["requests"][0]
    svc.respond(case["case_id"], top["hospital_id"], True, None)
    clock["now"] += top["eta_min"] * 60 / 10 + 1
    svc.tick()
    assert svc.case(case["case_id"])["status"] == "arrived"


def test_route_endpoint_reports_its_method():
    with TestClient(app) as client:
        case = client.post("/cases", json=BODY).json()
        top = case["requests"][0]["hospital_id"]
        client.post(f"/cases/{case['case_id']}/responses", json={"hospital_id": top, "accept": True})
        route = client.get(f"/cases/{case['case_id']}/route").json()
    assert route["hospital_id"] == top
    assert route["method"] == "fallback"  # OSRM is disabled in tests
    assert len(route["coordinates"]) >= 2
