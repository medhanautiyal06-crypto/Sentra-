"""Step 1: turn the crew's assessment into severity + required facilities.

Pure function, no database: easy to test and to explain.
"""
from dataclasses import dataclass, field

from .. import config_loader

# Flags the crew can set on the ambulance screen.
ASSESSMENT_FLAGS = (
    "conscious", "head_injury", "heavy_bleeding", "breathing_trouble",
    "spine_injury", "limb_fracture", "minor_only",
)


@dataclass
class TriageResult:
    severity: str                      # critical / serious / stable
    must_have: list                    # e.g. ["ct", {"any_of": ["orthopaedics", "neurosurgeon"]}]
    preferred: list[str]               # scored, not required
    matched_rules: list[str]           # rule labels, for the explanation
    flags: list[str] = field(default_factory=list)  # warnings for the coordinator


def _active_flags(assessment: dict) -> set[str]:
    active = {f for f in ASSESSMENT_FLAGS if assessment.get(f)}
    if not assessment.get("conscious"):
        active.add("not_conscious")
    return active


def _matches(rule: dict, active: set[str]) -> bool:
    return all(f in active for f in rule.get("all", [])) and not any(
        f in active for f in rule.get("none", [])
    )


def _add_unique(target: list, items: list) -> None:
    for item in items:
        if item not in target:
            target.append(item)


def triage(assessment: dict, rules: dict | None = None) -> TriageResult:
    rules = rules or config_loader.triage_rules()
    order = rules["severity_order"]
    active = _active_flags(assessment)

    matched = [r for r in rules["rules"] if _matches(r, active)]
    flags = []
    if not matched:
        # No table row fits: use the first fallback that matches.
        fallback = next(r for r in rules["fallback_rules"] if _matches(r, active))
        matched = [fallback]
        flags.append(f"no triage rule matched; used '{fallback['label']}' - coordinator please check")

    # Highest severity of all matched rules.
    severity = max((r["severity"] for r in matched), key=order.index)

    # Union of all must-haves (keeping any_of groups as they are).
    must_have: list = []
    for r in matched:
        _add_unique(must_have, r["must_have"])

    # Preferred facilities, minus anything already required (it is guaranteed).
    required_names = {m for m in must_have if isinstance(m, str)}
    preferred: list[str] = []
    for r in matched:
        _add_unique(preferred, [p for p in r["preferred"] if p not in required_names])

    return TriageResult(
        severity=severity,
        must_have=must_have,
        preferred=preferred,
        matched_rules=[r["label"] for r in matched],
        flags=flags,
    )
