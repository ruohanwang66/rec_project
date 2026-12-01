"""Animated demo: the SAME simulated day under two allocation rules, side by side.

    python rec_animate.py                         # FCFS vs SMART+LIMIT, a typical Thursday, 13:00-24:00
    python rec_animate.py --weekday 4 --start 15 --end 23 --policies FCFS ZONE
    python rec_animate.py --pick best             # most favourable day instead of the median one

Draws the Rec layout (Main 1, Main 2, Back court), colours each occupied section by sport,
shows the waiting line with a patience bar, a live scoreboard and an event ticker.
Output: a GIF (drops straight into slides) plus a still poster frame.
"""
import argparse
import os

import numpy as np
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation, PillowWriter
from matplotlib.patches import FancyBboxPatch, Rectangle

import rec_sim as S

COL = {"basketball": "#f58518", "badminton": "#4c78a8", "pickleball": "#54a24b", "volleyball": "#b279a2"}
NAME = {"basketball": "Basketball", "badminton": "Badminton", "pickleball": "Pickleball", "volleyball": "Volleyball"}
EMPTY, INK = "#eef0f2", "#222"
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

# section -> (x, y, w, h) in panel coordinates (x 0-100, y 0-100); mirrors the layout diagram in the proposal
W3 = 70 / 3
RECT = {6: (0, 52, 24, 46), 7: (0, 4, 24, 46)}
for i in range(3):
    RECT[i] = (30 + i * W3, 52, W3, 46)
    RECT[3 + i] = (30 + i * W3, 4, W3, 46)
COURT_LABEL = [("Back court", 12, 100), ("Main court 1", 65, 100), ("Main court 2", 65, -1.5)]


def hhmm(t):
    return f"{int(t // 60):02d}:{int(t % 60):02d}"


# ----------------------------------------------------------------------------- pick a day
def simulate_day(reqs, pol, cfg):
    for r in reqs:
        r.state, r.start, r.end, r.game, r.joined, r.evicted, r.bumped = "new", None, None, None, False, False, False
    return S.run_day(reqs, pol, cfg)


