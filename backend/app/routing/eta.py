"""Travel-time estimates.

Phase 3 has only the fallback estimate. Phase 5 adds the OSRM client, which
uses this same fallback whenever OSRM is unreachable or rate-limited.
"""
import math

from .. import config_loader
from ..engine.ranking import Eta

EARTH_RADIUS_KM = 6371.0


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Straight-line ("as the crow flies") distance on the Earth's surface."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(a))


def fallback_minutes(lat1, lon1, lat2, lon2, config: dict | None = None) -> float:
    """Straight-line distance x 1.4 (roads wind) at 40 km/h."""
    cfg = (config or config_loader.scoring())["fallback_routing"]
    km = haversine_km(lat1, lon1, lat2, lon2) * cfg["detour_factor"]
    return km / cfg["speed_kmh"] * 60


def fallback_etas(lat: float, lon: float, hospitals) -> dict[int, Eta]:
    return {h.id: Eta(round(fallback_minutes(lat, lon, h.lat, h.lon), 1), "fallback") for h in hospitals}
