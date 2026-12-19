"""Evaluate LifeLink against a "nearest hospital" baseline on synthetic crashes.

Everything here is a SIMULATION:
  * crash locations are random points on Dehradun's real main roads (OSM),
  * injuries are drawn from an assumed mix (not epidemiological data),
  * hospital capabilities come from the simulated seed,
  * hospital responses (accept / reject / no reply) are simulated.
The numbers show how the algorithm behaves under these assumptions. They are
not evidence about real patients or real hospitals.

Each case is routed twice, against two separate copies of the hospital
state (beds are used up case by case in each copy):
  Baseline  - drive to the nearest hospital by road. No pre-notification.
              If it cannot treat the patient (missing must-have or full),
              the patient needs a second transfer.
  LifeLink  - the full algorithm: triage -> filter -> score -> ask the top 3
              -> the same state machine as the live app, on a virtual clock.

Usage (from repo root):
    python scripts/evaluate.py            # uses cached road data if present
    python scripts/evaluate.py --refresh  # re-fetch roads and travel times

Outputs: results/results.csv, results/RESULTS.md, results/*.png
"""
import argparse
import copy
import csv
import json
import math
import random
import statistics
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts"))

import httpx  # noqa: E402

from app import config_loader  # noqa: E402
from app.acceptance.machine import (CONFIRMED, EXHAUSTED, WAITING,  # noqa: E402
                                    AcceptanceFlow, Timers)
from app.engine.filtering import missing_requirements  # noqa: E402
from app.engine.ranking import Eta, is_full, rank_hospitals  # noqa: E402
from app.engine.triage import triage  # noqa: E402
from app.routing.eta import fallback_minutes  # noqa: E402

# ----------------------------------------------------------------- settings
SEED = 42
N_CASES = 60
NOW = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)  # fixed, so freshness is reproducible

# ASSUMPTIONS (not from data). Change them here; RESULTS.md prints them.
BAND_MIN = 2                 # differences within +/-2 min count as "about the same"
TRANSFER_DELAY_MIN = 30      # handover + re-loading before a second transfer leaves
P_NO_REPLY = 0.15            # chance a hospital never answers a request
REPLY_DELAY_S = (10, 80)     # how long a hospital takes to answer, if it answers
# Accept probability falls as relevant beds run out: 0.25 + 0.65 * min(beds, 3) / 3
P_ACCEPT_MIN, P_ACCEPT_RANGE = 0.25, 0.65

# Assumed injury mix (weights). Not real crash statistics.
INJURY_MIX = [
    ("head injury, unconscious", {"conscious": False, "head_injury": True}, 0.20),
    ("heavy bleeding", {"conscious": True, "heavy_bleeding": True}, 0.12),
    ("breathing trouble", {"conscious": True, "breathing_trouble": True}, 0.10),
    ("spine injury", {"conscious": True, "spine_injury": True}, 0.12),
    ("limb fracture", {"conscious": True, "limb_fracture": True}, 0.22),
    ("minor only", {"conscious": True, "minor_only": True}, 0.12),
    ("bleeding + fracture", {"conscious": True, "heavy_bleeding": True, "limb_fracture": True}, 0.07),
    ("unconscious, no head injury", {"conscious": False}, 0.05),
]

DATA = ROOT / "data"
RESULTS = ROOT / "results"
ROADS_FILE = DATA / "eval_road_points.json"
TIMES_FILE = DATA / "eval_travel_times.json"
OSRM_URL = "https://router.project-osrm.org"
HEADERS = {"User-Agent": "lifelink-student-poc/0.1"}


# =========================================================== input data
def load_hospitals() -> list[SimpleNamespace]:
    seed = json.loads((DATA / "hospitals_seed.json").read_text(encoding="utf-8"))
    hospitals = []
    for h in seed["hospitals"]:
        caps = dict(h["capabilities"])
        age = caps.pop("status_age_minutes")
        caps.pop("simulated")
        hospitals.append(SimpleNamespace(
            id=h["id"], name=h["name"], tier=h["tier"], lat=h["lat"], lon=h["lon"],
            status_updated_at=NOW - timedelta(minutes=age), **caps))
    return hospitals


def fetch_road_points(n: int, rng: random.Random) -> list[list[float]]:
    """Sample n points spread by LENGTH along trunk/primary roads in Dehradun.

    Sampling by length (not by OSM vertex) avoids over-sampling winding
    mountain roads, which have many more vertices per kilometre.
    """
    from fetch_hospitals import overpass  # retries across mirrors

    query = """
    [out:json][timeout:90];
    area["boundary"="administrative"]["admin_level"="5"]["name"="Dehradun"]->.d;
    way["highway"~"^(trunk|primary)$"](area.d);
    out geom;
    """
    segments = []  # (lat1, lon1, lat2, lon2, length)
    for way in overpass(query)["elements"]:
        g = way.get("geometry", [])
        for a, b in zip(g, g[1:]):
            length = math.hypot(b["lat"] - a["lat"], (b["lon"] - a["lon"]) * math.cos(math.radians(a["lat"])))
            segments.append((a["lat"], a["lon"], b["lat"], b["lon"], length))
    total = sum(s[4] for s in segments)
    cumulative, run = [], 0.0
    for s in segments:
        run += s[4]
        cumulative.append(run)
    points = []
    for _ in range(n):
        target = rng.random() * total
        i = next(k for k, c in enumerate(cumulative) if c >= target)
        lat1, lon1, lat2, lon2, length = segments[i]
        t = 1 - (cumulative[i] - target) / length if length else 0
        points.append([round(lat1 + (lat2 - lat1) * t, 6), round(lon1 + (lon2 - lon1) * t, 6)])
    return points


