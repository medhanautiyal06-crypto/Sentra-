"""Response shapes for the API (Pydantic)."""
from pydantic import BaseModel


class HospitalOut(BaseModel):
    id: int
    name: str
    type: str
    tier: str
    lat: float
    lon: float
    has_ct: bool
    neurosurgeon_on_duty: bool
    emergency_surgery: bool
    blood_bank: bool
    orthopaedics: bool
    has_xray: bool
    operation_theatre: bool
    icu_beds_free: int
    er_beds_free: int
    empanelled: bool
    status_updated_at: str
    status_age_hours: float
    stale: bool
    availability: str
    simulated: bool
