# Court allocation at the Rec: rules tested, conclusions, and rationale

All numbers: simulated Fall demand at 1.5x observed checkouts, 200 simulated weeks, same arrivals fed to every rule.
"vs FCFS" differences are paired by week, with 95% confidence intervals. The objective, stated up front, is to **maximise
people's ability to play at all, and the useful use of courts** (utilization). Satisfaction with a specific court is
explicitly *not* an objective.

## 1. The mechanisms

| Rule | What it is |
|---|---|
| **FCFS** (today) | Free-for-all. Each group takes its favourite free court on arrival and keeps it as long as it likes. Basketball: Main 1, then Main 2, then Back court. Badminton/pickleball: middle sections first, main courts only. A waiting group leaves after 30 min. |
| **ZONE** | A fixed zoning rule. Basketball is sent to the Back court first, then Main 2, then Main 1, leaving main-court nets space. Pickleball may use the Back court. |
| **SMART** | A planner places each group on the feasible placement that keeps the most playable options open (value = 2 x free full courts + free end sections + free main sections). A full court is treated as an indivisible bundle (Budish), and the planner, not the first arrival's favourite (Zou, Gujar, Parkes), picks the court. |
| **+LIMIT** | A 90-minute stay cap, enforced **only when someone is waiting** for the sections that group occupies. |

Both central rules also know the volleyball booking schedule and keep walk-ups off the court about to be booked.
The recommended rule is **SMART+LIMIT**.

## 2. What is wrong with the current mechanism (and what the simulation shows)

The Rec runs arrival-priority serial dictatorship without money: the earliest arrival takes its favourite resource and nobody can
reallocate it. That causes three problems.

1. **Early arrivals impose externalities.** Basketball on a main court blocks the nets that only main courts can host, and a
   free-for-all fragments courts so full-court bundles become unavailable. Evidence: under FCFS **badminton groups are
   turned away 29% of the time and pickleball 24%, against 3.4% for basketball**.
2. **Holding is unlimited.** Long stays crowd out people who wait. All 6 main sections are busy for 53% of 5-9pm.
3. **Scheduled use is not coordinated with walk-ups.** Volleyball bookings bump 5.1% of walk-up sessions, mid-game, with no warning.

Not captured by the model: cartels and confrontations. Hoarding enters only through real session lengths in the data
(sessions over 4 h are trimmed), so the problem is probably **understated**.

## 3. What SMART+LIMIT improves (vs FCFS)

| Outcome | FCFS | SMART+LIMIT | Change |
|---|---|---|---|
| Walk-up groups that get to play | 91.2% | 93.9% | **+2.7 pp** (+/-0.2) |
| Players turned away per day | 26.4 | 19.7 | **-25%** |
| Mean wait incl. walk-aways (min) | 4.28 | 3.33 | **-0.95** (+/-0.09) |
| Badminton / pickleball / basketball rejection | 28.9 / 24.4 / 3.4% | 19.9 / 8.0 / 2.6% | **all three improve** |
| Rejection, groups of 6+ | 16.9% | 13.9% | improves |
| Sessions bumped by volleyball bookings | 5.1% | 3.0% | -2.1 pp |
| Player-hours served per day | 281.8 | 285.1 | +3.3 (+/-0.8), +1.2% |

Because rejection falls for every sport and every group-size bucket, the gain is not a transfer between sports.

## 4. What is sacrificed

1. **Some play time for long stayers.** About 4.8 sessions a day (roughly 7% of walk-up sessions) are cut at 90 min, losing about 44 min of
   planned play each. Planned play lost rises from 312 to 440 min/day. The cost falls on people who have already had at least 90 minutes
   while others wait, not on a sport.
2. **Choice of court.** Groups no longer take their favourite court; basketball is steered toward the Back court.
3. **Raw court occupancy.** Section utilization is flat to slightly lower (44.8% to 44.3%, -0.6 pp +/-0.1), because the extra people served
   are partly offset by sessions ending earlier. The efficiency gain is in people served, not courts occupied.
4. **Not modelled:** staffing cost, and compliance or manipulation (e.g. claiming a larger group to get a full court,
   ignoring the time limit). Users report only sport and group size, which is observable, so strategic room is small, but enforcement is not free.

## 5. Why the trade-off is worth it

- On the stated objective (playing at all) the new rule is better on every dimension measured and no sport or size group loses.
- The sacrifice is concentrated, bounded (90 min is already longer than the median session of about 60-85 min) and only triggered when a
  waiting group could use the court. The benefit is spread over the people who would otherwise be turned away.
- The time-limit setting is a dial. At 60 min, 96.4% are served but 16.8% of sessions are cut short; at 120 min, 92.5% are served and 6.7% are cut short.
  90 min is used as a middle point (an arbitrary choice; the Rec can reset the dial).

## 6. What did not work, and what drives the result

The project proposal expected **placement** to matter most. The simulation shows otherwise at realistic demand:

- **ZONE and SMART alone do not raise the share served** (-0.2 pp). ZONE alone raises basketball rejection (3.4% to 4.4%) and rejection of
  6+ groups (16.9% to 20.0%) by steering large groups to the Back court.
  At observed (1x) demand they do help badminton and pickleball (pickleball 12.5% to 3.5%), but not at 1.5x.
- **The time limit drives access** (+3.0 pp for FCFS+LIMIT alone).
- **Placement still earns its place** by making enforcement cheaper. SMART+LIMIT serves almost as many people as FCFS+LIMIT (93.9% vs 94.2%) with:
  - 37% fewer bumps (3.0% vs 4.8%),
  - fewer sessions cut short (9.7% vs 11.4%),
  - more player-hours (+3.3 vs +0.1),
  - 6 pp less peak main-court congestion (45% vs 51% of 5-9pm with all main sections busy).

**Bottom line:** the central rule should be adopted as a *package*. The limit buys access; the placement rule reduces the collateral damage of buying it.

## 7. Caveats

- Arrival level is a judgment (1.5x multiplier, checked against first-hand experience of the real Rec). Gains are similar in size from 1x to 3x demand.
- Basketball, pickleball and volleyball group sizes are assumed. No observed outcome (waits, turn-aways) exists to validate against.
- Compliance and strategic behaviour are assumed away; satisfaction is not measured.
