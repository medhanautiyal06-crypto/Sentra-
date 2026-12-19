"""Fetch real hospital locations from OpenStreetMap (Overpass API).

Output: data/hospitals_osm.json, a list of {osm_id, name, type, lat, lon, district}.

Only locations and names are real. Capabilities (beds, CT, ...) are added later
by seed_hospitals.py and are SIMULATED.

Usage (from repo root):
    python scripts/fetch_hospitals.py

The output file is committed, so a fresh clone does not need to run this.
OSM data is (c) OpenStreetMap contributors, licensed under ODbL.
"""
import json
import re
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "hospitals_osm.json"

# The free Overpass servers are often busy (HTTP 429/502/504), so we try
# each mirror a few times before giving up.
OVERPASS_MIRRORS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]
# District boundaries in OSM India are admin_level 5.
PRIMARY_DISTRICT = "Dehradun"
# Searched only if the primary district has fewer than MIN_HOSPITALS.
NEIGHBOURS = ["Haridwar", "Tehri Garhwal"]
MIN_HOSPITALS = 30

# OSM tags many specialist clinics as amenity=hospital. A crash patient should
# never be sent to an eye clinic or a blood bank, so we drop these by name.
# The list is deliberately explicit so the team can review and edit it.
EXCLUDE_KEYWORDS = re.compile(
    r"blood bank|\bart\b|ए\.आर\.टी|eye|e\.n\.t|\bent\b|dental|ivf|fertility|"
    r"ayurved|dialysis|dailysis|renal care|epilepsy|cancer research|children|"
    r"mother & child|heart clinic|heart centre",
    re.IGNORECASE,
)
# Entries that are mapping mistakes (not hospitals at all).
EXCLUDE_NAMES = {"medical store", "wedding by fourth munky", "tulas owner", "disaster relief center"}


def query_district(district: str) -> list[dict]:
    """Return every amenity=hospital (node, way or relation) inside one district."""
    query = f"""
    [out:json][timeout:90];
    area["boundary"="administrative"]["admin_level"="5"]["name"="{district}"]->.d;
    nwr["amenity"="hospital"](area.d);
    out center tags;
    """
    hospitals = []
    for el in overpass(query)["elements"]:
        tags = el.get("tags", {})
        # Ways/relations (hospital buildings drawn as shapes) only have a "center".
        lat = el.get("lat") or el.get("center", {}).get("lat")
        lon = el.get("lon") or el.get("center", {}).get("lon")
        name = tags.get("name") or tags.get("name:en")
        if lat is None or not name:
            continue  # unnamed hospitals are hard to demo and to check, so skip them
        hospitals.append(
            {
                "osm_id": f"{el['type']}/{el['id']}",
                "name": name.strip(),
                "type": classify(tags),
                "lat": round(lat, 6),
                "lon": round(lon, 6),
                "district": district,
            }
        )
    return hospitals


def overpass(query: str, attempts: int = 3) -> dict:
    """POST a query to Overpass, retrying across mirrors with a growing pause."""
    last_error = None
    for attempt in range(attempts):
        for url in OVERPASS_MIRRORS:
            try:
                resp = httpx.post(
                    url,
                    data={"data": query},
                    headers={"User-Agent": "lifelink-student-poc/0.1"},
                    timeout=120,
                )
                resp.raise_for_status()
                return resp.json()
            except (httpx.HTTPError, ValueError) as exc:
                last_error = exc
                print(f"  {url} failed ({exc.__class__.__name__}); retrying")
        time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"all Overpass mirrors failed: {last_error}")


def classify(tags: dict) -> str:
    """government / private / unknown, from the operator:type tag (or the name)."""
    op = (tags.get("operator:type") or "").lower()
    if op in ("government", "public"):
        return "government"
    if op in ("private", "community", "charitable", "ngo", "religious"):
        return "private"
    name = (tags.get("name") or "").lower()
    if any(w in name for w in ("government", "govt", "district hospital", "aiims", "esi", "phc", "chc")):
        return "government"
    return "unknown"


def exclusion_reason(name: str) -> str | None:
    """Why a hospital is dropped, or None if it is kept."""
    if name.lower() in EXCLUDE_NAMES:
        return "not a hospital (mapping error or other facility)"
    match = EXCLUDE_KEYWORDS.search(name)
    if match:
        return f"specialist/non-trauma facility ('{match.group(0)}')"
    return None


# Words too common to identify a hospital ("Government Hospital X" and
# "Government Hospital Y" are different places).
GENERIC_WORDS = {"hospital", "and", "the", "government", "govt", "general", "doon", "dehradun",
                 "city", "dr", "sri", "shri", "st", "new", "community", "health", "medical"}


def name_key(name: str) -> str:
    """First distinctive word: 'SUBHARTI HOSPITAL' and 'Subharti Hospital and
    College' both give 'subharti'. Combined with the 1 km distance check in
    dedupe(), this catches one hospital mapped twice."""
    first = re.split(r"[,;(]", name)[0].lower()
    words = [w for w in re.findall(r"[a-z]+", first) if w not in GENERIC_WORDS]
    return words[0] if words else first


def dedupe(hospitals: list[dict]) -> tuple[list[dict], list[dict]]:
    """Drop the same hospital mapped twice: similar name within ~1 km.

    Returns (kept, dropped). The first entry seen is kept.
    """
    kept: list[dict] = []
    dropped: list[dict] = []
    for h in hospitals:
        dup = next(
            (
                k for k in kept
                if name_key(k["name"]) == name_key(h["name"])
                and abs(k["lat"] - h["lat"]) < 0.01
                and abs(k["lon"] - h["lon"]) < 0.01
            ),
            None,
        )
        if dup:
            dropped.append({**h, "reason": f"duplicate of '{dup['name']}'"})
        else:
            kept.append(h)
    return kept, dropped


def clean(hospitals: list[dict]) -> tuple[list[dict], list[dict]]:
    """Apply the exclusion list, then dedupe. Returns (kept, dropped)."""
    kept, dropped = [], []
    for h in hospitals:
        reason = exclusion_reason(h["name"])
        if reason:
            dropped.append({**h, "reason": reason})
        else:
            kept.append(h)
    kept, dupes = dedupe(kept)
    return kept, dropped + dupes


def main() -> int:
    raw = query_district(PRIMARY_DISTRICT)
    hospitals, dropped = clean(raw)
    print(f"{PRIMARY_DISTRICT}: {len(raw)} named, {len(hospitals)} kept")
    for district in NEIGHBOURS:
        if len(hospitals) >= MIN_HOSPITALS:
            break
        time.sleep(2)  # be polite to the free Overpass server
        raw += query_district(district)
        hospitals, dropped = clean(raw)
        print(f"widened to {district}: {len(hospitals)} kept")

    print(f"dropped {len(dropped)}:")
    for d in dropped:
        print(f"  - {d['name']}: {d['reason']}")

    hospitals.sort(key=lambda h: (h["district"] != PRIMARY_DISTRICT, h["name"]))
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(hospitals, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"saved {len(hospitals)} hospitals to {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
