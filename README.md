# LifeLink

**Get every crash victim to a hospital that can actually treat them, and warn that hospital before they arrive.**

Hackathon proof of concept for the theme **Emergency Care that Saves Crash Victims**, modelled on Dehradun district, Uttarakhand.

> Hospital locations are real (OpenStreetMap). Hospital capabilities, beds and responses are **simulated**.
> The triage rules are a draft that has **not been reviewed by a doctor**. **Not for clinical use.**

---

## 1. Theme and problem

**Theme:** Emergency Care that Saves Crash Victims.

When an ambulance picks up a road-crash patient, the usual rule is to drive to the nearest hospital. Two things often go wrong:

1. **The nearest hospital may not be able to treat the injury.** A small hospital may have no CT scanner, no neurosurgeon on duty, no blood bank or no free ICU bed. The patient then has to be moved a second time, losing time when it matters most.
2. **The hospital gets no warning.** The emergency team learns about the patient only when the ambulance arrives, so nothing is prepared.

## 2. Solution overview

LifeLink matches each patient to a hospital that has what their injuries need, gets that hospital to accept before arrival, and keeps everyone updated live.

| User | What they do in LifeLink |
|---|---|
| **Ambulance crew** (phone) | Tap a quick assessment (under 30 s, big buttons, no typing). See which hospitals are being asked, the confirmed destination, the road route and the ETA. Approve a new destination with one tap if the first one fills up. |
| **Hospital emergency desk** | See incoming requests with injuries, severity and ETA, then accept or reject (with a reason). Keep beds and specialists up to date. Get a pre-arrival alert with a countdown. |
| **Coordinator** | See every hospital on a map, coloured by availability, with stale data marked. Follow active cases and get alerts when no hospital accepts or a destination fills up. |

What makes it different from "nearest hospital":

- **Explainable, rule-based matching.** No machine learning. Every recommendation comes with its score breakdown and plain-English reasons, such as "excluded: no CT scanner" or "ranked 1st: 13 min away (osrm), 12 ICU beds free".
- **Hospitals are asked at the same time.** The top 3 are asked at once instead of being phoned one by one.
- **It handles failure.** Timeouts, refusals, full hospitals and remote crashes each have an explicit fallback and alert the coordinator.

Crash detection is out of scope: LifeLink starts when the crew opens the app.

## 3. How it works

### Architecture

```mermaid
flowchart LR
    subgraph Browser["React app (Vite + Leaflet)"]
        A["Ambulance<br/>/ambulance"]
        H["Hospital desk<br/>/hospital/:id"]
        C["Coordinator map<br/>/map"]
    end
    subgraph API["FastAPI backend"]
        E["Engine<br/>triage → filter → score → rank"]
        M["Acceptance state machine<br/>(pure, time passed in)"]
        T["Timer loop<br/>every 0.5 s, ÷ DEMO_SPEED"]
        R["Routing<br/>OSRM + fallback + cache"]
        W["WebSocket broadcast"]
    end
    DB[("SQLite via SQLAlchemy<br/>hospitals, cases,<br/>requests, event log")]
    OSRM[("OSRM public server")]
    YAML[["config/*.yaml<br/>triage rules, weights, timers"]]

    A -- "POST /cases" --> E
    E --> R --> OSRM
    E --> M
    T --> M
    H -- "accept / reject" --> M
    M --> DB
    M --> W
    W -- live updates --> A & H & C
    YAML --> E
```

| Folder | What is in it |
|---|---|
| `backend/app/engine/` | `triage.py`, `filtering.py`, `scoring.py`, `ranking.py`: the matching algorithm, as pure functions |
| `backend/app/acceptance/` | `machine.py` (state machine), `service.py` (database + WebSocket glue), `runner.py` (timers) |
| `backend/app/routing/` | `osrm.py` (road times and routes), `eta.py` (fallback estimate) |
| `config/` | `triage_rules.yaml` and `scoring.yaml`: change rules and weights here, not in code |
| `frontend/src/pages/` | `Ambulance.jsx`, `Hospital.jsx`, `CoordinatorMap.jsx` |
| `scripts/` | data fetch and seed, `evaluate.py`, `dev.py` |

### The algorithm

