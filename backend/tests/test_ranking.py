"""Ranking, tie-breaks, time limits, fallbacks and the explanations."""
from app.engine.ranking import rank_hospitals
from helpers import NOW, etas, make_hospital

HEAD = {"conscious": False, "head_injury": True}       # critical, 30 min
FRACTURE = {"conscious": True, "limb_fracture": True}  # serious, 60 min


def ids(result):
    return [r.hospital_id for r in result.ranked]


def test_closer_equal_hospital_ranks_first():
    hs = [make_hospital(1), make_hospital(2)]
    r = rank_hospitals(HEAD, hs, etas(h1=20, h2=10), now=NOW)
    assert r.mode == "normal"
    assert ids(r) == [2, 1]


def test_incapable_hospital_is_excluded_with_reason():
    hs = [make_hospital(1, has_ct=False), make_hospital(2)]
    r = rank_hospitals(HEAD, hs, etas(h1=5, h2=20), now=NOW)
    assert ids(r) == [2]
    assert r.excluded[0]["reasons"] == ["excluded: no CT scanner"]


def test_tie_break_puts_empanelled_first():
    hs = [make_hospital(1, empanelled=False), make_hospital(2, empanelled=True)]
    r = rank_hospitals(HEAD, hs, etas(h1=10, h2=10), now=NOW)
    assert ids(r) == [2, 1]


def test_hospital_over_time_limit_is_excluded():
    hs = [make_hospital(1), make_hospital(2)]
    r = rank_hospitals(HEAD, hs, etas(h1=10, h2=45), now=NOW)
    assert ids(r) == [1]
    assert "over the 30 min limit" in r.excluded[0]["reasons"][0]


def test_reasons_explain_the_ranking():
    r = rank_hospitals(HEAD, [make_hospital(1, icu_beds_free=1)], etas(h1=18), now=NOW)
    assert r.ranked[0].reasons[0] == "ranked 1st: 18 min away (fallback), 1 ICU bed free"
    assert set(r.ranked[0].breakdown) == {"match", "resources", "time", "freshness", "total"}


def test_critical_with_no_capable_hospital_in_time_goes_to_nearest_er_and_flags_transfer():
    hs = [
        make_hospital(1, has_ct=False),  # near ER, cannot treat head injury
        make_hospital(2),                # capable but 50 min away
    ]
    r = rank_hospitals(HEAD, hs, etas(h1=8, h2=50), now=NOW)
    assert r.mode == "stabilise_and_transfer"
    assert ids(r) == [1]
    assert r.transfer_target.hospital_id == 2
    assert any("transfer" in f for f in r.flags)


def test_serious_with_none_in_time_stretches_to_1_5x_and_flags_coordinator():
    r = rank_hospitals(FRACTURE, [make_hospital(1)], etas(h1=80), now=NOW)  # limit 60, x1.5 = 90
    assert r.mode == "stretched"
    assert ids(r) == [1]
    assert any("coordinator" in f for f in r.flags)


def test_serious_beyond_stretch_falls_back_to_nearest_er():
    hs = [make_hospital(1), make_hospital(2, orthopaedics=False)]
    r = rank_hospitals(FRACTURE, hs, etas(h1=120, h2=10), now=NOW)
    assert r.mode == "nearest_er_only"
    assert ids(r) == [2]


def test_stale_status_lowers_the_score():
    fresh, stale = make_hospital(1, age_hours=0.2), make_hospital(2, age_hours=10)
    r = rank_hospitals(HEAD, [fresh, stale], etas(h1=10, h2=10), now=NOW)
    assert ids(r) == [1, 2]
    assert "(stale)" in r.ranked[1].reasons[-1]


def test_full_hospital_is_never_ranked_even_if_rules_do_not_need_beds():
    # The fracture rule needs X-ray + orthopaedics only, not a bed.
    hs = [make_hospital(1, er_beds_free=0, icu_beds_free=0), make_hospital(2)]
    r = rank_hospitals(FRACTURE, hs, etas(h1=5, h2=20), now=NOW)
    assert ids(r) == [2]
    assert "hospital is full" in r.excluded[0]["reasons"][0]
