"""Add SIMULATED capabilities to the real OSM hospital locations.

Input:  data/hospitals_osm.json   (real names and locations)
Output: data/hospitals_seed.json  (same hospitals + simulated capabilities)

Nothing in the "capabilities" block is real. Every capability record carries
"simulated": true, and the UI and README say so.

How the simulation stays realistic:
  1. Each hospital gets a size tier from its name (major / district / medium / small).
  2. Each tier has its own probability for each facility, so a medical college
     usually has CT and a neurosurgeon, and a nursing home usually does not.
  3. Some hospitals are deliberately full (no free beds) and some have stale
     status (last updated more than 6 hours ago), so the demo shows both cases.

A fixed seed (42) makes the output identical on every run.

Usage (from repo root):
    python scripts/seed_hospitals.py
"""
import json
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IN_FILE = ROOT / "data" / "hospitals_osm.json"
OUT_FILE = ROOT / "data" / "hospitals_seed.json"
SEED = 42

# Name patterns -> tier. Checked in this order; the first match wins.
TIER_PATTERNS = [
    # Known large institutions only. A name like "Super Speciality" alone is
    # self-description, not evidence of size, so such hospitals stay "medium".
    ("major", r"aiims|all india institute|government doon|indiresh|sgrr|medical college|"
              r"max super|himalayan institute|fortis|synergy|graphic era|subharti|kailash"),
    ("district", r"government|govt|general hospital|deen dayal|s\.p\.s|chc|ongc|community hospital"),
    ("small", r"clinic|nursing home|maternity|infirmary|health center|\bdr\b|surgical cent"),
]

# Probability that a hospital of each tier has each facility.
# These numbers are assumptions for the demo, not survey data.
FACILITY_PROB = {
    #            ct    neuro  surgery blood  ortho  xray  ot
    "major":    (0.95, 0.75, 0.95,   0.90,  0.95,  1.00, 1.00),
    "district": (0.50, 0.15, 0.70,   0.60,  0.60,  0.95, 0.80),
    "medium":   (0.35, 0.15, 0.60,   0.30,  0.60,  0.90, 0.80),
    "small":    (0.05, 0.02, 0.20,   0.05,  0.20,  0.50, 0.30),
}
FACILITIES = ("has_ct", "neurosurgeon_on_duty", "emergency_surgery", "blood_bank",
              "orthopaedics", "has_xray", "operation_theatre")

# Maximum free beds per tier: (ICU, ER).
MAX_BEDS = {"major": (12, 15), "district": (4, 8), "medium": (4, 6), "small": (1, 3)}

FULL_SHARE = 0.10  # about 10% of hospitals are full right now


def tier_for(name: str, hospital_type: str) -> str:
    lowered = name.lower()
    for tier, pattern in TIER_PATTERNS:
        if re.search(pattern, lowered):
            return tier
    # An untagged government facility is at least district level.
    return "district" if hospital_type == "government" else "medium"


def status_age_minutes(rng: random.Random) -> int:
    """How long ago the hospital last updated its status.

    Mix: 50% within 1 h, 20% 1-3 h, 15% 3-6 h, 15% stale (6-24 h).
    """
    roll = rng.random()
    if roll < 0.50:
        return rng.randint(1, 59)
    if roll < 0.70:
        return rng.randint(60, 179)
    if roll < 0.85:
        return rng.randint(180, 359)
    return rng.randint(361, 1440)


def simulate(hospital: dict, rng: random.Random) -> dict:
    tier = tier_for(hospital["name"], hospital["type"])
    caps = {
        name: rng.random() < prob
        for name, prob in zip(FACILITIES, FACILITY_PROB[tier])
    }
    # Emergency surgery needs an operation theatre.
    if caps["emergency_surgery"]:
        caps["operation_theatre"] = True

    max_icu, max_er = MAX_BEDS[tier]
    if rng.random() < FULL_SHARE:
        icu, er = 0, 0
    else:
        # Small hospitals often have no ICU at all.
        icu = rng.randint(0, max_icu) if tier != "small" or rng.random() < 0.2 else 0
        er = rng.randint(0, max_er)

    caps.update(
        icu_beds_free=icu,
        er_beds_free=er,
        # Government hospitals are almost always in the cashless scheme.
        empanelled=rng.random() < (0.9 if hospital["type"] == "government" or tier == "district" else 0.5),
        status_age_minutes=status_age_minutes(rng),
        simulated=True,
    )
    return {**hospital, "tier": tier, "capabilities": caps}


def generate(osm_hospitals: list[dict], seed: int = SEED) -> list[dict]:
    """Deterministic: the same input and seed always give the same output."""
    rng = random.Random(seed)
    ordered = sorted(osm_hospitals, key=lambda h: h["osm_id"])
    return [{"id": i + 1, **simulate(h, rng)} for i, h in enumerate(ordered)]


def main() -> int:
    osm = json.loads(IN_FILE.read_text(encoding="utf-8"))
    seeded = generate(osm)
    payload = {
        "_note": "Locations and names are real (OpenStreetMap, ODbL). "
                 "Every capability is SIMULATED for the demo.",
        "seed": SEED,
        "hospitals": seeded,
    }
    OUT_FILE.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    tiers = {}
    for h in seeded:
        tiers[h["tier"]] = tiers.get(h["tier"], 0) + 1
    full = sum(1 for h in seeded if h["capabilities"]["icu_beds_free"] == 0 and h["capabilities"]["er_beds_free"] == 0)
    stale = sum(1 for h in seeded if h["capabilities"]["status_age_minutes"] > 360)
    print(f"seeded {len(seeded)} hospitals: tiers {tiers}, full {full}, stale {stale}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