def osrm_table(sources: list, destinations: list) -> list[list[float | None]] | None:
    """Minutes from each source to each destination, or None if OSRM fails."""
    coords = ";".join(f"{lon},{lat}" for lat, lon in sources + destinations)
    src = ";".join(str(i) for i in range(len(sources)))
    dst = ";".join(str(len(sources) + i) for i in range(len(destinations)))
    for attempt in range(3):
        try:
            r = httpx.get(f"{OSRM_URL}/table/v1/driving/{coords}?sources={src}&destinations={dst}"
                          "&annotations=duration", headers=HEADERS, timeout=30)
            r.raise_for_status()
            data = r.json()
            if data.get("code") == "Ok":
                return [[None if s is None else round(s / 60, 1) for s in row] for row in data["durations"]]
        except (httpx.HTTPError, ValueError):
            pass
        time.sleep(2 * (attempt + 1))
    return None


def fetch_travel_times(points, hospitals) -> dict:
    """Case -> hospital times and hospital -> hospital times (for transfers)."""
    hpts = [[h.lat, h.lon] for h in hospitals]
    case_times = []
    for i, p in enumerate(points):
        row = osrm_table([p], hpts)
        case_times.append(row[0] if row else None)
        print(f"  travel times for case {i + 1}/{len(points)}: {'osrm' if row else 'fallback'}")
        time.sleep(1)  # be polite to the free public server
    matrix = osrm_table(hpts, hpts)
    return {"hospital_ids": [h.id for h in hospitals], "points": points,
            "case_minutes": case_times, "hospital_matrix": matrix,
            "source": OSRM_URL, "fetched": datetime.now(timezone.utc).isoformat()}


def eta_dict(row, point, hospitals, ids) -> dict[int, Eta]:
    """OSRM minutes where available, the fallback estimate otherwise."""
    out = {}
    for h in hospitals:
        m = row[ids.index(h.id)] if row else None
        out[h.id] = Eta(m, "osrm") if m is not None else \
            Eta(round(fallback_minutes(point[0], point[1], h.lat, h.lon), 1), "fallback")
    return out


def transfer_minutes(times, a, b) -> tuple[float, str]:
    ids, m = times["hospital_ids"], times["hospital_matrix"]
    if m and m[ids.index(a.id)][ids.index(b.id)] is not None:
        return m[ids.index(a.id)][ids.index(b.id)], "osrm"
    return round(fallback_minutes(a.lat, a.lon, b.lat, b.lon), 1), "fallback"


# ====================================================== case generation
def generate_cases(points, rng: random.Random) -> list[dict]:
    labels = [m[0] for m in INJURY_MIX]
    weights = [m[2] for m in INJURY_MIX]
    by_label = {m[0]: m[1] for m in INJURY_MIX}
    cases = []
    for i, point in enumerate(points):
        label = rng.choices(labels, weights)[0]
        cases.append({"case": i + 1, "lat": point[0], "lon": point[1],
                      "injury": label, "assessment": dict(by_label[label])})
    return cases


# ================================================ simulated hospital replies
def draw_reply(hospital, needs_icu: bool, rng: random.Random, sent_at: float) -> tuple[str, float]:
    """('accept' | 'reject' | 'no_reply', time). Fewer beds -> less likely to accept."""
    if rng.random() < P_NO_REPLY:
        return "no_reply", math.inf
    beds = hospital.icu_beds_free if needs_icu else hospital.er_beds_free
    p_accept = P_ACCEPT_MIN + P_ACCEPT_RANGE * min(beds, 3) / 3
    kind = "accept" if rng.random() < p_accept else "reject"
    return kind, sent_at + rng.randint(*REPLY_DELAY_S)


def simulate_flow(ranked_ids, fallback_id, hospitals_by_id, needs_icu, rng, timers=None, fan_out=3):
    """Run the real AcceptanceFlow on a virtual clock (1 s steps)."""
    flow = AcceptanceFlow(ranked_ids=ranked_ids, timers=timers or Timers(90, 30),
                          fan_out=fan_out, fallback_hospital_id=fallback_id)
    flow.start(0.0)
    replies: dict[int, tuple[str, float]] = {}
    delivered: set[int] = set()
    t = 0
    while flow.status == WAITING and t < 3600:
        for r in flow.requests:
            if r.hospital_id not in replies:
                replies[r.hospital_id] = draw_reply(hospitals_by_id[r.hospital_id], needs_icu, rng, r.sent_at)
        for hid, (kind, at) in sorted(replies.items(), key=lambda kv: kv[1][1]):
            if hid not in delivered and kind != "no_reply" and at <= t:
                delivered.add(hid)
                flow.respond(hid, kind == "accept", float(t), None if kind == "accept" else "simulated")
        flow.tick(float(t))
        t += 1
    return flow, float(t - 1)


# ============================================================ the two arms
def suitable(h, must_have) -> bool:
    return not is_full(h) and not missing_requirements(h, must_have)


