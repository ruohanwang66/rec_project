"""Discrete-event simulation of court allocation at the Rice Rec Center.

Courts are modelled as 8 unit sections:
    0,1,2  Main court 1: left, middle, right third
    3,4,5  Main court 2: left, middle, right third
    6,7    Back court:   the two halves (hoop ends)
A request occupies a set of sections:
    badminton / pickleball  nets(1-3) single sections   (main courts; pickleball may also use the back court)
    basketball half court   one END section (0,2,3,5,6,7)
    basketball full court   all sections of one court   ({0,1,2},{3,4,5},{6,7})
    volleyball              all three sections of a main court
Every assumption lives in `Config` and is listed in DECISIONS.md.

    python rec_sim.py --reps 200                 # numbers + figures in ./out
    python rec_sim.py --reps 50 --term spring --no-pickle
"""
import argparse
import heapq
import itertools
import os
from dataclasses import dataclass, field, replace

import numpy as np
import pandas as pd

N_SEC = 8
MAIN1, MAIN2, BACK = (0, 1, 2), (3, 4, 5), (6, 7)
COURTS = [MAIN1, MAIN2, BACK]
END_SECS = [0, 2, 3, 5, 6, 7]
SEC_NAMES = ["M1-L", "M1-M", "M1-R", "M2-L", "M2-M", "M2-R", "Back-A", "Back-B"]
DAY_MIN, OPEN_MIN = 1440, 360          # sim day is 0:00-24:00, utilization measured 6:00-24:00
OPEN_SPAN = DAY_MIN - OPEN_MIN
SPORTS = ["basketball", "badminton", "pickleball", "volleyball"]


# ----------------------------------------------------------------------------- config
@dataclass
class Config:
    term: str = "fall"               # 'fall' | 'spring' | 'both'  (fall = steadier data)
    anomaly_ratio: float = 0.4       # drop days with < ratio x weekday median arrivals
    duration_by_time: bool = True    # draw durations from the same sport AND arrival period (real durations vary by hour)
    demand_scale: float = 1.5        # multiplier on WALK-UP sports (basketball, badminton, pickleball): the equipment
                                     # data misses players with own gear / joiners. 1.0 = observed checkouts only.
    vb_court: int = 1                # scheduled volleyball reserves this main court first (0 = Main 1, 1 = Main 2)
    block_ahead: float = 60.0        # central policies keep walk-ups off the volleyball court this long before a booking
    patience: float = 30.0           # minutes a group will wait for a court before leaving
    limit_min: float = 90.0          # max stay when others are waiting (LIMIT policies)
    full_n: int = 10                 # players needed for a full-court basketball game
    join_half: bool = True           # small basketball groups join an existing half-court game
    pickle_on: bool = True           # include pickleball arrivals at all
    pickle_backcourt: bool = True    # centralized policies may send pickleball to the back court
    # group-size distributions where size is not observed in the data
    bb_sizes: dict = field(default_factory=lambda: {1: .12, 2: .36, 3: .16, 4: .14, 5: .10,
                                                    6: .04, 7: .03, 8: .02, 9: .01, 10: .02})
    pickle_sizes: dict = field(default_factory=lambda: {2: .50, 4: .45, 6: .05})
    vb_sizes: dict = field(default_factory=lambda: {6: .25, 8: .25, 10: .25, 12: .25})
    # score weights for the SMART placement rule (value of keeping options open)
    w_full: float = 2.0
    w_half: float = 1.0
    w_net: float = 1.0


@dataclass
class Policy:
    name: str
    bb_half: list      # ordered single end-sections
    bb_full: list      # ordered tuples
    net: list          # ordered main sections for badminton / pickleball
    vb: list           # ordered tuples
    smart: bool = False        # choose the least-blocking feasible placement
    limit: bool = False        # enforce max stay when others are waiting
    central: bool = False      # centrally directed (may use pickleball backcourt)


