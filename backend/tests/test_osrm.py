"""OSRM client tests against a fake server (no network)."""
import httpx
import pytest

from app.routing.eta import fallback_minutes
from app.routing.osrm import OsrmClient, point_along
from helpers import make_hospital

ORIGIN = (30.3245, 78.0418)
HOSPITALS = [make_hospital(1), make_hospital(2)]
HOSPITALS[0].lat, HOSPITALS[0].lon = 30.3165, 78.0322
HOSPITALS[1].lat, HOSPITALS[1].lon = 30.0869, 78.2676


def fake_server(handler):
    """Returns (client, calls). handler(request) -> httpx.Response."""
    calls = []

    def wrapped(request):
        calls.append(str(request.url))
        return handler(request)

    clock = {"t": 0.0}
    client = OsrmClient(base_url="http://osrm.test", enabled=True, cooldown_s=60,
                        transport=httpx.MockTransport(wrapped), clock=lambda: clock["t"])
    return client, calls, clock


def table_ok(request):
    # origin->origin, then 300 s and 3000 s
    return httpx.Response(200, json={"code": "Ok", "durations": [[0, 300, 3000]]})


def test_table_gives_road_minutes_for_every_hospital_in_one_request():
    client, calls, _ = fake_server(table_ok)
    etas = client.etas(*ORIGIN, HOSPITALS)
    assert len(calls) == 1 and "/table/v1/driving/" in calls[0]
    assert (etas[1].minutes, etas[1].method) == (5.0, "osrm")
    assert (etas[2].minutes, etas[2].method) == (50.0, "osrm")


def test_results_are_cached():
    client, calls, _ = fake_server(table_ok)
    client.etas(*ORIGIN, HOSPITALS)
    client.etas(*ORIGIN, HOSPITALS)
    assert len(calls) == 1


@pytest.mark.parametrize("response", [
    httpx.Response(500),                                    # server error
    httpx.Response(429),                                    # rate-limited
    httpx.Response(200, json={"code": "TooBig"}),           # OSRM refuses
])
def test_osrm_failure_falls_back_to_straight_line_estimate(response):
    client, _, _ = fake_server(lambda r: response)
    etas = client.etas(*ORIGIN, HOSPITALS)
    expected = round(fallback_minutes(*ORIGIN, HOSPITALS[0].lat, HOSPITALS[0].lon), 1)
    assert etas[1].method == "fallback" and etas[1].minutes == expected
    assert etas[2].method == "fallback"


def test_timeout_falls_back():
    def boom(request):
        raise httpx.ConnectTimeout("too slow", request=request)
    client, _, _ = fake_server(boom)
    assert all(e.method == "fallback" for e in client.etas(*ORIGIN, HOSPITALS).values())


def test_unreachable_hospital_alone_uses_fallback():
    client, _, _ = fake_server(lambda r: httpx.Response(200, json={"code": "Ok", "durations": [[0, 300, None]]}))
    etas = client.etas(*ORIGIN, HOSPITALS)
    assert etas[1].method == "osrm" and etas[2].method == "fallback"


def test_after_failure_osrm_is_skipped_until_cooldown_ends():
    responses = iter([httpx.Response(503), httpx.Response(200, json={"code": "Ok", "durations": [[0, 60, 120]]})])
    client, calls, clock = fake_server(lambda r: next(responses))
    client.etas(*ORIGIN, HOSPITALS)            # fails -> cooldown starts
    client.etas(30.0, 78.0, HOSPITALS)         # inside cooldown: no request at all
    assert len(calls) == 1
    clock["t"] = 61
    etas = client.etas(30.0, 78.0, HOSPITALS)  # cooldown over: tries again, succeeds
    assert len(calls) == 2 and etas[1].method == "osrm"


def test_disabled_client_never_calls_the_server():
    client, calls, _ = fake_server(table_ok)
    client.enabled = False
    assert all(e.method == "fallback" for e in client.etas(*ORIGIN, HOSPITALS).values())
    assert calls == []


def test_route_converts_geojson_to_lat_lon():
    geo = {"code": "Ok", "routes": [{"duration": 600, "distance": 4200,
                                     "geometry": {"coordinates": [[78.04, 30.32], [78.03, 30.31]]}}]}
    client, _, _ = fake_server(lambda r: httpx.Response(200, json=geo))
    route = client.route(30.32, 78.04, 30.31, 78.03)
    assert route["method"] == "osrm"
    assert route["coordinates"] == [[30.32, 78.04], [30.31, 78.03]]
    assert route["duration_min"] == 10.0 and route["distance_km"] == 4.2


def test_route_fallback_is_a_labelled_straight_line():
    client, _, _ = fake_server(lambda r: httpx.Response(502))
    route = client.route(30.32, 78.04, 30.31, 78.03)
    assert route["method"] == "fallback"
    assert route["coordinates"] == [[30.32, 78.04], [30.31, 78.03]]


def test_point_along_polyline():
    line = [[0, 0], [0, 1], [0, 3]]   # total length 3
    assert point_along(line, 0) == (0, 0)
    assert point_along(line, 0.5) == pytest.approx((0, 1.5))
    assert point_along(line, 1) == (0, 3)
