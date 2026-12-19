import json

from fastapi.testclient import TestClient

from app.main import app
from app.settings import DATA_DIR
from seed_hospitals import generate, tier_for


def load_osm():
    return json.loads((DATA_DIR / "hospitals_osm.json").read_text(encoding="utf-8"))


def test_seed_is_reproducible():
    osm = load_osm()
    assert generate(osm, seed=42) == generate(osm, seed=42)


def test_every_capability_record_is_marked_simulated():
    seed = json.loads((DATA_DIR / "hospitals_seed.json").read_text(encoding="utf-8"))
    assert all(h["capabilities"]["simulated"] is True for h in seed["hospitals"])


def test_seed_contains_full_and_stale_hospitals():
    seeded = generate(load_osm())
    full = [h for h in seeded if h["capabilities"]["icu_beds_free"] + h["capabilities"]["er_beds_free"] == 0]
    stale = [h for h in seeded if h["capabilities"]["status_age_minutes"] > 360]
    assert full and stale


def test_major_hospitals_have_more_facilities_than_small_ones():
    seeded = generate(load_osm())

    def avg_facilities(tier):
        hs = [h for h in seeded if h["tier"] == tier]
        keys = ("has_ct", "neurosurgeon_on_duty", "emergency_surgery", "blood_bank", "orthopaedics")
        return sum(sum(h["capabilities"][k] for k in keys) for h in hs) / len(hs)

    assert avg_facilities("major") > avg_facilities("small")


def test_tier_rules():
    assert tier_for("All India Institute of Medical Sciences, Rishikesh", "government") == "major"
    assert tier_for("Government Hospital Chakrata", "unknown") == "district"
    assert tier_for("Archit Clinic", "private") == "small"
    assert tier_for("Ananda Hospital", "unknown") == "medium"


def test_hospitals_endpoint_lists_seeded_hospitals():
    with TestClient(app) as client:  # `with` runs startup, which loads the seed
        data = client.get("/hospitals").json()
    assert len(data) == len(load_osm())
    first = data[0]
    assert first["simulated"] is True
    assert first["availability"] in {"full", "limited", "available"}
    assert isinstance(first["stale"], bool)


def test_unknown_hospital_returns_404():
    with TestClient(app) as client:
        assert client.get("/hospitals/99999").status_code == 404