def use_bed(h, needs_icu: bool) -> None:
    if needs_icu and h.icu_beds_free > 0:
        h.icu_beds_free -= 1
    elif h.er_beds_free > 0:
        h.er_beds_free -= 1


def nearest_suitable_from(h_from, hospitals, must_have, times):
    options = [(transfer_minutes(times, h_from, h)[0], h) for h in hospitals
               if h.id != h_from.id and suitable(h, must_have)]
    return min(options, key=lambda o: o[0]) if options else (None, None)


def run_baseline(case, hospitals, etas, times, must_have, needs_icu) -> dict:
    by_id = {h.id: h for h in hospitals}
    dest = by_id[min(etas, key=lambda hid: etas[hid].minutes)]
    eta = etas[dest.id].minutes
    out = {"dest": dest.name, "dest_id": dest.id, "eta": eta}
    if suitable(dest, must_have):
        out.update(suitable=True, transfer=False, total=eta, final=dest.name)
        use_bed(dest, needs_icu)
    else:
        out["missing"] = "; ".join(missing_requirements(dest, must_have) or ["hospital full"])
        minutes, target = nearest_suitable_from(dest, hospitals, must_have, times)
        out.update(suitable=False, transfer=True,
                   total=None if target is None else round(eta + TRANSFER_DELAY_MIN + minutes, 1),
                   final=target.name if target else "none reachable")
        if target:
            use_bed(target, needs_icu)
    return out


def run_lifelink(case, hospitals, etas, times, rng, config=None) -> dict:
    by_id = {h.id: h for h in hospitals}
    result = rank_hospitals(case["assessment"], hospitals, etas, now=NOW, config=config)
    needs_icu = "icu_bed" in result.must_have
    with_er = [h for h in hospitals if h.er_beds_free > 0]
    fallback = min(with_er, key=lambda h: etas[h.id].minutes) if with_er else None
    ranked_ids = [r.hospital_id for r in result.ranked]

    flow, end_s = simulate_flow(ranked_ids, fallback.id if fallback else None, by_id, needs_icu, rng)
    out = {"mode": result.mode, "ranked": len(ranked_ids), "requests": len(flow.requests),
           "confirm_s": end_s, "status": flow.status,
           "top_id": ranked_ids[0] if ranked_ids else None,
           # position, score and breakdown of every ranked hospital, for the failure analysis
           "positions": {r.hospital_id: (i + 1, r.score, r.breakdown) for i, r in enumerate(result.ranked)},
           "request_states": {r.hospital_id: r.state for r in flow.requests}}
    if flow.status == CONFIRMED:
        dest = by_id[flow.confirmed_id]
        out["accepted_rank"] = next(r.rank for r in flow.requests if r.hospital_id == dest.id)
    elif flow.status == EXHAUSTED and fallback:
        dest = fallback
    else:
        out.update(dest=None, suitable=False, transfer=False, total=None, final="none")
        return out

    eta = etas[dest.id].minutes
    wait_min = end_s / 60   # conservative: the crew waits for confirmation before driving
    out.update(dest=dest.name, dest_id=dest.id, eta=eta, eta_method=etas[dest.id].method)
    if suitable(dest, result.must_have):
        out.update(suitable=True, transfer=False, total=round(wait_min + eta, 1), final=dest.name)
        use_bed(dest, needs_icu)
    else:
        out["missing"] = "; ".join(missing_requirements(dest, result.must_have) or ["hospital full"])
        minutes, target = nearest_suitable_from(dest, hospitals, result.must_have, times)
        out.update(suitable=False, transfer=True,
                   total=None if target is None else round(wait_min + eta + TRANSFER_DELAY_MIN + minutes, 1),
                   final=target.name if target else "none reachable")
        if target:
            use_bed(target, needs_icu)
    return out


# ===================================================== weight sensitivity
def shifted_weights(weights: dict, key: str, delta: float) -> dict | None:
    """Move one weight by delta; scale the others so the total stays 1."""
    new = weights[key] + delta
    if not 0 <= new <= 1:
        return None
    rest = 1 - weights[key]
    return {k: (new if k == key else v * (1 - new) / rest) for k, v in weights.items()}


def weight_sensitivity(cases, hospitals, all_etas) -> list[dict]:
    """How often the top-ranked hospital changes when each weight moves by +/-0.1.

    Uses the starting hospital state for every case, so only the weights differ.
    """
    base_cfg = config_loader.scoring()
    base_top = [rank_hospitals(c["assessment"], hospitals, e, now=NOW).ranked[:1] for c, e in zip(cases, all_etas)]
    rows = []
    choice = sum(1 for c, e in zip(cases, all_etas)
                 if len(rank_hospitals(c["assessment"], hospitals, e, now=NOW).ranked) >= 2)
    for key in base_cfg["weights"]:
        for delta in (-0.1, 0.1):
            w = shifted_weights(base_cfg["weights"], key, delta)
            cfg = {**base_cfg, "weights": w}
            changed = 0
            for c, e, top in zip(cases, all_etas, base_top):
                new_top = rank_hospitals(c["assessment"], hospitals, e, now=NOW, config=cfg).ranked[:1]
                if [r.hospital_id for r in new_top] != [r.hospital_id for r in top]:
                    changed += 1
            rows.append({"weight": key, "delta": delta, "cases_with_choice": choice,
                         "weights": ", ".join(f"{k} {v:.3f}" for k, v in w.items()),
                         "changed": changed, "pct": 100 * changed / len(cases)})
    return rows


