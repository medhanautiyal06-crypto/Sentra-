"""Step 3: the weighted score for one hospital.

S(H) = 0.40*M + 0.25*R + 0.20*T + 0.15*F, each part scaled 0-100.
The weights and bands come from config/scoring.yaml.
Acceptance is NOT part of the score: it is a yes/no gate after ranking.
"""
from dataclasses import dataclass

from .. import config_loader
from .filtering import has_facility


@dataclass
class ScoreBreakdown:
    match: float       # M
    resources: float   # R
    time: float        # T
    freshness: float   # F
    total: float

    def as_dict(self) -> dict:
        return {k: round(v, 1) for k, v in self.__dict__.items()}


def match_score(hospital, preferred: list[str]) -> float:
    """M: share of preferred facilities present x 100.

    With no preferred facilities there is nothing to miss, so M = 100.
    """
    if not preferred:
        return 100.0
    present = sum(1 for f in preferred if has_facility(hospital, f))
    return 100.0 * present / len(preferred)


def resource_score(hospital, needs_icu: bool, cap: int) -> float:
    """R: min(free beds, cap) / cap x 100. ICU beds if ICU is required, else ER beds."""
    beds = hospital.icu_beds_free if needs_icu else hospital.er_beds_free
    return 100.0 * min(beds, cap) / cap


def time_score(eta_min: float, limit_min: float) -> float:
    """T: 100 x (1 - ETA / limit), clamped to 0-100.

    Beyond the limit (only possible in fallback modes) T is 0, not negative.
    """
    return max(0.0, min(100.0, 100.0 * (1 - eta_min / limit_min)))


def freshness_score(age_hours: float, bands: list[dict]) -> float:
    """F: 100 if updated < 1 h, 70 if < 3 h, 40 if < 6 h, else 0."""
    for band in bands:
        if age_hours < band["max_hours"]:
            return float(band["score"])
    return 0.0


def score_hospital(hospital, *, preferred: list[str], needs_icu: bool, eta_min: float,
                   limit_min: float, age_hours: float, config: dict | None = None) -> ScoreBreakdown:
    config = config or config_loader.scoring()
    w = config["weights"]
    m = match_score(hospital, preferred)
    r = resource_score(hospital, needs_icu, config["resource_bed_cap"])
    t = time_score(eta_min, limit_min)
    f = freshness_score(age_hours, config["freshness_bands"])
    total = w["match"] * m + w["resources"] * r + w["time"] * t + w["freshness"] * f
    return ScoreBreakdown(match=m, resources=r, time=t, freshness=f, total=total)