def make_policies():
    fcfs = dict(bb_half=[0, 2, 3, 5, 6, 7], bb_full=[MAIN1, MAIN2, BACK],
                net=[1, 4, 0, 2, 3, 5], vb=[MAIN1, MAIN2])
    zone = dict(bb_half=[6, 7, 3, 5, 0, 2], bb_full=[BACK, MAIN2, MAIN1],
                net=[1, 4, 0, 2, 3, 5], vb=[MAIN1, MAIN2], central=True)
    return {
        "FCFS": Policy("FCFS", **fcfs),
        "ZONE": Policy("ZONE", **zone),
        "SMART": Policy("SMART", **zone, smart=True),
        "FCFS+LIMIT": Policy("FCFS+LIMIT", **fcfs, limit=True),
        "SMART+LIMIT": Policy("SMART+LIMIT", **zone, smart=True, limit=True),
    }


# ----------------------------------------------------------------------------- demand
class Demand:
    """Empirical arrival process: resample whole observed days of the same weekday."""

    def __init__(self, cfg, csv="arrivals_clean.csv"):
        import rec_data as R
        need = {"players", "sections", "term", "date", "dur_ok"}
        if os.path.exists(csv) and need <= set(pd.read_csv(csv, nrows=1).columns):
            arr = pd.read_csv(csv, parse_dates=["t_arrive", "date"])
        else:
            arr = R.build_arrivals(R.tag_sports(R.load_all()))
            arr.to_csv(csv, index=False)
        if cfg.term != "both":
            arr = arr[arr.term == cfg.term]
        bad = set(R.anomalous_days(arr, cfg.anomaly_ratio)) if "term" in arr else set()
        self.dropped_days = sorted(str(d.date()) for d in bad)
        arr = arr[~arr.date.isin(bad)]
        if not cfg.pickle_on:
            arr = arr[arr.sport != "pickleball"]
        arr = arr.assign(minute=arr.hour * 60)
        self.arr = arr                      # the real (cleaned) arrivals this demand model resamples
        self.days = {wd: [g for _, g in d.groupby("date")]
                     for wd, d in arr.groupby(arr.date.dt.dayofweek)}
        self.dur = {s: arr[(arr.sport == s) & arr.dur_ok].dur_min.to_numpy() for s in SPORTS}
        # arrival-period-specific duration pools (before 12 / 12-5pm / after 5pm); fall back to the pooled
        # sport distribution when a cell has < 25 observations
        self.period_edges = [12 * 60, 17 * 60]
        self.dur_period = {}
        ok = arr[arr.dur_ok]
        for sp in SPORTS:
            for b in range(3):
                x = ok[(ok.sport == sp) & (np.digitize(ok.minute, self.period_edges) == b)].dur_min.to_numpy()
                self.dur_period[sp, b] = x if len(x) >= 25 else self.dur[sp]
        self.n_days = {wd: len(v) for wd, v in self.days.items()}
        self.cfg = cfg

    def _size(self, rng, pmf):
        return int(rng.choice(list(pmf), p=list(pmf.values())))

    def week(self, rng):
        """One simulated week: list (Mon..Sun) of request lists."""
        cfg, out = self.cfg, []
        for wd in range(7):
            pool = self.days[wd]
            day = pool[rng.integers(len(pool))]
            reqs = []
            rows = []
            for a in day.itertuples():          # scale walk-up demand: copies of each arrival, extras jittered +-15 min
                sc = 1.0 if a.sport == "volleyball" else cfg.demand_scale     # volleyball = fixed schedule
                k, frac = int(sc), sc % 1
                for c in range(k + (rng.random() < frac)):
                    rows.append((a, a.minute if c == 0 else float(np.clip(a.minute + rng.uniform(-15, 15), 0, DAY_MIN - 1))))
            for i, (a, minute) in enumerate(rows):
                sp = a.sport
                pool = self.dur_period[sp, int(np.digitize(minute, self.period_edges))] if cfg.duration_by_time else self.dur[sp]
                dur = float(rng.choice(pool))
                nsec = 1
                if sp == "basketball":
                    size = self._size(rng, cfg.bb_sizes)
                    kind = "bb_full" if size >= cfg.full_n else "bb_half"
                elif sp == "badminton":
                    size, nsec, kind = int(a.players), int(a.sections), "net"
                elif sp == "pickleball":
                    size, kind = self._size(rng, cfg.pickle_sizes), "net"
                else:
                    size, kind = self._size(rng, cfg.vb_sizes), "vb"
                reqs.append(Req(i, minute, sp, kind, size, nsec, dur))
            reqs.sort(key=lambda r: r.t)
            out.append(reqs)
        return out


