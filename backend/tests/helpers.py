"""Small factory for fake hospitals, so engine tests need no database."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from app.engine.ranking import Eta

NOW = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)

FULLY_EQUIPPED = dict(
    has_ct=True, neurosurgeon_on_duty=True, emergency_surgery=True, blood_bank=True,
    orthopaedics=True, has_xray=True, operation_theatre=True,
    icu_beds_free=5, er_beds_free=5, empanelled=False,
)


def make_hospital(id=1, name=None, age_hours=0.5, **overrides):
    """A fully equipped, freshly updated hospital unless overridden."""
    fields = {**FULLY_EQUIPPED, **overrides}
    return SimpleNamespace(
        id=id, name=name or f"Hospital {id}", lat=30.3, lon=78.0,
        status_updated_at=NOW - timedelta(hours=age_hours), **fields,
    )


def etas(**minutes_by_id):
    """etas(h1=10, h2=20) -> {1: Eta(10, 'fallback'), 2: Eta(20, 'fallback')}"""
    return {int(k[1:]): Eta(v, "fallback") for k, v in minutes_by_id.items()}
