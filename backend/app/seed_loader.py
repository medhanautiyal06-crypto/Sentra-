"""Load data/hospitals_seed.json into the database.

Used by the API on startup (only when the table is empty) and by
scripts/load_db.py (to reset the data on purpose).
"""
import json
from datetime import timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .models import Hospital, utcnow
from .settings import DATA_DIR

SEED_FILE = DATA_DIR / "hospitals_seed.json"


def load_hospitals(session: Session, reset: bool = False) -> int:
    """Insert all seed hospitals. Returns how many were inserted (0 if skipped)."""
    if reset:
        session.execute(delete(Hospital))
    elif session.scalar(select(func.count()).select_from(Hospital)):
        return 0  # already loaded; keep any status changes made during the demo

    seed = json.loads(SEED_FILE.read_text(encoding="utf-8"))
    now = utcnow()
    for h in seed["hospitals"]:
        caps = dict(h["capabilities"])
        # The seed stores an age, not a timestamp, so "stale" is always relative
        # to when the data is loaded.
        age = caps.pop("status_age_minutes")
        caps.pop("simulated")
        session.add(
            Hospital(
                id=h["id"], osm_id=h["osm_id"], name=h["name"], type=h["type"],
                tier=h["tier"], lat=h["lat"], lon=h["lon"],
                status_updated_at=now - timedelta(minutes=age),
                simulated=True,
                **caps,
            )
        )
    session.commit()
    return len(seed["hospitals"])
