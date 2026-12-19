# LifeLink: 2-minute demo script

Timing: **20 s problem → 70 s working product → 30 s impact.** Rehearse the 70 s section at least 3 times, because hospital requests time out in 18 s at `DEMO_SPEED=5`.

## Before recording (5 minutes)

1. Reset the data and start the app with slower timers, which are easier to click through live:

   ```powershell
   python scripts/load_db.py
   $env:DEMO_SPEED=5; python scripts/dev.py
   ```

   (bash: `python scripts/load_db.py && DEMO_SPEED=5 python scripts/dev.py`)

2. Open 3 browser windows side by side:
   - **Left, phone-sized:** http://localhost:5173/ambulance. In Chrome DevTools, use device mode at 375 px wide. If a previous case is showing, tap **New patient**.
   - **Top right:** http://localhost:5173/hospital/57 (Kailash Hospital, the expected #1 for the scenario below)
   - **Bottom right:** http://localhost:5173/map (coordinator)
3. Check that every window shows the green **live** badge.
4. Do one full dry run, then run `python scripts/load_db.py` again, restart `dev.py`, and tap **New patient**.

> The #1 hospital depends on live OSRM times. If the first request goes somewhere other than Kailash, switch the hospital window's dropdown to the hospital shown as **#1** on the ambulance screen. Do this during the dry run, not on camera.

## 0:00–0:20: The problem (20 s)

*Show: the coordinator map with all hospital pins.*

> "When an ambulance picks up a crash victim, the rule is: drive to the nearest hospital. But the nearest hospital often can't treat the injury. There's no CT scanner, no neurosurgeon, or no ICU bed. So the patient is moved again, losing time when it matters most. And the hospital gets no warning before the patient arrives."

*(If you want a national statistic here, take it from the latest Ministry of Road Transport and Highways "Road Accidents in India" report and cite it on the slide. Don't use a number you can't source.)*

## 0:20–1:30: The working product (70 s)

| Time | Do | Say |
|---|---|---|
| 0:20 | **Ambulance:** tap **No / confused**, **Head injury**, then **ISBT (NH-307)** | "The crew answers with big buttons, no typing: unconscious, head injury, here's where we are." |
| 0:28 | Tap **Find hospital**. Point at "Assessment took … s". | "Under 30 seconds." |
| 0:32 | Point at the 3 pending requests on the ambulance and the coordinator panel. | "LifeLink worked out that this patient needs CT, a neurosurgeon and an ICU bed. It dropped every hospital without them, ranked the rest, and asked the top 3 *at the same time*." |
| 0:42 | **Hospital window:** show the incoming request with its countdown, then click **Accept**. | "The emergency desk sees the injuries and the ETA, and accepts with one click." |
| 0:48 | **Ambulance:** the green "Go to" card and the blue road route appear. The other requests show "stood down". | "The crew gets the destination and the road route, and the other hospitals are told to stand down." |
| 0:55 | **Hospital window:** point at the pre-arrival alert counting down. | "The hospital now has a countdown to prepare: CT and neurosurgeon ready." |
| 1:00 | **Ambulance:** open **Why this hospital?** | "Every choice is explainable: the score breakdown and plain-English reasons. No black box." |
| 1:08 | **Coordinator:** click **Demo: mark … full** on the case card. | "Now the hospital fills up before we arrive." |
| 1:12 | **Hospital window:** switch the dropdown to the new #1 shown in the coordinator card, then **Accept**. | "LifeLink re-ranks from the ambulance's current position and asks again." |
| 1:20 | **Ambulance:** tap **Approve new destination**. | "The crew approves the new destination with one tap, and the route updates." |

## 1:30–2:00: Impact (30 s)

*Show: `results/chart_second_transfers.png`, then the "Where it fails" list in the README.*

> "We tested it on 60 simulated crashes along Dehradun's real main roads, against 'drive to the nearest hospital'. Second transfers fell from 77% to 40%. The median time to a hospital that can actually treat the patient fell from 70 to 39 minutes. And the hospital was warned in advance in 85% of cases.
>
> We also list where it fails: remote mountain roads, where no capable hospital is close, and stable patients, where it sometimes prefers a fresher status over a closer hospital.
>
> Hospital data is simulated and the rules still need a doctor's review. Next, we want to pilot it with real hospital status data."

Every number above is from `results/RESULTS.md`. If you re-run the evaluation, update the numbers here too.
