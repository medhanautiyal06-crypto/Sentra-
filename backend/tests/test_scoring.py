import pytest

from app.config_loader import scoring
from app.engine.scoring import (freshness_score, match_score, resource_score,
                                score_hospital, time_score)
from helpers import make_hospital

BANDS = scoring()["freshness_bands"]


def test_match_is_share_of_preferred_present():
    h = make_hospital(blood_bank=True, has_ct=False)
    assert match_score(h, ["blood_bank", "ct"]) == 50
    assert match_score(h, ["blood_bank"]) == 100


def test_match_is_100_when_nothing_is_preferred():
    assert match_score(make_hospital(), []) == 100


def test_resources_cap_at_three_beds():
    assert resource_score(make_hospital(icu_beds_free=1), needs_icu=True, cap=3) == pytest.approx(33.33, 0.01)
    assert resource_score(make_hospital(icu_beds_free=10), needs_icu=True, cap=3) == 100


def test_resources_use_er_beds_when_icu_not_required():
    h = make_hospital(icu_beds_free=0, er_beds_free=3)
    assert resource_score(h, needs_icu=False, cap=3) == 100
    assert resource_score(h, needs_icu=True, cap=3) == 0


def test_time_score_scales_and_clamps():
    assert time_score(0, 30) == 100
    assert time_score(15, 30) == 50
    assert time_score(30, 30) == 0
    assert time_score(45, 30) == 0  # never negative


@pytest.mark.parametrize("age,expected", [(0.5, 100), (1.0, 70), (2.9, 70), (5.9, 40), (6.0, 0), (30, 0)])
def test_freshness_bands(age, expected):
    assert freshness_score(age, BANDS) == expected


def test_total_uses_config_weights():
    h = make_hospital(blood_bank=True, icu_beds_free=3)
    s = score_hospital(h, preferred=["blood_bank"], needs_icu=True, eta_min=15,
                       limit_min=30, age_hours=0.5)
    # 0.40*100 + 0.25*100 + 0.20*50 + 0.15*100
    assert s.total == pytest.approx(90.0)


def test_custom_weights_change_the_total():
    custom = {**scoring(), "weights": {"match": 0, "resources": 0, "time": 1, "freshness": 0}}
    s = score_hospital(make_hospital(), preferred=[], needs_icu=False, eta_min=15,
                       limit_min=30, age_hours=0.5, config=custom)
    assert s.total == pytest.approx(50.0)
