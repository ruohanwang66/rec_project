"""Loading / cleaning of the Rice Rec equipment-checkout report.

The xlsx is a printed report: item header rows ("MIBB-01") followed by two rows
per checkout (customer + timestamps, then the desk operator). `load_checkouts`
flattens it into a tidy DataFrame; `classify` maps items to court sports;
`build_arrivals` turns checkouts into group-level arrival events.
"""
import warnings
import numpy as np
import openpyxl
import pandas as pd

warnings.filterwarnings("ignore", message="Unknown type for DXVersion")

FILES = ["equipment_1.xlsx", "equipment_2.xlsx"]


def load_checkouts(path):
    ws = openpyxl.load_workbook(path, read_only=True).active
    item, recs = None, []
    for r in ws.iter_rows(min_row=7, values_only=True):
        r = tuple(r) + (None,) * (6 - len(r))
        n = sum(x is not None for x in r)
        if n == 1 and r[0]:
            if "Sports" not in r[0]:
                item = r[0]
        elif r[0] and str(r[0]).startswith("Customer") and r[2] is not None:
            recs.append((item, r[0], r[2], r[4]))
    df = pd.DataFrame(recs, columns=["item", "customer", "t_out", "t_in"])
    df["file"] = path
    return df


def load_all(files=FILES, base=""):
    df = pd.concat([load_checkouts(base + f) for f in files], ignore_index=True)
    df["dur_min"] = (df.t_in - df.t_out).dt.total_seconds() / 60
    return df.sort_values("t_out").reset_index(drop=True)


# ---- sport classification ---------------------------------------------------
# (substring, sport, role). Order matters; sport None = dropped. Outdoor PICKBALL PAD*,
# pickleball balls, volleyball balls and MOBB are not court-demand signals.
RULES = [
    ("MIBB", "basketball", "ball"),
    # Pickleball: only NET checkouts count as arrivals (balls may be for outdoor / non-conflicting courts)
    ("PICKLEBALL NET", "pickleball", "net"),
    ("PICKBALL", None, None),
    ("Badminton Net", "badminton", "net"),
    ("Badminton Racquet", "badminton", "racquet"),
    ("Birdies", "badminton", "birdie"),
    # Volleyball needs a full court and is scheduled ahead: only net/crank checkouts count
    ("Volleyball Net", "volleyball", "net"),
    ("Volleyball Crank", "volleyball", "net"),
    ("Volleyball", None, None),
]


def classify(item):
    for key, sport, role in RULES:
        if key.lower() in item.lower():
            return sport, role
    return None, None


def tag_sports(df):
    out = df.copy()
    tags = out["item"].map(classify)
    out["sport"] = [t[0] for t in tags]
    out["role"] = [t[1] for t in tags]
    return out[out.sport.notna()].reset_index(drop=True)


# ---- grouping checkouts into arrival events --------------------------------
def cluster_groups(df, gap_min=5.0):
    """Assign each checkout to a group.

    badminton: any checkouts (racquets / birdies / net) within `gap_min` of the
      previous one are one group (people checking out together).
    other sports: only the *same customer* within `gap_min` is merged (one person
      taking several balls); group size must be simulated later.
    """
    parts = []
    for sport, d in df.groupby("sport"):
        d = d.sort_values("t_out").copy()
        if sport == "badminton":
            keyed = [("", d)]
        else:
            keyed = list(d.groupby("customer"))
        for k, dd in keyed:
            dd = dd.sort_values("t_out")
            gap = dd.t_out.diff().dt.total_seconds().div(60)
            dd["gid"] = f"{sport}|{k}|" + (gap.isna() | gap.gt(gap_min)).cumsum().astype(str)
            parts.append(dd)
    return pd.concat(parts)


def estimate_badminton(row, max_players=12):
    """Players / court-sections for a badminton group (NaN for other sports).

    Rules (from the project owner's experience):
      * players >= racquets borrowed (many bring their own -> never below 2)
      * >= 2 nets borrowed at once  => >= 4 players  (only 1 net tells us nothing)
      * > 2 birdies borrowed        => > 2 players   (2 birdies = a pair)
      * badminton players arrive in pairs -> round up to an even number
    Sections requested = nets borrowed (at least 1, at most 3).
    Pickleball is treated like badminton but its size is simulated, not estimated.
    """
    if row["sport"] != "badminton":
        return np.nan, np.nan
    p = max(2, row["n_racquets"])
    if row["n_nets"] >= 2:
        p = max(p, 2 * row["n_nets"])
    if row["n_birdies"] > 2:
        p = max(p, 4)
    p += p % 2
    return min(p, max_players), int(min(3, max(1, row["n_nets"])))


def anomalous_days(arr, ratio=0.4):
    """Calendar days whose total court arrivals are < `ratio` x the median for
    that weekday *within the same term* (closures, holidays, breaks)."""
    bad = []
    for _, a in arr.groupby("term"):
        days = pd.date_range(a.date.min(), a.date.max())
        s = a.groupby("date").size().reindex(days, fill_value=0)
        med = s.groupby(s.index.dayofweek).transform("median")
        bad += list(s.index[s < ratio * med])
    return bad


def build_arrivals(df, gap_min=5.0, lo_min=10, hi_min=240):
    """One row per group arrival. ALL groups are kept as arrivals (even short /
    very long checkouts -- those people did show up). `dur_ok` flags groups whose
    duration is a believable play time (lo_min <= dur <= hi_min); only those feed
    the duration distribution."""
    d = cluster_groups(df, gap_min)
    g = d.groupby("gid")
    arr = pd.DataFrame({
        "sport": g.sport.first(),
        "t_arrive": g.t_out.min(),
        "dur_min": g.dur_min.median(),
        "n_items": g.size(),
        "n_racquets": g.role.apply(lambda s: (s == "racquet").sum()),
        "n_nets": g.role.apply(lambda s: (s == "net").sum()),
        "n_birdies": g.role.apply(lambda s: (s == "birdie").sum()),
    }).reset_index(drop=True)
    arr["players"], arr["sections"] = zip(*arr.apply(estimate_badminton, axis=1))
    arr["dur_ok"] = arr.dur_min.between(lo_min, hi_min)
    arr["term"] = np.where(arr.t_arrive.dt.month >= 8, "fall", "spring")
    arr["date"] = arr.t_arrive.dt.normalize()
    arr["weekday"] = arr.t_arrive.dt.dayofweek
    arr["hour"] = arr.t_arrive.dt.hour + arr.t_arrive.dt.minute / 60
    return arr.sort_values("t_arrive").reset_index(drop=True)
