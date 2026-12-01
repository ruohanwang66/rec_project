# Discretionary choices (for the presentation)

Every assumption that is *ours*, not the data's. "Where" says which file/parameter to change.
Source: **team** = observation or judgment of the project team (familiar with the real Rec), **model** = modelling choice made while building the simulation, open to revision.

## A. Data & demand

| # | Choice | Source | Where |
|---|--------|--------|-------|
| A1 | Equipment checkout time = proxy for a group's arrival. Misses people who bring their own gear, so demand is **understated**; also checkout precedes court entry slightly. | team | – |
| A2 | Sports modelled: basketball (MIBB balls), badminton (net/racquet/birdies), indoor pickleball, volleyball. **Pickleball counts NET checkouts only** and **volleyball counts net/crank checkouts only** (balls may be for outdoor / non-conflicting courts; pickleball is rarely seen in the courts). Ignored: ping-pong, pool, squash, racquetball, outdoor pickleball pads, MOBB, soccer. Result: pickleball ≈ 0.75 arrivals/day, volleyball ≈ 1.1/day. | team | `rec_data.RULES` |
| A3 | Pickleball is a **toggle** (it is rare). | team | `--no-pickle` |
| A4 | Badminton group = checkouts within **5 min** of each other. Other sports: only same-customer checkouts within 5 min merged. | team | `GAP_MIN`, `rec_data.cluster_groups` |
| A5 | Cleaned durations keep **10 min ≤ duration ≤ 240 min**. Shorter = group found no court and left; longer = item passed between groups / late return. These checkouts **still count as arrivals**, only their duration is dropped. | team (cut-offs: model) | `LO`, `HI` |
| A6 | Play duration drawn from the empirical cleaned pool of the **same sport and arrival period** (before 12 / 12-5pm / after 5pm; falls back to the sport pool if a cell has < 25 obs). Added after validation showed real durations depend on hour (e.g. basketball ~45 min in the morning vs ~70 after 5pm; volleyball ~50 at midday vs ~125 in the evening). Toggle off with `Config.duration_by_time`. | team (method: validation) | `Demand.dur_period` |
| A7 | Badminton players: ≥ racquets (min 2), ≥ 4 if ≥ 2 nets borrowed, ≥ 4 if > 2 birdies, rounded up to even, max 12. Mean ≈ 2.8. | team | `rec_data.estimate_badminton` |
| A8 | Badminton sections requested = nets borrowed (1-3). Groups that borrowed **no net** (new players who don't know how nets work and just find a court) are treated as separate groups requesting 1 section, not as joiners of existing groups. | team | same |
| A9 | Basketball group size is **simulated** (not observable): P(1..10) = .12 .36 .16 .14 .10 .04 .03 .02 .01 .02 → mostly 1–5, rare 10. Mean ≈ 3.3. | team (numbers: model) | `Config.bb_sizes` |
| A10 | Pickleball size {2: .50, 4: .45, 6: .05}; volleyball size {6, 8, 10, 12} equally likely (size does not change courts needed, only reporting). | model | `Config.pickle_sizes`, `vb_sizes` |
| A11 | **Fall** term is the default demand: fewer anomalous days and lower variability (within-weekday CV 0.24 vs 0.26). Spring available as `--term spring`. | team (criterion) | `Config.term` |
| A12 | Anomalous day = arrivals < 40% of that weekday's median within the term → removed (Fall: 9/7 Labor Day, 10/24; Spring: 5 days incl. spring break). | model | `Config.anomaly_ratio` |
| A13 | A simulated week = for each weekday, **resample one whole observed day** of that weekday (keeps day-to-day variability and within-day clustering). Only ~7–9 clean Fall days per weekday. | team (method: proposal) | `Demand.week` |
| A14 | **Demand multiplier on walk-up sports = 1.5 by default** (extra arrivals are copies of observed ones, ±15 min jitter; volleyball bookings are never scaled). Reason: equipment data misses players with own gear and players joining games. Data-driven lower bound = 1.26 (matches simulated basketball groups in progress to real balls out at 4-7pm); true value likely higher since one ball serves several players. Results are always shown for 1x-3x. **Sanity check:** at 1.5x the baseline has all 6 main sections busy ~53% of 5-9pm; a team member familiar with the Rec judged this "about right" against experience. | team (decision to scale) / model (value) | `Config.demand_scale`, `--scales` |

## B. Physical model

| # | Choice | Source | Where |
|---|--------|--------|-------|
| B1 | Space = 8 unit sections: Main 1 (L, M, R thirds), Main 2 (L, M, R), Back court (2 halves). | team (diagram) | `rec_sim` header |
| B2 | Basketball **half court = one end section** (hoops at the ends); **full court = all sections of a court**. A middle badminton section therefore does not block half-court basketball at the ends, which is why "middle > sides". | team / model | `END_SECS` |
| B3 | Badminton/pickleball take 1 section per net on main courts. Pickleball may also use the back court (centralized policies only, toggle). | team | `Policy`, `--no-pickle-backcourt` |
| B3b | **Volleyball is scheduled, not a walk-up**: each volleyball checkout is a booking that takes a whole main court at that time (Main 2 first, else Main 1; dropped if both already host volleyball). Bookings are never rejected, delayed or cut short; any walk-ups on the court are **bumped** (session ends early). Volleyball is excluded from walk-up rejection/wait metrics but counts toward utilization and player-hours. | team (scheduled) / model (court choice, bumping) | `Config.vb_court`, `reserve()` |
| B4 | Back court holds basketball only (soccer ignored). Both main courts have poles for nets. | team | – |
| B5 | Full-court basketball needs **10 players** (`full_n`). Groups ≥ 10 ask for a full court directly. | model | `Config.full_n` |
| B6 | Small basketball groups **join an existing half-court game** if total ≤ 10; reaching 10 upgrades the game to full court if the rest of the court is free (otherwise stays half). Join rule and no mid-game un-merging are simplifications. | team (behaviour) / model (rule) | `join_half`, `--no-join` |
| B7 | Court hours: day simulated 0:00–24:00, utilization measured 6:00–24:00; everyone is cleared at midnight; days are independent. | model | `OPEN_MIN` |
| B8 | Utilization = occupied section-minutes / available section-minutes (a section counts equally, so the 2-section back court ≈ 2/8 of capacity). | model | `run_experiment` |
| B9 | **Hoarding / cartels** are not modelled explicitly: groups leave when their (empirical, outlier-trimmed) duration ends. Hoarding only enters via the real durations in the data. | model | – |

## C. Behaviour & policies

| # | Choice | Source | Where |
|---|--------|--------|-------|
| C1 | Waiting groups leave after **30 min** (parameter). People either get a court within 30 min or walk away (= "rejected"). | team | `Config.patience` |
| C2 | Waiting queue is served first-come-first-served **with skipping** (a blocked big group doesn't block a small one behind it). | model | `serve_queue` |
| C3 | **FCFS baseline**: basketball half court prefers M1 ends → M2 ends → back court; full court M1 → M2 → back. Badminton/pickleball: M1 middle, M2 middle, then sides (M1 then M2); main courts only. Volleyball: M1 → M2. | team | `make_policies` |
| C4 | **ZONE**: static rule, basketball goes to back court first, then M2, then M1 (net-sport order unchanged). Pickleball may use back court. | model | `make_policies` |
| C5 | **SMART**: dynamic least-blocking placement: among feasible placements choose the one that leaves the highest "option value" = 2×(free full courts) + free end sections + free main sections (ties → ZONE order). Inspired by Budish-style bundle feasibility (complete playable court bundles). | model | `Config.w_*` |
| C6 | **+LIMIT**: when anyone is waiting for sections a group holds, groups are asked to leave after **90 min** (only if it frees something a waiter can use). | model | `Config.limit_min`, `--limit` |
| C6b | Central policies (ZONE, SMART, +LIMIT variants) know the volleyball schedule and keep walk-ups off the court about to be booked for `block_ahead` = 60 min before the booking; FCFS does not and gets bumped more. | model | `Config.block_ahead` |
| C7 | Satisfaction is **not** modelled (priority is utilization and being able to play at all). Incentives (manipulation) are not modelled: groups are assumed to comply with assigned courts. | team | – |
| C8 | Same arrivals, durations and group sizes are fed to every policy within a replication (paired comparison); 200 simulated weeks. | model | `run_experiment` |

## D. Known limitations to state openly

- **Demand is lower-bounded** (A1): baseline looks less congested than real life; see the demand sweep (fig5).
- **Volleyball** was initially modelled as walk-ups and appeared to be rejected 60-80% of the time; it is now modelled as scheduled, and that earlier result is dropped.
- ZONE slightly **raises basketball rejection** (≈ 1% → 2%) while helping nets: a distributional trade-off.
- Group size for non-badminton sports is assumed (A9/A10); results should be shown to be robust to it.
- Only ~8 clean Fall days per weekday; resampling cannot create demand patterns not seen.
- Not validated against an observed baseline outcome (e.g. wait times or turn-aways) because none exists in the checkout data.

## E. Validation findings (`rec_validation.ipynb`, figures in `out/validation/`)

- **By construction:** arrival counts, hourly profile, day-to-day variability and inter-arrival gaps match the fall data (all within ~3%). This confirms the pipeline is bug-free; it is *not* independent evidence of realism because the simulator resamples those days.
- **Assumption that failed, then fixed:** independent duration draws erased the time-of-day pattern and understated evening congestion (A6 above).
- **Remaining gap:** simulated basketball groups in progress are ~20% below real basketballs checked out at the 5-6pm peak (6.5 vs 8.5). Likely causes: (i) trimming >4h sessions (those are real occupancy, possibly passed between groups) and (ii) multi-ball groups. Direction: the simulator is **slightly optimistic about congestion**, so policy gains are, if anything, conservative.
- **Out-of-sample (Fall model vs Spring reality):** hourly profile correlation 0.93; total daily arrivals 7.6% above spring; sport mix differs (spring badminton 7.0/day vs fall 10.1, volleyball 2.5 vs 3.9, pickleball 8.4 vs 6.4). Spring has fewer evening arrivals after ~7pm. Demand is therefore **semester-specific**, not fixed.
- **Robustness:** the policy ranking (SMART+LIMIT > FCFS+LIMIT > ZONE ~ SMART > FCFS on share served and wait) is the same under spring demand (`--term spring`) and under 1.5x/2x/3x demand.
- **Not validatable from this data:** group sizes for basketball, pickleball and volleyball (assumed), and any observed outcome (waits, turn-aways).

- Arrival *level* for walk-ups is a judgment (multiplier, see A14). Court-walk-away undercount is judged a minor concern by the team, since people pass the checkout desk before seeing whether courts are busy.

## F. Animation (`rec_animate.py`)

- The demo day is the **median** of 40 simulated Thursdays (ranked by walk-aways + bumps avoided by the right-hand policy), not the most favourable one (`--pick best` exists but should be disclosed if used). On this pool the central rule does better on 85% of days, by ~4 fewer walk-aways/bumps on average; on the median day the gap is small (84 vs 86 played), so the video is honest about how modest the per-day effect is.
- Both panels get identical arrivals, durations and group sizes. Demand = 1.5x observed checkouts.
- The 6 pm lull on the demo day is real, not a bug: arrivals dip at ~6 pm in the data (likely dinner), see the hourly profile.
- Poster still = busiest moment of the clip (occupied sections + 2 x people waiting).
