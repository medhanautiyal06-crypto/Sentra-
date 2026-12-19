"""Step 2: drop hospitals that lack a must-have facility.

Each facility name from triage_rules.yaml maps to one check on a hospital.
`hospital` can be an ORM Hospital or any object with the same attributes.
"""

# facility name -> (check, human-readable reason when missing)
FACILITY_CHECKS = {
    "er_bed": (lambda h: h.er_beds_free > 0, "no free ER bed"),
    "icu_bed": (lambda h: h.icu_beds_free > 0, "no free ICU bed"),
    "ct": (lambda h: h.has_ct, "no CT scanner"),
    "neurosurgeon": (lambda h: h.neurosurgeon_on_duty, "no neurosurgeon on duty"),
    "emergency_surgery": (lambda h: h.emergency_surgery, "no emergency surgery"),
    "blood_bank": (lambda h: h.blood_bank, "no blood bank"),
    "orthopaedics": (lambda h: h.orthopaedics, "no orthopaedics"),
    "xray": (lambda h: h.has_xray, "no X-ray"),
    "operation_theatre": (lambda h: h.operation_theatre, "no operation theatre"),
}

# Short names for reason lists, e.g. "has blood bank".
FACILITY_LABELS = {
    "er_bed": "ER bed", "icu_bed": "ICU bed", "ct": "CT", "neurosurgeon": "neurosurgeon",
    "emergency_surgery": "emergency surgery", "blood_bank": "blood bank",
    "orthopaedics": "orthopaedics", "xray": "X-ray", "operation_theatre": "operation theatre",
}


def has_facility(hospital, facility: str) -> bool:
    check, _ = FACILITY_CHECKS[facility]
    return bool(check(hospital))


def describe_requirement(req) -> str:
    if isinstance(req, dict):
        return " or ".join(FACILITY_LABELS[f] for f in req["any_of"])
    return FACILITY_LABELS[req]


def missing_requirements(hospital, must_have: list) -> list[str]:
    """Reasons this hospital fails the must-haves (empty list = it passes)."""
    reasons = []
    for req in must_have:
        if isinstance(req, dict):  # {"any_of": [...]}: one of them is enough
            if not any(has_facility(hospital, f) for f in req["any_of"]):
                reasons.append("no " + " and no ".join(FACILITY_LABELS[f] for f in req["any_of"]))
        elif not has_facility(hospital, req):
            reasons.append(FACILITY_CHECKS[req][1])
    return reasons


def filter_hospitals(hospitals, must_have: list) -> tuple[list, list[tuple]]:
    """Split hospitals into (passing, [(hospital, reasons), ...])."""
    passing, excluded = [], []
    for h in hospitals:
        reasons = missing_requirements(h, must_have)
        if reasons:
            excluded.append((h, reasons))
        else:
            passing.append(h)
    return passing, excluded