class Req:
    def __init__(self, rid, t, sport, kind, size, nsec, dur):
        self.rid, self.t, self.sport, self.kind = rid, t, sport, kind
        self.size, self.nsec, self.dur = size, nsec, dur
        self.state = "new"          # new -> waiting -> playing -> done | rejected
        self.start = self.end = None
        self.game = None
        self.joined = self.evicted = self.bumped = False


# ----------------------------------------------------------------------------- one day
def run_day(reqs, pol, cfg):
    """Simulate one day. Returns (records, section_intervals)."""
    occ = [None] * N_SEC                 # game id in each section
    since = [0.0] * N_SEC
    games, queue, intervals, heap = {}, [], [], []
    seq, gid_c = itertools.count(), itertools.count()
    DEPART, RESERVE, LIMIT, PATIENCE, ARRIVE, CLOSE = range(6)
    resv = [r for r in reqs if r.sport == "volleyball"]        # scheduled bookings (known in advance)

    def push(t, typ, r=None):
        heapq.heappush(heap, (t, typ, next(seq), r))

    def occupy(g, secs, t):
        for s in secs:
            occ[s], since[s] = g["id"], t
        g["secs"] = list(g["secs"]) + [s for s in secs if s not in g["secs"]]

    def free_section(s, t):
        g = games[occ[s]]
        intervals.append((s, since[s], t, g["sport"], g["id"]))
        occ[s] = None

    def score(extra):
        busy = {s for s in range(N_SEC) if occ[s] is not None} | set(extra)
        full = sum(all(s not in busy for s in c) for c in COURTS)
        half = sum(s not in busy for s in END_SECS)
        net = sum(s not in busy for s in range(6))
        return cfg.w_full * full + cfg.w_half * half + cfg.w_net * net

    def free_all(opt):
        return all(occ[s] is None for s in opt)

    def blocked(t):
        """Central policies know the volleyball schedule and keep walk-ups off the court about to be booked."""
        if pol.central and cfg.block_ahead > 0 and any(v.state == "new" and 0 <= v.t - t <= cfg.block_ahead for v in resv):
            return set(COURTS[cfg.vb_court])
        return set()

    def candidates(r, t):
        bl = blocked(t)
        if r.kind == "bb_half":
            return [(s,) for s in pol.bb_half if occ[s] is None and s not in bl]
        if r.kind == "bb_full":
            return [o for o in pol.bb_full if free_all(o) and not bl & set(o)]
        pref = list(pol.net)
        if r.sport == "pickleball" and pol.central and cfg.pickle_backcourt:
            pref += [6, 7]
        free = [s for s in pref if occ[s] is None and s not in bl]
        if len(free) < r.nsec:
            return []
        return list(itertools.combinations(free, r.nsec)) if pol.smart else [tuple(free[:r.nsec])]

    def allowed(r):
        if r.kind == "bb_half":
            return set(pol.bb_half)
        if r.kind == "bb_full":
            return {s for o in pol.bb_full for s in o}
        return set(pol.net) | ({6, 7} if r.sport == "pickleball" and pol.central and cfg.pickle_backcourt else set())

    def start_play(r, g, t):
        r.state, r.start, r.game, r.end = "playing", t, g, t + r.dur
        g["members"].add(r)
        g["players"] += r.size
        push(min(r.end, DAY_MIN), DEPART, r)
        if pol.limit:
            push(t + cfg.limit_min, LIMIT, r)

    def try_upgrade(g, t):
        court = next(c for c in COURTS if g["secs"][0] in c)
        rest = [s for s in court if s not in g["secs"]]
        if g["players"] >= cfg.full_n and rest and free_all(rest):
            occupy(g, rest, t)

    def place(r, t):
        if r.kind == "bb_half" and cfg.join_half:
            cands = [g for g in games.values() if g["sport"] == "basketball" and len(g["secs"]) == 1
                     and g["players"] + r.size <= cfg.full_n]
            if cands:
                g = max(cands, key=lambda g: g["players"])
                r.joined = True
                start_play(r, g, t)
                try_upgrade(g, t)
                return True
        opts = candidates(r, t)
        if not opts:
            return False
        opt = max(opts, key=score) if pol.smart else opts[0]      # max() keeps the first of ties
        g = {"id": next(gid_c), "sport": r.sport, "secs": [], "members": set(), "players": 0}
        games[g["id"]] = g
        occupy(g, opt, t)
        start_play(r, g, t)
        return True

    def serve_queue(t):
        for r in list(queue):
            if place(r, t):
                queue.remove(r)

    def leave(r, t, evicted=False):
        g = r.game
        r.state, r.end, r.evicted = "done", t, evicted
        g["members"].discard(r)
        g["players"] -= r.size
        if not g["members"]:
            for s in g["secs"]:
                free_section(s, t)
            del games[g["id"]]

    def reserve(r, t):
        """Scheduled volleyball: take a whole main court at its booked time, bumping any walk-ups on it."""
        for ci in (cfg.vb_court, 1 - cfg.vb_court):
            c = COURTS[ci]
            if any(occ[s] is not None and games[occ[s]]["sport"] == "volleyball" for s in c):
                continue
            for g in {games[occ[s]]["id"]: games[occ[s]] for s in c if occ[s] is not None}.values():
                for m in list(g["members"]):
                    m.bumped = True
                    leave(m, t, evicted=True)
            g = {"id": next(gid_c), "sport": "volleyball", "secs": [], "members": {r}, "players": r.size}
            games[g["id"]] = g
            occupy(g, c, t)
            r.state, r.start, r.game, r.end = "playing", t, g, t + r.dur
            push(min(r.end, DAY_MIN), DEPART, r)
            return
        r.state = "dropped"                                  # both main courts already hosting volleyball

    def enforce_limit(t):
        if not queue:
            return
        wanted = set().union(*(allowed(r) for r in queue))
        for g in list(games.values()):
            if g["sport"] == "volleyball":
                continue                                     # bookings are never cut short
            over = [m for m in g["members"] if m.start + cfg.limit_min <= t]
            if over and len(over) == len(g["members"]) and wanted & set(g["secs"]):
                for m in over:
                    leave(m, t, evicted=True)
        serve_queue(t)

    for r in reqs:
        push(r.t, RESERVE if r.sport == "volleyball" else ARRIVE, r)
    push(DAY_MIN, CLOSE)
    while heap:
        t, typ, _, r = heapq.heappop(heap)
        if typ == ARRIVE:
            if place(r, t):
                pass
            else:
                r.state = "waiting"
                queue.append(r)
                push(t + cfg.patience, PATIENCE, r)
                if pol.limit:
                    enforce_limit(t)
        elif typ == RESERVE:
            reserve(r, t)
        elif typ == DEPART:
            if r.state == "playing":
                leave(r, t)
                serve_queue(t)
        elif typ == LIMIT:
            if r.state == "playing":
                enforce_limit(t)
        elif typ == PATIENCE:
            if r.state == "waiting":
                queue.remove(r)
                r.state, r.end = "rejected", t
        elif typ == CLOSE:
            for r in list(queue):
                queue.remove(r)
                r.state, r.end = "rejected", t
            for g in list(games.values()):
                for m in list(g["members"]):
                    leave(m, t)
    rows = [dict(sport=r.sport, kind=r.kind, size=r.size, hour=r.t / 60,
                 outcome=("played" if r.start is not None else "dropped" if r.state == "dropped" else "rejected"),
                 wait=(r.start - r.t) if r.start is not None else cfg.patience,
                 dur_plan=r.dur, dur_act=(r.end - r.start) if r.start is not None else 0.0,
                 evicted=r.evicted, bumped=r.bumped, joined=r.joined,
                 t=r.t, t_start=r.start, t_end=r.end, gid=(r.game["id"] if r.game else None), nsec=r.nsec) for r in reqs]
    return rows, intervals