1. **Triage.** The crew's yes/no answers are matched against the rules below. If several rules match, every must-have from every matched rule is required, and the highest severity wins.
2. **Filter.** Hospitals that are full (no free ER or ICU bed) or lack a must-have are excluded, with a reason.
3. **Time limit.** Only hospitals within the severity's limit count: critical 30 min, serious 60 min, stable 90 min.
4. **Score** the rest:

   ```
   S(H) = 0.40·M + 0.25·R + 0.20·T + 0.15·F            (each part 0–100)
   M = share of "preferred" facilities present × 100
   R = min(free ICU beds if ICU is a must-have, else free ER beds, 3) / 3 × 100
   T = 100 × (1 − ETA / severity time limit)
   F = 100 if status updated < 1 h ago, 70 if < 3 h, 40 if < 6 h, else 0
   ```

   Ties go to hospitals in the cashless scheme (empanelled), then to the shorter ETA. Whether a hospital will accept is **not** part of the score; it's a yes/no check after ranking.
5. **Fallbacks when nothing fits in time.**
   - Critical patient: go to the nearest ER to stabilise, and flag a transfer to the best capable hospital.
   - Other patients: take the best hospital within 1.5 × the limit and alert the coordinator.

Road times come from one OSRM "table" request per case. If OSRM is down or slow, LifeLink uses straight-line distance × 1.4 at 40 km/h. Every ETA on screen says which method produced it.

### Triage rules (`config/triage_rules.yaml`, draft awaiting doctor review)

| Assessment | Severity | Must have (filter) | Preferred (scored) |
|---|---|---|---|
| Unconscious or confused + head injury | Critical | ER bed, CT, neurosurgeon on duty, ICU bed | Blood bank |
| Heavy bleeding that won't stop | Critical | Emergency surgery, blood bank | ICU bed |
| Chest injury + difficulty breathing | Critical | Emergency surgery, ICU bed | CT |
| Suspected spine or neck injury | Serious | CT, orthopaedics or neurosurgery | ICU bed |
| Limb fracture, conscious and stable | Serious | X-ray, orthopaedics | Operation theatre |
| Minor cuts and bruises, fully alert | Stable | ER bed | none |
| *Fallback:* unconscious, no other rule matched | Critical | ER bed, ICU bed | CT, emergency surgery |
| *Fallback:* nothing matched | Serious | ER bed | CT |

The 2 fallback rows were added by the team to cover gaps in the table, such as an unconscious patient with no head injury. They alert the coordinator every time they are used.

### Acceptance flow

```mermaid
stateDiagram-v2
    [*] --> Waiting: ask the top 3 at once
    Waiting --> Confirmed: best-ranked hospital still in play accepts
    Waiting --> Waiting: a lower-ranked hospital accepts → wait up to 30 s for a higher-ranked reply
    Waiting --> Waiting: no reply in 90 s, or all 3 refuse → ask the next 3 and alert the coordinator
    Waiting --> Exhausted: nobody left → nearest ER for stabilisation
    Confirmed --> Arrived: ETA reached
    Confirmed --> Reallocating: destination marks itself full
    Reallocating --> AwaitingCrew: a new hospital accepts (re-ranked from the ambulance's position)
    AwaitingCrew --> Confirmed: crew taps "Approve"
```

- Each request is `pending`, `accepted`, `rejected`, `timed_out` or `stood_down`.
- Once a destination is confirmed, every other open request is stood down.
- Every state change is written to a timestamped event log (`GET /cases/{id}/events`).
- The state machine never reads the clock; it is given the current time on every call. So tests can jump 90 s ahead instantly, and the evaluation runs the same code on a virtual clock.
- `DEMO_SPEED` divides every timer. For example, `DEMO_SPEED=10` turns 90 s into 9 s.

## 4. Setup and run

You need Python 3.11+ and Node.js 20.19+ or 22.12+ (Vite 8 requires it). Docker is optional.

### Option A: Docker (one command)

```bash
docker compose up --build
```

Then open http://localhost:5173. The database is created and seeded automatically on first start.

### Option B: without Docker

