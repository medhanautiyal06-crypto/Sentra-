"""Step 4: put it together - triage, filter, time limit, score, rank, explain.

Inputs are plain data (hospitals + ETAs), so this runs the same way in the
API, the tests and the evaluation script.

Modes (what happened, shown to the crew and coordinator):
  normal                  suitable hospitals exist inside the time limit
  stretched               non-critical: none inside the limit, best within 1.5x
  stabilise_and_transfer  critical: none inside the limit -> nearest ER now,
                          then transfer; the best capable hospital is suggested
  nearest_er_only         nothing suitable anywhere -> nearest ER
"""
from dataclasses import dataclass, field
from datetime import datetime, timezone

from .. import config_loader
from .filtering import FACILITY_LABELS, filter_hospitals, has_facility
from .scoring import score_hospital
from .triage import TriageResult, triage


@dataclass
class Eta:
    minutes: float
    method: str  # "osrm" or "fallback"


@dataclass
class Ranked:
    hospital_id: int
    name: str
    eta_min: float
    eta_method: str
    score: float
    breakdown: dict
    empanelled: bool
    reasons: list[str]

    def as_dict(self) -> dict:
        return dict(self.__dict__)


@dataclass
class RankingResult:
    severity: str
    time_limit_min: float
    must_have: list
    preferred: list[str]
    matched_rules: list[str]
    mode: str
    ranked: list[Ranked]
    excluded: list[dict]
    flags: list[str] = field(default_factory=list)
    transfer_target: Ranked | None = None

    def as_dict(self) -> dict:
        d = dict(self.__dict__)
        d["ranked"] = [r.as_dict() for r in self.ranked]
        d["transfer_target"] = self.transfer_target.as_dict() if self.transfer_target else None
        return d


def ordinal(n: int) -> str:
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def status_age_hours(hospital, now: datetime) -> float:
    updated = hospital.status_updated_at
    if updated.tzinfo is None:  # SQLite returns naive datetimes; we store UTC
        updated = updated.replace(tzinfo=timezone.utc)
    return (now - updated).total_seconds() / 3600


def is_full(hospital) -> bool:
    return hospital.er_beds_free == 0 and hospital.icu_beds_free == 0


def _needs_icu(t: TriageResult) -> bool:
    return "icu_bed" in t.must_have


def _score_and_explain(hospitals, etas, t, limit, now, config) -> list[Ranked]:
    """Score every hospital, sort, and write the plain-English reasons."""
    needs_icu = _needs_icu(t)
    rows = []
    for h in hospitals:
        eta = etas[h.id]
        age = status_age_hours(h, now)
        s = score_hospital(h, preferred=t.preferred, needs_icu=needs_icu, eta_min=eta.minutes,
                           limit_min=limit, age_hours=age, config=config)
        rows.append((h, eta, age, s))

    # Highest score first. Tie-break: empanelled (cashless) hospitals first,
    # then the shorter ETA. Scores are rounded so tiny float differences
    # count as a tie.
    rows.sort(key=lambda r: (-round(r[3].total, 1), not r[0].empanelled, r[1].minutes))

    ranked = []
    for pos, (h, eta, age, s) in enumerate(rows, start=1):
        beds = h.icu_beds_free if needs_icu else h.er_beds_free
        bed_kind = "ICU" if needs_icu else "ER"
        reasons = [
            f"ranked {ordinal(pos)}: {eta.minutes:.0f} min away ({eta.method}), "
            f"{beds} {bed_kind} bed{'s' if beds != 1 else ''} free"
        ]
        have = [FACILITY_LABELS[p] for p in t.preferred if has_facility(h, p)]
        lack = [FACILITY_LABELS[p] for p in t.preferred if not has_facility(h, p)]
        if have:
            reasons.append("has preferred: " + ", ".join(have))
        if lack:
            reasons.append("lacks preferred: " + ", ".join(lack))
        reasons.append(f"status updated {age:.1f} h ago" + (" (stale)" if age >= 6 else ""))
        if h.empanelled:
            reasons.append("cashless scheme (empanelled)")
        ranked.append(Ranked(h.id, h.name, round(eta.minutes, 1), eta.method,
                             round(s.total, 1), s.as_dict(), h.empanelled, reasons))
    return ranked


def _nearest_er(hospitals, etas) -> list:
    with_er = [h for h in hospitals if h.er_beds_free > 0]
    return sorted(with_er, key=lambda h: etas[h.id].minutes)[:1]


def rank_hospitals(assessment: dict, hospitals: list, etas: dict[int, Eta],
                   now: datetime | None = None, rules: dict | None = None,
                   config: dict | None = None) -> RankingResult:
    now = now or datetime.now(timezone.utc)
    config = config or config_loader.scoring()
    t = triage(assessment, rules)
    limit = config["time_limits_min"][t.severity]
    flags = list(t.flags)

    # 0. A full hospital (no free ER and no free ICU bed) cannot take any
    #    patient, whatever the injury. This is what "mark hospital full" relies on.
    excluded = [{"hospital_id": h.id, "name": h.name,
                 "reasons": ["excluded: hospital is full (no free ER or ICU bed)"]}
                for h in hospitals if is_full(h)]
    open_hospitals = [h for h in hospitals if not is_full(h)]

    # 1. Must-have filter.
    capable, missing = filter_hospitals(open_hospitals, t.must_have)
    excluded += [{"hospital_id": h.id, "name": h.name, "reasons": ["excluded: " + r for r in reasons]}
                 for h, reasons in missing]

    # 2. Time limit.
    inside = [h for h in capable if etas[h.id].minutes <= limit]
    for h in capable:
        if h not in inside:
            excluded.append({"hospital_id": h.id, "name": h.name, "reasons": [
                f"excluded: {etas[h.id].minutes:.0f} min away, over the {limit} min limit for {t.severity}"
            ]})

    mode, transfer_target = "normal", None
    candidates, score_limit = inside, limit

    # 3. Fallbacks when nothing suitable is inside the limit.
    if not inside:
        if t.severity == "critical":
            mode = "stabilise_and_transfer"
            candidates = _nearest_er(hospitals, etas)
            # The best capable hospital (any distance) is the transfer target.
            if capable:
                transfer_target = _score_and_explain(capable, etas, t, limit, now, config)[0]
            flags.append("critical: no capable hospital within the time limit - "
                         "stabilise at the nearest ER and arrange a transfer")
        else:
            score_limit = limit * config["non_critical_stretch"]
            candidates = [h for h in capable if etas[h.id].minutes <= score_limit]
            mode = "stretched"
            flags.append(f"no capable hospital within {limit} min; showing those within "
                         f"{score_limit:.0f} min - coordinator please check")
            if not candidates:
                mode = "nearest_er_only"
                candidates = _nearest_er(hospitals, etas)
                flags.append("no capable hospital within the stretched limit - nearest ER only")
        if not candidates:
            flags.append("no hospital with a free ER bed found")

    ranked = _score_and_explain(candidates, etas, t, score_limit, now, config)
    if mode in ("stabilise_and_transfer", "nearest_er_only"):
        for r in ranked:
            r.reasons.insert(0, "nearest ER for stabilisation (does not meet all must-haves)")

    return RankingResult(
        severity=t.severity, time_limit_min=limit, must_have=t.must_have,
        preferred=t.preferred, matched_rules=t.matched_rules, mode=mode,
        ranked=ranked, excluded=excluded, flags=flags, transfer_target=transfer_target,
    )
