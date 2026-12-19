from app.engine.filtering import filter_hospitals, missing_requirements
from helpers import make_hospital


def test_hospital_with_everything_passes():
    assert missing_requirements(make_hospital(), ["ct", "neurosurgeon", "icu_bed"]) == []


def test_missing_ct_is_excluded_with_reason():
    reasons = missing_requirements(make_hospital(has_ct=False), ["ct", "er_bed"])
    assert reasons == ["no CT scanner"]


def test_zero_beds_count_as_missing():
    reasons = missing_requirements(make_hospital(icu_beds_free=0, er_beds_free=0), ["er_bed", "icu_bed"])
    assert reasons == ["no free ER bed", "no free ICU bed"]


def test_any_of_group_is_satisfied_by_either_option():
    group = [{"any_of": ["orthopaedics", "neurosurgeon"]}]
    assert missing_requirements(make_hospital(orthopaedics=False), group) == []
    assert missing_requirements(make_hospital(neurosurgeon_on_duty=False), group) == []
    both_missing = make_hospital(orthopaedics=False, neurosurgeon_on_duty=False)
    assert missing_requirements(both_missing, group) == ["no orthopaedics and no neurosurgeon"]


def test_filter_splits_passing_and_excluded():
    good, bad = make_hospital(1), make_hospital(2, has_ct=False)
    passing, excluded = filter_hospitals([good, bad], ["ct"])
    assert passing == [good]
    assert excluded == [(bad, ["no CT scanner"])]
