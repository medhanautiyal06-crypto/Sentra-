"""Road travel times from OSRM, with a fallback that always works.

* `etas()` makes ONE "table" request for the ambulance -> every hospital,
  instead of one request per hospital.
* `route()` gets the road geometry to draw on the map (chosen hospital only).
* Results are cached in memory, keyed by coordinates rounded to ~10 m.
* If OSRM fails (timeout, HTTP error, rate limit, "no route"), we use the
  fallback estimate from eta.py: straight line x 1.4 at 40 km/h. Every ETA
  says which method produced it, and the UI shows that.
* After a failure we skip OSRM for `cooldown_s` seconds (a simple "circuit
  breaker"), so a dead server does not add a 5 s wait to every new case.

The public demo server (router.project-osrm.org) has no live traffic, so
OSRM times are free-flow times.
"""
import logging
import time

import httpx

from .. import settings
from ..engine.ranking import Eta
from .eta import fallback_minutes

log = logging.getLogger(__name__)

MAX_TABLE_DESTINATIONS = 90   # the public server caps table size at 100 points


def _key(lat: float, lon: float) -> tuple[float, float]:
    return (round(lat, 4), round(lon, 4))  # 4 decimals ~ 11 m


class OsrmClient:
    def __init__(self, base_url: str = settings.OSRM_URL, enabled: bool = settings.OSRM_ENABLED,
                 timeout_s: float = 5.0, cooldown_s: float = 60.0,
                 transport: httpx.BaseTransport | None = None, clock=time.monotonic):
        self.base_url = base_url.rstrip("/")
        self.enabled = enabled
        self.cooldown_s = cooldown_s
        self.clock = clock
        # `transport` lets tests plug in a fake server (httpx.MockTransport).
        self.http = httpx.Client(timeout=timeout_s, transport=transport,
                                 headers={"User-Agent": "lifelink-student-poc/0.1"})
        self.duration_cache: dict[tuple, float] = {}  # (origin, dest) -> minutes
        self.route_cache: dict[tuple, dict] = {}
        self.down_until = 0.0
        self.requests_made = 0

    # ---------------------------------------------------------------- helpers
    def _available(self) -> bool:
        return self.enabled and self.clock() >= self.down_until

    def _get(self, path: str) -> dict:
        self.requests_made += 1
        resp = self.http.get(f"{self.base_url}{path}")
        resp.raise_for_status()
        data = resp.json()
        if data.get("code") != "Ok":
            raise ValueError(f"OSRM answered {data.get('code')}")
        return data

    def _mark_down(self, exc: Exception) -> None:
        log.warning("OSRM unavailable (%s); using fallback for %.0f s", exc, self.cooldown_s)
        self.down_until = self.clock() + self.cooldown_s

    # ------------------------------------------------------------ public API
    def etas(self, lat: float, lon: float, hospitals) -> dict[int, Eta]:
        """Minutes from (lat, lon) to every hospital, by road when possible."""
        origin = _key(lat, lon)
        result: dict[int, Eta] = {}
        todo = []
        for h in hospitals:
            cached = self.duration_cache.get((origin, _key(h.lat, h.lon)))
            if cached is not None:
                result[h.id] = Eta(cached, "osrm")
            else:
                todo.append(h)

        for start in range(0, len(todo), MAX_TABLE_DESTINATIONS):
            chunk = todo[start:start + MAX_TABLE_DESTINATIONS]
            if not self._available():
                break
            coords = ";".join(f"{lon},{lat}" for lat, lon in [(lat, lon)] + [(h.lat, h.lon) for h in chunk])
            try:
                data = self._get(f"/table/v1/driving/{coords}?sources=0&annotations=duration")
            except (httpx.HTTPError, ValueError) as exc:
                self._mark_down(exc)
                break
            durations = data["durations"][0][1:]  # first entry is origin -> origin
            for h, seconds in zip(chunk, durations):
                if seconds is None:  # OSRM found no road to this hospital
                    continue
                minutes = round(seconds / 60, 1)
                self.duration_cache[(origin, _key(h.lat, h.lon))] = minutes
                result[h.id] = Eta(minutes, "osrm")

        # Anything still missing gets the fallback estimate.
        for h in hospitals:
            if h.id not in result:
                result[h.id] = Eta(round(fallback_minutes(lat, lon, h.lat, h.lon), 1), "fallback")
        return result

    def route(self, from_lat: float, from_lon: float, to_lat: float, to_lon: float) -> dict:
        """Road geometry for the map: {"coordinates": [[lat, lon], ...], "duration_min", "method"}."""
        key = (_key(from_lat, from_lon), _key(to_lat, to_lon))
        if key in self.route_cache:
            return self.route_cache[key]
        if self._available():
            try:
                data = self._get(f"/route/v1/driving/{from_lon},{from_lat};{to_lon},{to_lat}"
                                 "?overview=full&geometries=geojson")
                r = data["routes"][0]
                route = {
                    # GeoJSON is [lon, lat]; Leaflet wants [lat, lon].
                    "coordinates": [[c[1], c[0]] for c in r["geometry"]["coordinates"]],
                    "duration_min": round(r["duration"] / 60, 1),
                    "distance_km": round(r["distance"] / 1000, 1),
                    "method": "osrm",
                }
                self.route_cache[key] = route
                return route
            except (httpx.HTTPError, ValueError, KeyError, IndexError) as exc:
                self._mark_down(exc)
        # Fallback: a straight line, clearly labelled. Not cached, so OSRM is
        # tried again once it is back.
        return {
            "coordinates": [[from_lat, from_lon], [to_lat, to_lon]],
            "duration_min": round(fallback_minutes(from_lat, from_lon, to_lat, to_lon), 1),
            "distance_km": None,
            "method": "fallback",
        }


def point_along(coordinates: list[list[float]], fraction: float) -> tuple[float, float]:
    """The point `fraction` (0..1) of the way along a polyline, by vertex distance.

    Used to estimate where the ambulance is on its route. Distances use plain
    lat/lon differences, which is accurate enough over a few kilometres.
    """
    if len(coordinates) == 1 or fraction <= 0:
        return tuple(coordinates[0])
    seg = [((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** 0.5 for a, b in zip(coordinates, coordinates[1:])]
    target = sum(seg) * min(fraction, 1.0)
    for (a, b), length in zip(zip(coordinates, coordinates[1:]), seg):
        if target <= length and length > 0:
            t = target / length
            return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
        target -= length
    return tuple(coordinates[-1])