```bash
# 1. Python environment
python -m venv .venv
.venv\Scripts\activate              # Windows
# source .venv/bin/activate         # macOS / Linux
pip install -r backend/requirements.txt

# 2. Frontend packages
npm --prefix frontend install

# 3. Run both servers with one command
python scripts/dev.py               # or: make dev
```

- Frontend: http://localhost:5173 (the role dropdown switches between Ambulance, Hospital desk and Coordinator map)
- API: http://localhost:8000/health, with interactive docs at http://localhost:8000/docs

### Settings (environment variables)

| Variable | Default | What it does |
|---|---|---|
| `DEMO_SPEED` | `10` with `dev.py` and Docker, `1` otherwise | Divides every timer. `5` is easier to click through live. |
| `OSRM_ENABLED` | `1` | Set `0` to use only the fallback ETA (e.g. on bad Wi-Fi). |
| `OSRM_URL` | `https://router.project-osrm.org` | Point at your own OSRM server. |
| `DATABASE_URL` | SQLite file `lifelink.db` in the repo root | Any SQLAlchemy URL; PostgreSQL also needs a driver such as `psycopg`. |

In PowerShell set one like `$env:DEMO_SPEED=5`; in bash, `DEMO_SPEED=5 python scripts/dev.py`.

### Data

The data files are committed, so a fresh clone works offline. These steps are only needed to refresh or reset it:

```bash
python scripts/fetch_hospitals.py   # re-fetch hospital locations from OpenStreetMap
python scripts/seed_hospitals.py    # regenerate simulated capabilities (seed 42)
python scripts/load_db.py           # reset the database to the seed (clears demo changes)
```

### Evaluation and tests

```bash
python scripts/evaluate.py          # writes results/results.csv, RESULTS.md and charts
python scripts/evaluate.py --refresh   # also re-fetch road points and OSRM travel times

cd backend
python -m pytest -q                 # 89 tests, no network needed
```

## 5. Data and components

### Data

| Data | Source | Real or simulated |
|---|---|---|
| Hospital names and locations (74) | OpenStreetMap via the Overpass API, `amenity=hospital` in Dehradun district | **Real.** Eye, dental, IVF and similar specialist clinics, blood banks, mapping errors and duplicates are removed by a documented list in `fetch_hospitals.py`. |
| Beds, CT, specialists, blood bank, etc. | `scripts/seed_hospitals.py`, fixed seed 42, tiered by hospital size | **Simulated.** Every record carries `"simulated": true`, and the UI says so. |
| Hospital accept / reject behaviour | Evaluation only | **Simulated.** |
| Road travel times and routes | OSRM public demo server (OSM road network) | Real road network, **no live traffic** |
| Crash locations (evaluation) | Random points along Dehradun trunk/primary roads from OSM | **Synthetic** |
| Patients | None stored | Temporary IDs only (e.g. `P-7F3A9C`); no real patient data |