# ================================================================ reports
def pct(n, d):
    return 100 * n / d if d else 0.0


def summarise(values):
    vals = sorted(v for v in values if v is not None)
    if not vals:
        return {"n": 0}
    p90 = vals[min(len(vals) - 1, math.ceil(0.9 * len(vals)) - 1)]
    return {"n": len(vals), "median": statistics.median(vals), "mean": statistics.mean(vals),
            "p90": p90, "max": vals[-1]}


STATE_WORDS = {"rejected": "rejected", "timed_out": "did not reply within 90 s",
               "stood_down": "had not replied when the 30 s wait ended", "pending": "had not replied"}


def failure_kind(row) -> str | None:
    """Sort failures so serious ones are not buried under sub-minute noise."""
    b, ll = row["baseline"], row["lifelink"]
    diff = None if b["total"] is None or ll["total"] is None else ll["total"] - b["total"]
    if diff is not None and diff > BAND_MIN:
        return "A. slower by more than 2 min"
    if ll["status"] == EXHAUSTED:
        return "B. nobody accepted"
    if ll.get("dest") and not ll["suitable"]:
        return "C. no capable hospital in time (both arms need a transfer)"
    if ll["confirm_s"] > 180:
        return "D. slow confirmation"
    if diff is not None and diff > 0:
        return "E. within 2 min (confirmation wait only)"
    return None


def failure_reasons(row) -> list[str]:
    """Plain-English reasons where LifeLink did worse or picked badly."""
    reasons = []
    b, ll = row["baseline"], row["lifelink"]
    states = ll.get("request_states", {})
    if ll["status"] == EXHAUSTED:
        asked = ll["requests"]
        reasons.append(f"nobody accepted ({asked} hospital{'s' if asked != 1 else ''} asked, "
                       f"{ll['confirm_s']:.0f} s); fell back to nearest ER {ll['dest']}"
                       + (" - the same hospital that had just refused or not replied" if asked == 1 else ""))
    if ll["mode"] == "stabilise_and_transfer":
        reasons.append("critical, and no capable hospital within 30 min: stabilise at the nearest ER, then transfer")
    elif ll["mode"] == "nearest_er_only":
        reasons.append("no capable hospital even within 1.5x the time limit: nearest ER only")
    if ll.get("dest") and not ll["suitable"]:
        reasons.append(f"LifeLink's destination lacks: {ll.get('missing')}")
    if b["total"] is not None and ll["total"] is not None and ll["total"] > b["total"]:
        extra = ll["total"] - b["total"]
        why = []
        if ll.get("dest_id") == b["dest_id"]:
            why.append("same first hospital as baseline")
        if ll["confirm_s"] > 0:
            why.append(f"waited {ll['confirm_s']:.0f} s for confirmation before driving")
        if ll.get("accepted_rank", 1) > 1:
            declined = [st for hid, st in states.items() if hid != ll.get("dest_id")
                        and ll["positions"].get(hid, (99,))[0] < ll["accepted_rank"]]
            why.append(f"higher-ranked hospitals did not accept ({'; '.join(sorted({STATE_WORDS[d] for d in declined}))}); "
                       f"went with rank {ll['accepted_rank']}")
        if b["suitable"] and ll.get("eta") is not None and ll["eta"] > b["eta"] and ll.get("dest_id") != b["dest_id"]:
            pos = ll["positions"].get(b["dest_id"])
            chosen = ll["positions"].get(ll.get("dest_id"))
            if pos and chosen and pos[0] < chosen[0]:
                why.append(f"nearest hospital {b['dest']} ({b['eta']:.0f} min) ranked #{pos[0]} but "
                           f"{STATE_WORDS.get(states.get(b['dest_id']), 'was not asked')}")
            elif pos and chosen:
                parts = [k for k in ("match", "resources", "freshness") if pos[2][k] < chosen[2][k]]
                why.append(f"nearest hospital {b['dest']} ({b['eta']:.0f} min) was suitable but ranked "
                           f"#{pos[0]} (score {pos[1]:.1f} vs {chosen[1]:.1f}): lower {', '.join(parts)} "
                           "outweighed the shorter drive")
            else:
                why.append(f"nearest hospital {b['dest']} ({b['eta']:.0f} min) was not in LifeLink's list "
                           "(its beds had already been used in this arm)")
        reasons.append(f"{extra:.1f} min slower: " + "; ".join(why))
    if ll["confirm_s"] > 180 and ll["status"] == CONFIRMED:
        reasons.append(f"slow confirmation: {ll['confirm_s'] / 60:.1f} min")
    return reasons


