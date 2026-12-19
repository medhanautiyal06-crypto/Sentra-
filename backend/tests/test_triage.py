"""One test per table row, plus combinations and fallbacks."""
from app.engine.triage import triage


def test_row1_unconscious_head_injury_is_critical_and_needs_neuro():
    t = triage({"conscious": False, "head_injury": True})
    assert t.severity == "critical"
    assert t.must_have == ["er_bed", "ct", "neurosurgeon", "icu_bed"]
    assert t.preferred == ["blood_bank"]


def test_row2_heavy_bleeding():
    t = triage({"conscious": True, "heavy_bleeding": True})
    assert t.severity == "critical"
    assert t.must_have == ["emergency_surgery", "blood_bank"]
    assert t.preferred == ["icu_bed"]


def test_row3_breathing_trouble():
    t = triage({"conscious": True, "breathing_trouble": True})
    assert t.severity == "critical"
    assert t.must_have == ["emergency_surgery", "icu_bed"]
    assert t.preferred == ["ct"]


def test_row4_spine_needs_ct_and_ortho_or_neuro():
    t = triage({"conscious": True, "spine_injury": True})
    assert t.severity == "serious"
    assert t.must_have == ["ct", {"any_of": ["orthopaedics", "neurosurgeon"]}]


def test_row5_limb_fracture_conscious():
    t = triage({"conscious": True, "limb_fracture": True})
    assert t.severity == "serious"
    assert t.must_have == ["xray", "orthopaedics"]
    assert t.preferred == ["operation_theatre"]


def test_row6_minor_only():
    t = triage({"conscious": True, "minor_only": True})
    assert t.severity == "stable"
    assert t.must_have == ["er_bed"]
    assert t.preferred == []


def test_combined_rows_take_all_must_haves_and_highest_severity():
    t = triage({"conscious": True, "heavy_bleeding": True, "limb_fracture": True})
    assert t.severity == "critical"  # bleeding (critical) beats fracture (serious)
    assert set(t.must_have) == {"emergency_surgery", "blood_bank", "xray", "orthopaedics"}
    assert len(t.matched_rules) == 2


def test_preferred_that_is_already_required_is_dropped():
    # Bleeding prefers an ICU bed; breathing trouble requires one.
    t = triage({"conscious": True, "heavy_bleeding": True, "breathing_trouble": True})
    assert "icu_bed" in t.must_have
    assert "icu_bed" not in t.preferred


def test_minor_only_is_ignored_when_a_real_injury_is_ticked():
    t = triage({"conscious": True, "minor_only": True, "limb_fracture": True})
    assert t.severity == "serious"
    assert t.matched_rules == ["Limb fracture, conscious and stable"]


def test_unconscious_without_head_injury_uses_flagged_critical_fallback():
    t = triage({"conscious": False})
    assert t.severity == "critical"
    assert t.flags  # coordinator is told no table row matched


def test_conscious_head_injury_uses_flagged_default_fallback():
    t = triage({"conscious": True, "head_injury": True})
    assert t.severity == "serious"
    assert t.must_have == ["er_bed"]
    assert t.flags