Map data © OpenStreetMap contributors, available under the [Open Database License (ODbL)](https://www.openstreetmap.org/copyright). Map tiles come from tile.openstreetmap.org, and routing from the OSRM project's demo server. Both are free community services with usage policies, suitable for a demo but not for production traffic.

### Libraries and licences

| Library | Version | Licence | Used for |
|---|---|---|---|
| FastAPI | 0.115 | MIT | REST API and WebSockets |
| Uvicorn | 0.32 | BSD-3-Clause | ASGI server |
| SQLAlchemy | 2.0 | MIT | Database (SQLite, swappable for PostgreSQL) |
| Pydantic | 2.x | MIT | Request validation |
| PyYAML | 6.0 | MIT | Config files |
| HTTPX | 0.27 | BSD-3-Clause | OSRM and Overpass requests |
| pytest | 8.3 | MIT | Tests |
| Matplotlib | 3.x | Matplotlib License (PSF-based) | Evaluation charts |
| React / React DOM | 19 | MIT | UI |
| React Router | 7 | MIT | The 3 routes |
| Leaflet | 1.9 | BSD-2-Clause | Maps |
| React Leaflet | 5.0 | Hippocratic License 2.1 | React bindings for Leaflet (an "ethical use" licence, not OSI open source; fine for this student project, but check it before any other use) |
| Vite + @vitejs/plugin-react | 8 / 6 | MIT | Frontend build and dev server |

## 6. Results

All numbers come from `python scripts/evaluate.py`, copied from [`results/RESULTS.md`](results/RESULTS.md). That file also has the full conditions, the weight-sensitivity table and every failure case.

**Conditions.**
- **Cases:** 60 synthetic crashes, seed 42, on real Dehradun main roads: 34 critical, 20 serious, 6 stable.
- **Hospitals:** 74, with simulated capabilities. Road times come from OSRM (all 4,440 case-to-hospital times).
- **Assumed reply model:** 15% of hospitals never reply, and the chance of accepting falls as beds run out.
- **Assumed second-transfer delay:** a 30 min handover before any second transfer.
- **Conservative timing:** the LifeLink crew waits for confirmation before driving.
- **Baseline:** drive to the nearest hospital by road.

| Measure | Baseline (nearest hospital) | LifeLink |
|---|---|---|
| First hospital lacked a must-have → second transfer | 46 of 60 (77%) | 24 of 60 (40%) |
| Median minutes to a hospital that can treat the patient | 69.9 | 39.0 |
| 90th percentile minutes | 156.3 | 156.7 |
| Hospital warned before arrival | 0% | 85% |
| Time to a confirmed destination (median / worst) | n/a | 41 s / 152 s |
| Faster by > 2 min / within 2 min / slower by > 2 min | | 23 / 26 / 11 |

| Severity | Second transfers: baseline → LifeLink | Median minutes: baseline → LifeLink |
|---|---|---|
| Critical (34) | 31 → 17 | 61.1 → 47.6 |
| Serious (20) | 14 → 7 | 110.8 → 76.5 |
| Stable (6) | 1 → 0 | 7.3 → 12.6 (worse) |

![Second transfers by severity](results/chart_second_transfers.png)

### Where it fails

- **Freshness and free beds can outweigh distance (10 cases).** A suitable hospital a few minutes away can lose to one 10–30 min away because its status is a few hours old or it has fewer free beds. With 60–90 min limits for serious and stable patients, extra minutes cost little in the T score. This is why stable patients are slower with LifeLink (median 12.6 vs 7.3 min).
- **Only 1 hospital is asked in stabilise mode (9 cases).** If that nearest ER refuses or doesn't reply, the "nobody accepted" fallback sends the patient to the same hospital. Asking the nearest 2–3 ERs would fix this.
- **Remote crashes stay hard (22 cases).** On the Chakrata and Tiuni roads, no capable hospital is within the time limit. LifeLink then does no better than the baseline, apart from alerting the coordinator, which is why the 90th percentile doesn't improve.
- **Waiting for confirmation (26 cases within 2 min).** The crew waits up to about 2.5 min before driving. Starting towards the top-ranked hospital while waiting would remove most of this.
- **Weight sensitivity is low but limited.** Moving any weight by ±0.1 changes the top choice in at most 2 of 60 cases (3%), but only 32 cases had more than 1 hospital to choose from.

**Tests:** 89 pytest tests pass. They cover every triage row and combinations, filtering, each score part, the time-limit fallbacks, the acceptance state machine (accept, reject, timeout, late higher-ranked accept, everyone refuses, reallocation), the OSRM client and its fallback (using a fake server), the API, and the evaluation helpers.

## 7. Demo and pitch links

- Demo video (2 min): **[Google Drive link – to be added]**
- Pitch deck: **[Google Drive link – to be added]**
- Demo script: [`docs/demo_script.md`](docs/demo_script.md)

## 8. Team

| Name | Role |
|---|---|
| **[Name 1]** | Triage and matching |
| **[Name 2]** | Backend |
| **[Name 3]** | Dashboards |
| **[Name 4]** | Maps and testing |

---

## Limitations

- **The triage rules have not been reviewed by a doctor.** They are a draft, including the 2 fallback rules the team added.
- **Hospital capabilities are simulated.** Beds, CT, specialists, blood banks and acceptance behaviour are generated, not real. Hospital names are used only as map locations.
- **Public OSRM has no live traffic,** and its demo server is rate-limited. Real travel times will often be longer.
- **The ambulance position is estimated** along the route for reallocation; there is no live GPS.
- **Open cases close on restart.** Active acceptance flows are kept in memory, so restarting the server closes open cases.
- **Not for clinical use.**