def write_csv(rows, path):
    fields = ["case", "lat", "lon", "injury", "severity",
              "baseline_dest", "baseline_eta_min", "baseline_suitable", "baseline_second_transfer",
              "baseline_total_min",
              "lifelink_mode", "lifelink_status", "lifelink_dest", "lifelink_eta_min", "lifelink_eta_method",
              "lifelink_requests", "lifelink_confirm_s", "lifelink_suitable", "lifelink_second_transfer",
              "lifelink_total_min", "simulated"]
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in rows:
            b, ll = r["baseline"], r["lifelink"]
            w.writerow({
                "case": r["case"], "lat": r["lat"], "lon": r["lon"], "injury": r["injury"],
                "severity": r["severity"],
                "baseline_dest": b["dest"], "baseline_eta_min": b["eta"], "baseline_suitable": b["suitable"],
                "baseline_second_transfer": b["transfer"], "baseline_total_min": b["total"],
                "lifelink_mode": ll["mode"], "lifelink_status": ll["status"], "lifelink_dest": ll.get("dest"),
                "lifelink_eta_min": ll.get("eta"), "lifelink_eta_method": ll.get("eta_method"),
                "lifelink_requests": ll["requests"], "lifelink_confirm_s": ll["confirm_s"],
                "lifelink_suitable": ll["suitable"], "lifelink_second_transfer": ll["transfer"],
                "lifelink_total_min": ll["total"], "simulated": True,
            })


# Two categorical slots from the validated reference palette (light mode).
LIFELINK_BLUE, BASELINE_ORANGE = "#257de0", "#f47230"
TEXT, MUTED, GRID = "#191919", "#666666", "#e6e6e6"


def _style(ax):
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)
    ax.tick_params(colors=MUTED, labelsize=9)
    ax.yaxis.label.set_color(MUTED)
    ax.xaxis.label.set_color(MUTED)


def make_charts(metrics, rows):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    # Chart 1: second transfers by severity (a destination that lacks a must-have
    # always means a second transfer here, so one measure covers both).
    fig, ax = plt.subplots(figsize=(7, 4), dpi=150)
    sev = [k for k in ("critical", "serious", "stable") if metrics["by_severity"][k]["n"]]
    labels = [f"{k}\n({metrics['by_severity'][k]['n']} cases)" for k in sev]
    base_vals = [pct(metrics["by_severity"][k]["b_transfers"], metrics["by_severity"][k]["n"]) for k in sev]
    ll_vals = [pct(metrics["by_severity"][k]["l_transfers"], metrics["by_severity"][k]["n"]) for k in sev]
    x = range(len(labels))
    width = 0.36
    b1 = ax.bar([i - width / 2 - 0.01 for i in x], base_vals, width, color=BASELINE_ORANGE,
                label="Baseline (nearest hospital)")
    b2 = ax.bar([i + width / 2 + 0.01 for i in x], ll_vals, width, color=LIFELINK_BLUE, label="LifeLink")
    for bars in (b1, b2):
        for bar in bars:
            ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 1, f"{bar.get_height():.0f}%",
                    ha="center", va="bottom", fontsize=10, color=TEXT)
    ax.set_xticks(list(x), labels, color=TEXT)
    ax.set_ylabel("% of cases needing a second transfer")
    ax.set_ylim(0, 110)
    ax.yaxis.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    _style(ax)
    ax.legend(frameon=False, fontsize=9, loc="upper right")
    ax.set_title(f"First hospital could not treat the patient ({metrics['n']} simulated cases)",
                 fontsize=11, color=TEXT, loc="left")
    fig.text(0.01, 0.01, "SIMULATED: synthetic crashes, simulated hospital capabilities and responses",
             fontsize=7, color=MUTED)
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.savefig(RESULTS / "chart_second_transfers.png")
    plt.close(fig)

    # Chart 2: each case's total minutes to a suitable hospital, baseline vs LifeLink.
    pairs = [(r["baseline"]["total"], r["lifelink"]["total"]) for r in rows
             if r["baseline"]["total"] is not None and r["lifelink"]["total"] is not None]
    fig, ax = plt.subplots(figsize=(6, 6), dpi=150)
    xs, ys = zip(*pairs)
    top = max(xs + ys) * 1.05
    ax.plot([0, top], [0, top], color=MUTED, linewidth=1, linestyle="--", zorder=1)
    ax.scatter(xs, ys, s=40, color=LIFELINK_BLUE, edgecolors="white", linewidths=1.5, zorder=2)
    slower = sum(1 for bx, ly in pairs if ly > bx + BAND_MIN)
    faster = sum(1 for bx, ly in pairs if ly < bx - BAND_MIN)
    near = len(pairs) - slower - faster
    ax.text(top * 0.04, top * 0.93, f"Above the line: LifeLink slower by > {BAND_MIN} min ({slower})",
            fontsize=9, color=TEXT)
    ax.text(top * 0.40, top * 0.09, f"Below the line: LifeLink faster by > {BAND_MIN} min ({faster})",
            fontsize=9, color=TEXT)
    ax.text(top * 0.40, top * 0.04, f"On the line (within {BAND_MIN} min): {near}", fontsize=9, color=MUTED)
    ax.set_xlim(0, top)
    ax.set_ylim(0, top)
    ax.set_xlabel("Baseline: minutes to a suitable hospital")
    ax.set_ylabel("LifeLink: minutes to a suitable hospital")
    ax.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    _style(ax)
    ax.set_title("Total time to a hospital that can treat the patient", fontsize=11, color=TEXT, loc="left")
    fig.text(0.01, 0.01, f"SIMULATED. Includes LifeLink confirmation wait and, for second transfers, "
             f"an assumed {TRANSFER_DELAY_MIN} min handover.", fontsize=7, color=MUTED)
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.savefig(RESULTS / "chart_time_to_suitable_hospital.png")
    plt.close(fig)


def fmt(v, digits=1):
    return "-" if v is None else f"{v:.{digits}f}"