def pick_day(cfg, pols, weekday, pick, tries, seed):
    dem = S.Demand(cfg)
    cands = []
    for k in range(tries):
        reqs = dem.week(np.random.default_rng(seed + k))[weekday]
        res = {n: simulate_day(reqs, p, cfg) for n, p in pols.items()}
        bad = {n: sum(1 for x in rows if x["sport"] != "volleyball" and (x["outcome"] == "rejected" or x["evicted"] and x["bumped"]))
               for n, (rows, _) in res.items()}
        a, b = list(bad.values())[:2]
        cands.append((a - b, k, reqs, res))
    cands.sort(key=lambda c: c[0])
    chosen = cands[-1] if pick == "best" else cands[len(cands) // 2]
    diffs = np.array([c[0] for c in cands])
    note = (f"{pick} of {tries} simulated {DAYS[weekday]}s; fewer walk-aways + bumps in the right panel on "
            f"{(diffs > 0).mean():.0%} of them (mean {diffs.mean():.1f} fewer)")
    return chosen[3], note


# ----------------------------------------------------------------------------- one panel
class Panel:
    def __init__(self, ax, name, subtitle, rows, iv, cfg):
        self.ax, self.rows, self.iv, self.cfg, self.name = ax, rows, iv, cfg, name
        ax.set_xlim(-2, 102); ax.set_ylim(-58, 118); ax.axis("off")
        ax.text(50, 116, name, ha="center", va="top", fontsize=15, fontweight="bold", color=INK)
        ax.text(50, 108, subtitle, ha="center", va="top", fontsize=9, color="#666")
        for lab, x, y in COURT_LABEL:
            ax.text(x, y + (0 if y > 50 else 0), lab, ha="center", va="bottom" if y > 50 else "top", fontsize=8, color="#888")
        self.sec = {}
        for s, (x, y, w, h) in RECT.items():
            p = FancyBboxPatch((x + .6, y + .6), w - 1.2, h - 1.2, boxstyle="round,pad=0,rounding_size=2",
                               fc=EMPTY, ec="white", lw=1.5)
            ax.add_patch(p); self.sec[s] = p
        self.lab = [ax.text(0, 0, "", ha="center", va="center", fontsize=8.5, color="white", fontweight="bold", visible=False)
                    for _ in range(8)]
        ax.text(0, -12, "Waiting for a court", fontsize=9, color="#555", va="center")
        ax.text(100, -12, f"(leave after {cfg.patience:.0f} min)", fontsize=8, color="#888", ha="right", va="center")
        self.qbox = [FancyBboxPatch((0, 0), 8.6, 12, boxstyle="round,pad=0,rounding_size=1.5", fc="w", ec="none", visible=False)
                     for _ in range(10)]
        self.qbar = [Rectangle((0, 0), 1, 1.8, fc="#333", visible=False) for _ in range(10)]
        self.qtxt = [ax.text(0, 0, "", ha="center", va="center", fontsize=8, color="white", fontweight="bold", visible=False)
                     for _ in range(10)]
        for a in self.qbox + self.qbar:
            ax.add_patch(a)
        self.more = ax.text(100, -27, "", ha="right", va="center", fontsize=8, color="#555")
        self.score = ax.text(50, -39, "", ha="center", va="center", fontsize=10, color=INK, fontweight="bold")
        self.tick = [ax.text(0, -47 - 5 * i, "", fontsize=8, va="center", color="#444") for i in range(3)]
        # events for ticker
        self.events = []
        for x in rows:
            if x["sport"] == "volleyball":
                if x["t_start"] is not None:
                    self.events.append((x["t_start"], "#b279a2", "Volleyball booking takes a whole main court"))
                continue
            nm = f"{NAME[x['sport']]} group of {x['size']}"
            if x["outcome"] == "rejected":
                self.events.append((x["t_end"], "#d62728", f"{nm} gave up after {cfg.patience:.0f} min"))
            elif x["bumped"]:
                self.events.append((x["t_end"], "#e07b00", f"{nm} bumped by a volleyball booking"))
            elif x["evicted"]:
                self.events.append((x["t_end"], "#e07b00", f"{nm} hit the {cfg.limit_min:.0f}-min limit (others waiting)"))
        self.events.sort()

    def load(self, t):
        """How crowded the panel is at time t (occupied sections + 2 x people waiting): used to pick the poster frame."""
        busy = len({x[0] for x in self.iv if x[1] <= t < x[2]})
        wait = sum(1 for x in self.rows if x["sport"] != "volleyball" and x["t"] <= t < (x["t_start"] if x["t_start"] is not None else x["t_end"]))
        return busy + 2 * wait

    def update(self, t):
        rows = self.rows
        occ = {}
        for s, a, b, sp, gid in self.iv:
            if a <= t < b:
                occ[s] = (sp, gid)
        for s, p in self.sec.items():
            p.set_facecolor(COL[occ[s][0]] if s in occ else EMPTY)
        groups = {}
        for s, (sp, gid) in occ.items():
            groups.setdefault(gid, [sp, []])[1].append(s)
        for i, tx in enumerate(self.lab):
            tx.set_visible(False)
        for i, (gid, (sp, secs)) in enumerate(groups.items()):
            n = sum(x["size"] for x in rows if x["gid"] == gid and x["t_start"] is not None and x["t_start"] <= t < x["t_end"])
            cx = np.mean([RECT[s][0] + RECT[s][2] / 2 for s in secs]); cy = np.mean([RECT[s][1] + RECT[s][3] / 2 for s in secs])
            tx = self.lab[i]
            tx.set_position((cx, cy)); tx.set_visible(True)
            tx.set_text(f"{NAME[sp]}\nbooked" if sp == "volleyball" else f"{NAME[sp]}\n{n} players")
        walk = [x for x in rows if x["sport"] != "volleyball"]
        waiting = [x for x in walk if x["t"] <= t < (x["t_start"] if x["t_start"] is not None else x["t_end"])]
        waiting.sort(key=lambda x: x["t"])
        for i in range(10):
            vis = i < len(waiting)
            for a in (self.qbox[i], self.qbar[i], self.qtxt[i]):
                a.set_visible(vis)
            if vis:
                x = waiting[i]; px = i * 9.9
                self.qbox[i].set_bounds(px, -25, 8.6, 12); self.qbox[i].set_facecolor(COL[x["sport"]])
                self.qtxt[i].set_position((px + 4.3, -19)); self.qtxt[i].set_text(str(x["size"]))
                frac = max(0, 1 - (t - x["t"]) / self.cfg.patience)
                self.qbar[i].set_xy((px, -28)); self.qbar[i].set_width(8.6 * frac)
        self.more.set_text(f"+{len(waiting) - 10} more" if len(waiting) > 10 else "")
        got = sum(1 for x in walk if x["t_start"] is not None and x["t_start"] <= t)
        left = sum(1 for x in walk if x["outcome"] == "rejected" and x["t_end"] <= t)
        cut = sum(1 for x in walk if x["evicted"] and x["t_end"] <= t)
        self.score.set_text(f"played {got}    walked away {left}    cut short {cut}")
        past = [e for e in self.events if e[0] <= t][-3:][::-1]
        for i, tx in enumerate(self.tick):
            if i < len(past):
                tx.set_text(f"{hhmm(past[i][0])}  {past[i][2]}"); tx.set_color(past[i][1])
            else:
                tx.set_text("")


# ----------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--policies", nargs=2, default=["FCFS", "SMART+LIMIT"])
    ap.add_argument("--weekday", type=int, default=3, help="0=Mon ... 6=Sun")
    ap.add_argument("--scale", type=float, default=1.5)
    ap.add_argument("--start", type=float, default=13, help="hour to start the clip")
    ap.add_argument("--end", type=float, default=24)
    ap.add_argument("--step", type=float, default=2, help="simulated minutes per frame")
    ap.add_argument("--fps", type=int, default=15)
    ap.add_argument("--pick", default="median", choices=["median", "best"])
    ap.add_argument("--tries", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", default="out/demo")
    a = ap.parse_args()
    cfg = S.Config(demand_scale=a.scale)
    allp = S.make_policies()
    pols = {n: allp[n] for n in a.policies}
    res, note = pick_day(cfg, pols, a.weekday, a.pick, a.tries, a.seed)
    print("day:", note)
    sub = {"FCFS": "no assignment: first come, first served (today)",
           "ZONE": "basketball steered to the back court",
           "SMART": "central placement that keeps courts usable",
           "FCFS+LIMIT": "first come first served + 90-min limit when others wait",
           "SMART+LIMIT": "central placement + 90-min limit when others wait"}
    fig = plt.figure(figsize=(14, 7.6), dpi=72)
    fig.patch.set_facecolor("white")
    axs = [fig.add_axes([0.01 + .50 * i, .06, .48, .80]) for i in range(2)]
    panels = [Panel(ax, n, sub[n], *res[n], cfg) for ax, n in zip(axs, a.policies)]
    clock = fig.text(.5, .955, "", ha="center", va="center", fontsize=22, fontweight="bold", color=INK)
    fig.text(.5, .905, f"{DAYS[a.weekday]}, same arrivals in both panels", ha="center", va="center", fontsize=10, color="#666")
    fig.text(.5, .02, f"Illustrative day: {note}.  Demand = {a.scale:g}x observed checkouts.  Colour = sport; number = players; bars = patience left.",
             ha="center", va="center", fontsize=8, color="#777")
    fig.add_artist(plt.Line2D([.5, .5], [.08, .86], color="#ddd", lw=1))
    times = list(np.arange(a.start * 60, a.end * 60, a.step)) + [a.end * 60 - 1e-6] * int(a.fps * 2)   # 2s hold at end

    def draw(t):
        clock.set_text(hhmm(min(t, 1439)))
        for p in panels:
            p.update(t)
        return []

    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    peak = max(np.arange(a.start * 60, a.end * 60, 5), key=lambda t: sum(p.load(t) for p in panels))
    draw(peak); fig.savefig(a.out + "_poster.png", dpi=110)                 # still of the busiest moment, for slides
    print("poster frame at", hhmm(peak))
    anim = FuncAnimation(fig, lambda t: draw(t), frames=times, blit=False)
    anim.save(a.out + ".gif", writer=PillowWriter(fps=a.fps))
    print(f"wrote {a.out}.gif ({os.path.getsize(a.out + '.gif') / 1e6:.1f} MB, {len(times)} frames) and {a.out}_poster.png")


if __name__ == "__main__":
    main()
