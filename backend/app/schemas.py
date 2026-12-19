"""Response shapes for the API (Pydantic)."""
from pydantic import BaseModel, Field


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


class Assessment(BaseModel):
    """The crew's big-button answers. Everything is yes/no: no typing."""
    conscious: bool
    head_injury: bool = False
    heavy_bleeding: bool = False
    breathing_trouble: bool = False
    spine_injury: bool = False
    limb_fracture: bool = False
    minor_only: bool = False


class CaseIn(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    assessment: Assessment


class ResponseIn(BaseModel):
    hospital_id: int
    accept: bool
    reason: str | None = Field(default=None, max_length=200)


class HospitalStatusIn(BaseModel):
    """Fields the hospital desk can change. Anything left out stays as it is."""
    icu_beds_free: int | None = Field(default=None, ge=0, le=500)
    er_beds_free: int | None = Field(default=None, ge=0, le=500)
    has_ct: bool | None = None
    neurosurgeon_on_duty: bool | None = None
    emergency_surgery: bool | None = None
    blood_bank: bool | None = None
    orthopaedics: bool | None = None
    has_xray: bool | None = None
    operation_theatre: bool | None = None