def write_markdown(metrics, rows, sensitivity, eta_methods, path):
    b, ll = metrics["baseline"], metrics["lifelink"]
    bt, lt = b["total"], ll["total"]
    conf = ll["confirm"]
    failures = [(r, failure_reasons(r)) for r in rows]
    failures = [(r, f) for r, f in failures if f and failure_kind(r)]
    failures.sort(key=lambda rf: (failure_kind(rf[0]), rf[0]["case"]))
    kinds = {}
    for r, _ in failures:
        kinds[failure_kind(r)] = kinds.get(failure_kind(r), 0) + 1
    severity_counts = {s: sum(1 for r in rows if r["severity"] == s) for s in ("critical", "serious", "stable")}
    injury_counts = {}
    for r in rows:
        injury_counts[r["injury"]] = injury_counts.get(r["injury"], 0) + 1

    lines = [
        "# LifeLink evaluation results",
        "",
        "> **Everything on this page is SIMULATED.** Crash locations are random points on real",
        "> Dehradun main roads (OpenStreetMap), but injuries, hospital capabilities and hospital",
        "> responses are simulated. These numbers describe how the algorithm behaves under the",
        "> assumptions below. They are **not** evidence about real patients or real hospitals,",
        "> and hospital names are used only as map locations.",
        "",
        f"Generated by `python scripts/evaluate.py` on {metrics['generated']}. Do not edit by hand.",
        "",
        "## Conditions",
        "",
        "| Setting | Value |",
        "|---|---|",
        f"| Cases | {metrics['n']} synthetic crashes, random seed {SEED} |",
        f"| Locations | sampled by length along trunk and primary roads in Dehradun district (OSM) |",
        f"| Hospitals | {metrics['hospitals']} real OSM locations with simulated capabilities |",
        f"| Severity mix | " + ", ".join(f"{k} {v}" for k, v in severity_counts.items()) + " |",
        f"| Injury mix (assumed) | " + ", ".join(f"{k} {v}" for k, v in injury_counts.items()) + " |",
        f"| Travel times | OSRM public server (no live traffic): {eta_methods.get('osrm', 0)} case-hospital times; "
        f"fallback estimate: {eta_methods.get('fallback', 0)} |",
        f"| Hospital replies (assumed) | {P_NO_REPLY:.0%} never reply; others reply in "
        f"{REPLY_DELAY_S[0]}-{REPLY_DELAY_S[1]} s; accept chance 0.25 + 0.65 x min(beds, 3) / 3 |",
        "| Timers | real time (DEMO_SPEED = 1): 90 s reply timeout, 30 s wait for a higher-ranked reply |",
        f"| Second transfer (assumed) | {TRANSFER_DELAY_MIN} min handover, then road time to the nearest "
        "suitable hospital |",
        "| LifeLink departure (conservative) | the crew waits for confirmation before driving |",
        "| Bed use | each arm has its own copy of the hospitals; every delivered patient uses one bed |",
        "",
        "## Main results",
        "",
        "| Measure | Baseline (nearest hospital) | LifeLink |",
        "|---|---|---|",
        f"| Destination lacked a must-have (or was full) | {b['missing']} ({b['missing_pct']:.0f}%) | "
        f"{ll['missing']} ({ll['missing_pct']:.0f}%) |",
        f"| Second transfers needed (same as the row above by definition) | {b['transfers']} "
        f"({b['transfer_pct']:.0f}%) | {ll['transfers']} ({ll['transfer_pct']:.0f}%) |",
        f"| Minutes to a suitable hospital: median | {fmt(bt.get('median'))} | {fmt(lt.get('median'))} |",
        f"| Minutes to a suitable hospital: mean | {fmt(bt.get('mean'))} | {fmt(lt.get('mean'))} |",
        f"| Minutes to a suitable hospital: 90th percentile | {fmt(bt.get('p90'))} | {fmt(lt.get('p90'))} |",
        f"| Minutes to a suitable hospital: worst | {fmt(bt.get('max'))} | {fmt(lt.get('max'))} |",
        f"| Cases with no suitable hospital reachable | {b['unreachable']} | {ll['unreachable']} |",
        f"| Time to a confirmed destination: median | n/a (hospital not warned) | {fmt(conf.get('median'), 0)} s |",
        f"| Time to a confirmed destination: 90th percentile | n/a | {fmt(conf.get('p90'), 0)} s |",
        f"| Time to a confirmed destination: worst | n/a | {fmt(conf.get('max'), 0)} s |",
        f"| Hospital warned before arrival | 0% | {ll['warned_pct']:.0f}% |",
        f"| Nobody accepted (sent to nearest ER) | n/a | {ll['exhausted']} |",
        f"| LifeLink vs baseline: faster by > {BAND_MIN} min / within {BAND_MIN} min / slower by > {BAND_MIN} min "
        f"| | {metrics['faster']} / {metrics['same']} / {metrics['slower']} |",
        f"| LifeLink slower by any amount (strict) | | {metrics['strict_slower']} |",
        "",
        "### By severity",
        "",
        "| Severity | Cases | Second transfers: baseline | Second transfers: LifeLink | "
        "Median minutes: baseline | Median minutes: LifeLink |",
        "|---|---|---|---|---|---|",
        *[f"| {sev} | {v['n']} | {v['b_transfers']} | {v['l_transfers']} | {fmt(v['b_median'])} | "
          f"{fmt(v['l_median'])} |" for sev, v in metrics["by_severity"].items()],
        "",
        "![Second transfers by severity](chart_second_transfers.png)",
        "",
        "![Time to a suitable hospital](chart_time_to_suitable_hospital.png)",
        "",
        "## Weight sensitivity",
        "",
        "Each weight is moved by +/-0.1 and the other three are rescaled so the total stays 1.",
        "The table shows how often the top-ranked hospital changes (starting hospital state,",
        "no simulated replies, so only the weights differ).",
        "",
        f"Only {sensitivity[0]['cases_with_choice']} of {metrics['n']} cases had two or more ranked hospitals; in the",
        "others there was nothing for the weights to choose between. Low numbers here mean the",
        "top choice usually wins by a clear margin, not that the weights are \"right\".",
        "",
        "| Weight | Change | Weights used | Top choice changed |",
        "|---|---|---|---|",
    ]
    for s in sensitivity:
        lines.append(f"| {s['weight']} | {s['delta']:+.1f} | {s['weights']} | "
                     f"{s['changed']} of {metrics['n']} ({s['pct']:.0f}%) |")
    lines += [
        "",
        "## Where LifeLink fails or does worse",
        "",
        f"{len(failures)} of {metrics['n']} cases are listed: every case where LifeLink was slower than",
        "the baseline by any amount, sent the patient somewhere that lacks a must-have, ended with nobody",
        "accepting, or took over 3 minutes to confirm. They are grouped by kind, most serious first:",
        "",
        *[f"- {k}: {v}" for k, v in sorted(kinds.items())],
        "",
        "| Kind | Case | Injury | Severity | Baseline | LifeLink | Why |",
        "|---|---|---|---|---|---|---|",
    ]
    for r, reasons in failures:
        b_, l_ = r["baseline"], r["lifelink"]
        lines.append(f"| {failure_kind(r)[0]} | {r['case']} | {r['injury']} | {r['severity']} | {b_['dest']}, "
                     f"{fmt(b_['total'])} min | {l_.get('dest')}, {fmt(l_['total'])} min | "
                     + "<br>".join(reasons) + " |")
    lines += [
        "",
        "### Patterns in the failures",
        "",
    ]
    lines += failure_patterns(rows, failures)
    lines += [
        "",
        "## What these results cannot tell you",
        "",
        "- Hospital capabilities and replies are simulated, so real acceptance rates could be very different.",
        "- The injury mix is assumed, not taken from Dehradun crash data.",
        "- OSRM's public server has no live traffic; real travel times will often be longer.",
        "- Waiting for confirmation before driving is a conservative choice; a crew could start towards",
        "  the top-ranked hospital while waiting.",
        "- The triage rules have not been reviewed by a doctor.",
        "",
        "## Reproduce",
        "",
        "```bash",
        "python scripts/evaluate.py            # uses cached road points and travel times in data/",
        "python scripts/evaluate.py --refresh  # re-fetches them from OSM and OSRM",
        "```",
        "",
        "Per-case details: [results.csv](results.csv).",
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def failure_patterns(rows, failures) -> list[str]:
    """Count the kinds of failure, so the README can summarise them honestly."""
    def count(pred):
        return sum(1 for r in rows if pred(r))
    b_ok = lambda r: r["baseline"]["total"] is not None and r["lifelink"]["total"] is not None  # noqa: E731
    return [
        f"- **Freshness and beds can outweigh distance.** In "
        f"{count(lambda r: b_ok(r) and r['lifelink']['total'] > r['baseline']['total'] + BAND_MIN and r['baseline']['suitable'])}"
        " cases the nearest hospital could treat the patient but LifeLink chose one farther away, often",
        "  because the nearer one's status was 1-6 h old or it had fewer free beds. For stable and serious",
        "  patients the 60-90 min time limits make a few extra minutes cost very little in the T score.",
        f"- **Only one hospital is asked in stabilise mode.** In "
        f"{count(lambda r: r['lifelink']['status'] == EXHAUSTED and r['lifelink']['requests'] == 1)} cases",
        "  that single nearest ER refused or did not reply, and the 'nobody accepted' fallback then sent the",
        "  patient to the same hospital. (A real ER would normally still stabilise a critical patient.)",
        f"- **Remote crashes stay hard.** {count(lambda r: r['lifelink']['mode'] in ('stabilise_and_transfer', 'nearest_er_only'))}"
        " cases (mostly on the Chakrata and Tiuni roads) had no capable hospital within the time limit.",
        "  LifeLink then does no better than the baseline, except that the coordinator is alerted.",
        f"- **Confirmation wait.** Waiting before driving made LifeLink slower by up to 2 min in "
        f"{count(lambda r: b_ok(r) and 0 < r['lifelink']['total'] - r['baseline']['total'] <= BAND_MIN)} cases.",
    ]


# =================================================================== main
def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--refresh", action="store_true", help="re-fetch road points and travel times")
    args = parser.parse_args()

    rng = random.Random(SEED)
    hospitals = load_hospitals()

    if args.refresh or not ROADS_FILE.exists():
        print("fetching main-road points from OpenStreetMap ...")
        points = fetch_road_points(N_CASES, random.Random(SEED))
        ROADS_FILE.write_text(json.dumps({"seed": SEED, "points": points}, indent=1), encoding="utf-8")
    points = json.loads(ROADS_FILE.read_text(encoding="utf-8"))["points"]

    if args.refresh or not TIMES_FILE.exists():
        print("fetching travel times from OSRM ...")
        TIMES_FILE.write_text(json.dumps(fetch_travel_times(points, hospitals)), encoding="utf-8")
    times = json.loads(TIMES_FILE.read_text(encoding="utf-8"))
    assert times["points"] == points, "travel-time cache does not match the road points; run with --refresh"

    cases = generate_cases(points, rng)
    all_etas = [eta_dict(row, p, hospitals, times["hospital_ids"])
                for row, p in zip(times["case_minutes"], points)]
    eta_methods = {}
    for e in all_etas:
        for v in e.values():
            eta_methods[v.method] = eta_methods.get(v.method, 0) + 1

    # Each arm gets its own copy of the hospitals, so beds are used up separately.
    base_state, ll_state = copy.deepcopy(hospitals), copy.deepcopy(hospitals)
    rows = []
    for case, etas in zip(cases, all_etas):
        t = triage(case["assessment"])
        needs_icu = "icu_bed" in t.must_have
        baseline = run_baseline(case, base_state, etas, times, t.must_have, needs_icu)
        lifelink = run_lifelink(case, ll_state, etas, times, random.Random(SEED * 1000 + case["case"]))
        rows.append({**case, "severity": t.severity, "baseline": baseline, "lifelink": lifelink})

    n = len(rows)
    def arm_metrics(key):
        arm = [r[key] for r in rows]
        missing = sum(1 for a in arm if a.get("dest") is not None and not a["suitable"])
        transfers = sum(1 for a in arm if a["transfer"])
        return {"missing": missing, "missing_pct": pct(missing, n),
                "transfers": transfers, "transfer_pct": pct(transfers, n),
                "total": summarise([a["total"] for a in arm]),
                "unreachable": sum(1 for a in arm if a["total"] is None)}

    metrics = {"n": n, "hospitals": len(hospitals), "generated": datetime.now().strftime("%Y-%m-%d"),
               "baseline": arm_metrics("baseline"), "lifelink": arm_metrics("lifelink")}
    ll_arm = [r["lifelink"] for r in rows]
    metrics["lifelink"]["confirm"] = summarise([a["confirm_s"] for a in ll_arm if a["status"] == CONFIRMED])
    metrics["lifelink"]["exhausted"] = sum(1 for a in ll_arm if a["status"] == EXHAUSTED)
    metrics["lifelink"]["warned_pct"] = pct(sum(1 for a in ll_arm if a["status"] == CONFIRMED), n)
    both = [(r["baseline"]["total"], r["lifelink"]["total"]) for r in rows
            if r["baseline"]["total"] is not None and r["lifelink"]["total"] is not None]
    # Within +/-2 min counts as "about the same": a confirmation wait of under
    # 2 min, on the same route, should not count as a real loss or win.
    metrics["faster"] = sum(1 for b_, l_ in both if l_ < b_ - BAND_MIN)
    metrics["same"] = sum(1 for b_, l_ in both if abs(l_ - b_) <= BAND_MIN)
    metrics["slower"] = sum(1 for b_, l_ in both if l_ > b_ + BAND_MIN)
    metrics["strict_slower"] = sum(1 for b_, l_ in both if l_ > b_)
    metrics["by_severity"] = {}
    for sev in ("critical", "serious", "stable"):
        sub = [r for r in rows if r["severity"] == sev]
        metrics["by_severity"][sev] = {
            "n": len(sub),
            "b_transfers": sum(1 for r in sub if r["baseline"]["transfer"]),
            "l_transfers": sum(1 for r in sub if r["lifelink"]["transfer"]),
            "b_median": summarise([r["baseline"]["total"] for r in sub]).get("median"),
            "l_median": summarise([r["lifelink"]["total"] for r in sub]).get("median"),
        }

    print("weight sensitivity ...")
    sensitivity = weight_sensitivity(cases, hospitals, all_etas)

    RESULTS.mkdir(exist_ok=True)
    write_csv(rows, RESULTS / "results.csv")
    make_charts(metrics, rows)
    write_markdown(metrics, rows, sensitivity, eta_methods, RESULTS / "RESULTS.md")

    b, ll = metrics["baseline"], metrics["lifelink"]
    print(f"\n{n} simulated cases")
    print(f"  lacked a must-have: baseline {b['missing']} ({b['missing_pct']:.0f}%), "
          f"LifeLink {ll['missing']} ({ll['missing_pct']:.0f}%)")
    print(f"  second transfers:   baseline {b['transfers']}, LifeLink {ll['transfers']}")
    print(f"  median minutes to suitable hospital: baseline {fmt(b['total'].get('median'))}, "
          f"LifeLink {fmt(ll['total'].get('median'))}")
    print(f"  median time to confirmed destination: {fmt(ll['confirm'].get('median'), 0)} s")
    print(f"  LifeLink faster / within {BAND_MIN} min / slower: "
          f"{metrics['faster']}/{metrics['same']}/{metrics['slower']} (strictly slower: {metrics['strict_slower']})")
    print("wrote results/results.csv, results/RESULTS.md and 2 charts")
    return 0


if __name__ == "__main__":
    sys.exit(main())