# ----------------------------------------------------------------------------- experiment
def hourly_util(intervals):
    h = np.zeros(24)
    for s, a, b, *_ in intervals:
        a, b = max(a, OPEN_MIN), min(b, DAY_MIN)
        for hr in range(int(a // 60), int(np.ceil(b / 60))):
            h[hr] += max(0, min(b, hr * 60 + 60) - max(a, hr * 60))
    return h[6:]                                   # section-minutes per hour 6..23


def run_experiment(cfg, policies, reps, seed=0):
    dem = Demand(cfg)
    recs, per_rep, hourly, demo = [], [], [], {}
    for rep in range(reps):
        week = dem.week(np.random.default_rng(seed + rep))   # same demand for every policy
        for name, pol in policies.items():
            wk_rows, hu, sm, full_pk = [], np.zeros(18), 0.0, 0
            for d, reqs in enumerate(week):
                for r in reqs:                                 # reset mutable state
                    r.state, r.start, r.end, r.game, r.joined, r.evicted, r.bumped = "new", None, None, None, False, False, False
                rows, iv = run_day(reqs, pol, cfg)
                for x in rows:
                    x.update(policy=name, rep=rep, day=d)
                wk_rows += rows
                hu += hourly_util(iv)
                main = np.zeros(DAY_MIN)
                for s_, a_, b_, *_ in iv:
                    if s_ < 6:
                        main[int(a_):int(min(b_, DAY_MIN))] += 1
                full_pk += int((main[17 * 60:21 * 60] == 6).sum())
                sm += sum(max(0, min(b, DAY_MIN) - max(a, OPEN_MIN)) for _, a, b, *_ in iv)
                if rep == 0 and d == 2:
                    demo[name] = iv
            recs += wk_rows
            df = pd.DataFrame(wk_rows)
            walk = df[df.sport != "volleyball"]                  # walk-ups only; volleyball is scheduled
            played = walk[walk.outcome == "played"]
            allplayed = df[df.outcome == "played"]
            per_rep.append(dict(
                policy=name, rep=rep,
                utilization=sm / (N_SEC * OPEN_SPAN * 7),
                peak_util=hu[9:15].sum() / (N_SEC * 60 * 6 * 7),            # 15:00-21:00
                served=len(played) / len(walk),
                reject=1 - len(played) / len(walk),
                wait_served=played.wait.mean(),
                wait_eff=walk.wait.mean(),                                  # rejected count as `patience`
                player_hours=(allplayed["size"] * allplayed.dur_act).sum() / 60 / 7,
                evicted=played.evicted.mean(),
                lost_play=1 - played.dur_act.sum() / played.dur_plan.sum(),
                bumped=played.bumped.mean(),
                main_full_peak=full_pk / (7 * 240)))
            hourly.append(dict(policy=name, rep=rep, **{str(h + 6): hu[h] / (N_SEC * 60 * 7) for h in range(18)}))
    return dem, pd.DataFrame(per_rep), pd.concat([pd.DataFrame(recs)]), pd.DataFrame(hourly), demo


# ----------------------------------------------------------------------------- reporting
METRICS = [("utilization", "Court utilization (6am-midnight)"), ("peak_util", "Peak utilization (3-9pm)"),
           ("served", "Share of walk-up arrivals that got to play"), ("wait_served", "Mean wait of those served (min)"),
           ("wait_eff", "Mean wait incl. walk-aways at patience (min)"),
           ("player_hours", "Player-hours served per day"), ("evicted", "Share of sessions cut short"),
           ("lost_play", "Share of planned play time lost"),
           ("bumped", "Share of walk-up sessions bumped by volleyball bookings"),
           ("main_full_peak", "Share of 5-9pm with all 6 main sections busy")]


def summarize(per_rep):
    g = per_rep.groupby("policy")
    m = g[[k for k, _ in METRICS]].mean()
    se = g[[k for k, _ in METRICS]].sem() * 1.96
    return m.loc[list(per_rep.policy.unique())], se.loc[list(per_rep.policy.unique())]


def rejection_tables(recs):
    recs = recs[recs.sport != "volleyball"].assign(rej=(recs.outcome == "rejected").astype(float),
                       size_bin=pd.cut(recs["size"], [0, 2, 5, 99], labels=["1-2", "3-5", "6+"]),
                       period=pd.cut(recs.hour, [0, 12, 17, 24], right=False,
                                     labels=["before 12", "12-5pm", "after 5pm"]))
    order = list(recs.policy.unique())
    t = {k: recs.groupby([k, "policy"], observed=True).rej.mean().unstack().reindex(columns=order)
         for k in ("sport", "size_bin", "period")}
    return t


def make_figures(cfg, per_rep, recs, hourly, demo, outdir):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"figure.dpi": 130, "axes.spines.top": False, "axes.spines.right": False})
    os.makedirs(outdir, exist_ok=True)
    pols = list(per_rep.policy.unique())
    col = dict(zip(pols, ["#7f7f7f", "#4c78a8", "#f58518", "#b279a2", "#54a24b"]))
    m, se = summarize(per_rep)

    fig, ax = plt.subplots(2, 3, figsize=(13, 6.5))
    for a, (k, lab) in zip(ax.flat, [METRICS[0], METRICS[1], METRICS[2], METRICS[4], METRICS[5], METRICS[7]]):
        bc = a.bar(pols, m[k], yerr=se[k], color=[col[p] for p in pols], capsize=3)
        a.bar_label(bc, fmt="%.3g", fontsize=7, padding=6)
        a.set_title(lab, fontsize=10); a.tick_params(axis="x", rotation=30)
    fig.suptitle(f"Policy comparison  ({cfg.term} demand, {per_rep.rep.nunique()} simulated weeks, 95% CI)")
    fig.tight_layout(); fig.savefig(f"{outdir}/fig1_policy_metrics.png"); plt.close(fig)

    t = rejection_tables(recs)
    fig, ax = plt.subplots(1, 3, figsize=(14, 3.8), sharey=True)
    for a, (k, ttl) in zip(ax, [("sport", "by sport"), ("size_bin", "by group size"), ("period", "by arrival time")]):
        t[k].plot.bar(ax=a, color=[col[p] for p in pols], width=.8, legend=a is ax[0])
        a.set_title("Rejection probability " + ttl); a.set_xlabel(""); a.tick_params(axis="x", rotation=0)
    fig.tight_layout(); fig.savefig(f"{outdir}/fig2_rejection.png"); plt.close(fig)

    fig, ax = plt.subplots(figsize=(8, 3.6))
    for p in pols:
        ax.plot(range(6, 24), hourly[hourly.policy == p].drop(columns=["policy", "rep"]).mean(), label=p, color=col[p])
    ax.set_xlabel("hour of day"); ax.set_ylabel("share of sections in use"); ax.legend(frameon=False, fontsize=8)
    ax.set_title("Average utilization by hour"); fig.tight_layout(); fig.savefig(f"{outdir}/fig3_hourly_util.png"); plt.close(fig)

    sc = {"basketball": "#f58518", "badminton": "#4c78a8", "pickleball": "#54a24b", "volleyball": "#b279a2"}
    show = [p for p in ("FCFS", "ZONE", "SMART+LIMIT") if p in demo][:3] or list(demo)[:3]
    fig, ax = plt.subplots(len(show), 1, figsize=(12, 2.6 * len(show)), sharex=True)
    ax = np.atleast_1d(ax)
    for a, p in zip(ax, show):
        for s, st, en, sp, _ in demo[p]:
            a.barh(s, (en - st) / 60, left=st / 60, color=sc[sp], edgecolor="white", height=.85)
        a.set_yticks(range(N_SEC)); a.set_yticklabels(SEC_NAMES, fontsize=7); a.invert_yaxis()
        a.set_xlim(6, 24); a.set_title(p, loc="left", fontsize=10)
    ax[-1].set_xlabel("hour of day (one simulated Wednesday, same arrivals in every panel)")
    fig.legend(handles=[plt.Rectangle((0, 0), 1, 1, color=c) for c in sc.values()], labels=list(sc), ncol=4,
               frameon=False, loc="upper center", fontsize=9)
    fig.tight_layout(rect=(0, 0, 1, .95)); fig.savefig(f"{outdir}/fig4_sample_day.png"); plt.close(fig)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reps", type=int, default=100)
    ap.add_argument("--term", default="fall", choices=["fall", "spring", "both"])
    ap.add_argument("--scales", type=float, nargs="*", default=[1.5], help="demand multipliers to sweep")
    ap.add_argument("--patience", type=float, default=30)
    ap.add_argument("--limit", type=float, default=90)
    ap.add_argument("--block-ahead", type=float, default=60)
    ap.add_argument("--vb-court", type=int, default=1, choices=[0, 1])
    ap.add_argument("--full-n", type=int, default=10)
    ap.add_argument("--no-pickle", action="store_true")
    ap.add_argument("--no-pickle-backcourt", action="store_true")
    ap.add_argument("--no-join", action="store_true")
    ap.add_argument("--policies", nargs="*", default=None)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--outdir", default="out")
    a = ap.parse_args()
    base = Config(term=a.term, patience=a.patience, limit_min=a.limit, full_n=a.full_n,
                  block_ahead=a.block_ahead, vb_court=a.vb_court, pickle_on=not a.no_pickle, pickle_backcourt=not a.no_pickle_backcourt, join_half=not a.no_join)
    pols = {k: v for k, v in make_policies().items() if not a.policies or k in a.policies}
    sweep = []
    for sc in a.scales:
        cfg = replace(base, demand_scale=sc)
        out = a.outdir if len(a.scales) == 1 else f"{a.outdir}/scale_{sc:g}"
        dem, per_rep, recs, hourly, demo = run_experiment(cfg, pols, a.reps, a.seed)
        print(f"\n==== demand x{sc:g} | term={cfg.term} days/weekday={dem.n_days} dropped={dem.dropped_days}")
        m, se = summarize(per_rep)
        pd.set_option("display.width", 200)
        print(m.rename(columns=dict(METRICS)).round(3).T.to_string())
        t = rejection_tables(recs)
        for k in t:
            print(f"\nrejection probability by {k}:\n{t[k].round(3).to_string()}")
        os.makedirs(out, exist_ok=True)
        per_rep.to_csv(f"{out}/per_rep_metrics.csv", index=False)
        m.to_csv(f"{out}/summary.csv")
        make_figures(cfg, per_rep, recs, hourly, demo, out)
        sweep.append(m.assign(scale=sc).reset_index())
    if len(a.scales) > 1:
        sw = pd.concat(sweep)
        sw.to_csv(f"{a.outdir}/sweep_summary.csv", index=False)
        sweep_figure(sw, a.outdir)
    print(f"\nfigures + csv written to {a.outdir}/")


def sweep_figure(sw, outdir):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    pols = list(sw.policy.unique())
    col = dict(zip(pols, ["#7f7f7f", "#4c78a8", "#f58518", "#b279a2", "#54a24b"]))
    fig, ax = plt.subplots(1, 3, figsize=(13, 3.8))
    for a, k, lab in zip(ax, ["utilization", "served", "wait_eff"],
                         ["Court utilization", "Rejection probability", "Mean wait incl. walk-aways (min)"]):
        for p in pols:
            d = sw[sw.policy == p]
            a.plot(d.scale, d[k] if k != "served" else 1 - d.served, marker="o", label=p, color=col[p])
        a.set_xlabel("demand multiplier"); a.set_title(lab, fontsize=10)
    ax[0].legend(frameon=False, fontsize=8)
    fig.tight_layout(); fig.savefig(f"{outdir}/fig5_demand_sweep.png"); plt.close(fig)


if __name__ == "__main__":
    main()
