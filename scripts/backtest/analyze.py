"""Score the replayed forecasts and Waivers moves against what happened, and print the tables for the report.

Usage: python3 scripts/backtest/analyze.py [section ...]
Sections: forecast (default), context, ctxfit (developer: fit the context corrections), spread, ros, waivers, sweep,
          usage, compare (base vs tuned), wxlive (developer: what the site's LIVE projections miss in rough weather), all
Reads scripts/backtest/out/{replay,actuals,fixtures}; writes scripts/backtest/out/results/<section>.json and prints
Markdown tables.

Splits: 2025 weeks 2-18 tune the constants; 2026 weeks 1-4 are held out. Within 2025, weeks 2-10 vs 11-18 is a second
check that a change helps both halves rather than one.
"""
import glob
import json
import math
import os
import random
import re
import statistics
import sys

import numpy as np  # ctxfit only: the week-blocked bootstrap and its least squares

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))
import calibrate  # noqa: E402  (scripts/calibrate.py)
import replay     # noqa: E402

OUT = os.path.join(HERE, "out")
RES = os.path.join(OUT, "results")
POSITIONS = ["QB", "RB", "WR", "TE", "K"]


def key_sw(key):
    s, w = key.split("-w")
    return int(s), int(w)


_act = {}


def actuals(s, w):
    if (s, w) not in _act:
        p = os.path.join(OUT, "actuals", "%d-w%02d.json" % (s, w))
        _act[(s, w)] = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else None
    return _act[(s, w)]


def pts_of(s, w, pid):
    """PPR points scored, None if he didn't play (or the week has no results yet)."""
    a = actuals(s, w)
    if not a:
        return None
    if pid in a["D"]:
        return a["D"][pid]
    x = a["P"].get(pid)
    return x[0] if x else None


def split_of(s, w):
    return "2026 (held out)" if s == 2026 else "2025"


def mean(a):
    return sum(a) / len(a) if a else None


def se(a):
    return statistics.stdev(a) / math.sqrt(len(a)) if len(a) > 1 else None


def f(x, d=2):
    return "–" if x is None else f"{x:.{d}f}"


def sgn(x, d=2):
    """f() but always showing the sign - used for changes, so + / - reads as worse / better."""
    return "–" if x is None else f"{x:+.{d}f}"


def table(head, rows):
    out = ["| " + " | ".join(head) + " |", "|" + "|".join("---" for _ in head) + "|"]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


def save(name, obj):
    os.makedirs(RES, exist_ok=True)
    with open(os.path.join(RES, name + ".json"), "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=1)


# ---------- the scored player-weeks ----------
_base = None


def base():
    global _base
    if _base is None:
        _base = replay.load("baseline")
    return _base


def scored(rep=None, cfg="base"):
    """Player-weeks with a forecast and a result (he played), as dicts; D/STs left out as in calibrate.py."""
    rep = rep or base()
    out = []
    for key, r in sorted(rep.items()):
        if "error" in r:
            continue
        s, w = key_sw(key)
        for pid, x in r["configs"][cfg]["rows"].items():
            if x["pos"] == "DEF":
                continue
            a = pts_of(s, w, pid)
            if a is None:
                continue
            out.append(dict(x, pid=pid, season=s, week=w, actual=a, sleeper=x["proj"]))
    return out


def evaluate(rows):
    return calibrate.evaluate([{"week": (r["season"], r["week"]), "pos": r["pos"], "mean": r["mean"], "sd": r["sd"],
                                "sleeper": r["sleeper"], "actual": r["actual"]} for r in rows])


def summary_line(label, rows):
    e = evaluate(rows)
    if not e:
        return [label, 0, "–", "–", "–", "–", "–", "–"]
    both = [r for r in rows if r["mean"] >= calibrate.MIN_MEAN and r["sleeper"] is not None]
    bias_m = mean([r["mean"] - r["actual"] for r in both])
    bias_s = mean([r["sleeper"] - r["actual"] for r in both])
    return [label, e["n"], f(e["mae"]["model"]), f(e["mae"]["sleeper"]), f(bias_m), f(bias_s), f(e["coverage50"] * 100, 1) + "%",
            f(e["pairs"]["brier"], 3)]


HEAD = ["Group", "Player-weeks", "MAE Benny", "MAE Sleeper", "Bias Benny", "Bias Sleeper", "Inside range (target 50%)", "Brier"]


def sec_forecast():
    rows = scored()
    lines, res = [], {}
    groups = [("All", rows)] + [(p, [r for r in rows if r["pos"] == p]) for p in POSITIONS]
    groups += [("2025 wk 2-18", [r for r in rows if r["season"] == 2025]), ("2026 wk 1-4", [r for r in rows if r["season"] == 2026])]
    groups += [("Weeks 1-4", [r for r in rows if r["week"] <= 4]), ("Weeks 5-9", [r for r in rows if 5 <= r["week"] <= 9]),
               ("Weeks 10-14", [r for r in rows if 10 <= r["week"] <= 14]), ("Weeks 15-18", [r for r in rows if r["week"] >= 15])]
    for lo, hi in ((3, 8), (8, 12), (12, 16), (16, 99)):
        groups.append((f"Benny projects {lo}-{hi if hi < 99 else '+'}", [r for r in rows if lo <= r["mean"] < hi]))
    table_rows = [summary_line(*g) for g in groups]
    print("### Forecast accuracy (baseline model)\n")
    print(table(HEAD, table_rows))
    e = evaluate(rows)
    print("\nChance of 20+ points, predicted vs. observed:")
    print(table(["Predicted bin", "Predicted", "Observed", "n"], [[f"{b['lo']:.1f}-{b['hi']:.1f}", f(b["pred"]), f(b["obs"]), b["n"]] for b in e["p20"]]))
    print("\nChance to outscore (same position, same week), predicted vs. observed:")
    print(table(["Lean", "Predicted", "Observed", "pairs"], [[f"{b['lo']:.2f}-{b['hi']:.2f}", f(b["pred"]), f(b["obs"]), b["n"]] for b in e["pairs"]["bins"]]))
    res["overall"] = e
    res["groups"] = {g[0]: evaluate(g[1]) for g in groups}
    save("forecast", res)


def sec_context():
    rows = [r for r in scored() if r["mean"] >= calibrate.MIN_MEAN and r["sleeper"] is not None]
    groups = [("Home", [r for r in rows if r["home"]]), ("Away", [r for r in rows if not r["home"]]),
              ("Dome / closed roof", [r for r in rows if r["covered"]]),
              ("Outdoors, fair weather", [r for r in rows if not r["covered"] and (r["wx"] or 0) < 0.3]),
              ("Outdoors, rough weather (wind/rain/snow/cold)", [r for r in rows if not r["covered"] and (r["wx"] or 0) >= 0.3]),
              ("Favored by 7+", [r for r in rows if r["line"] is not None and r["line"] >= 7]),
              ("Favored by 0.5-6.5", [r for r in rows if r["line"] is not None and 0 < r["line"] < 7]),
              ("Underdog by 0.5-6.5", [r for r in rows if r["line"] is not None and -7 < r["line"] < 0]),
              ("Underdog by 7+", [r for r in rows if r["line"] is not None and r["line"] <= -7]),
              ("Team total 26+", [r for r in rows if (r["implied"] or 0) >= 26]),
              ("Team total under 20", [r for r in rows if r["implied"] is not None and r["implied"] < 20])]
    head = ["Group", "n", "Benny bias (proj - actual)", "±", "Sleeper bias", "±", "MAE Benny", "MAE Sleeper"]
    out, res = [], {}
    for name, g in groups:
        bm, bs = [r["mean"] - r["actual"] for r in g], [r["sleeper"] - r["actual"] for r in g]
        out.append([name, len(g), f(mean(bm)), f(se(bm)), f(mean(bs)), f(se(bs)), f(mean([abs(x) for x in bm])), f(mean([abs(x) for x in bs]))])
        res[name] = {"n": len(g), "bias_model": mean(bm), "se_model": se(bm), "bias_sleeper": mean(bs), "se_sleeper": se(bs)}
    print("### Bias by game context (positive = projected too high)\n")
    print(table(head, out))
    # by position within each context, for the model
    print("\nBenny's bias by position and context:")
    head2 = ["Group"] + POSITIONS
    out2 = []
    for name, g in groups:
        out2.append([name] + [f(mean([r["mean"] - r["actual"] for r in g if r["pos"] == p])) for p in POSITIONS])
    print(table(head2, out2))
    save("context", res)


# ---------- one joint fit of the context corrections ----------
# Developer command, not something CI runs: it fits one season's replay output and prints numbers meant to be pasted
# into index.html as a correction. Why a joint fit: the sec_context buckets overlap (694 of the 4350 2025 rows sit in
# two or more at once, measured 2026-12-11), so each bucket's lone bias absorbs part of the others'; and why held
# out: only 2026 weeks show whether subtracting the fitted numbers actually reduces error. See out/results/ctxfit.json.


def _ols(cols, y):
    """Joint least squares; cols = lists of equal length, the first all 1.0. Returns (coef, standard errors):
    beta from the normal equations, variances from (X'X)^-1 * sigma^2."""
    n, k = len(y), len(cols)
    xtx = [[sum(cols[i][t] * cols[j][t] for t in range(n)) for j in range(k)] for i in range(k)]
    xty = [sum(cols[i][t] * y[t] for t in range(n)) for i in range(k)]
    a = [row[:] + [1.0 if i == j else 0.0 for j in range(k)] for i, row in enumerate(xtx)]
    for c in range(k):
        p = max(range(c, k), key=lambda q: abs(a[q][c]))
        if not a[p][c]:
            return None, None
        a[c], a[p] = a[p], a[c]
        pv = a[c][c]
        a[c] = [v / pv for v in a[c]]
        for q in range(k):
            if q != c and a[q][c]:
                g = a[q][c]
                a[q] = [u - g * v for u, v in zip(a[q], a[c])]
    inv = [row[k:] for row in a]
    beta = [sum(inv[i][j] * xty[j] for j in range(k)) for i in range(k)]
    rss = sum((y[t] - sum(cols[i][t] * beta[i] for i in range(k))) ** 2 for t in range(n))
    s2 = rss / (n - k)
    return beta, [math.sqrt(max(s2 * inv[i][i], 0.0)) for i in range(k)]


def _wboot(X, y, weeks, nboot=2000, seed=20261211):
    """Week-blocked bootstrap of an OLS: resample whole fixture weeks with replacement (all player-weeks of a picked
    week travel together) - players in the same game move together, so row-wise standard errors are too tight.
    Returns (point estimate, bootstrap SE, 2.5th, 97.5th percentiles) per coefficient; X, y are numpy arrays."""
    byw = {}
    for i, w in enumerate(weeks):
        byw.setdefault(w, []).append(i)
    widx = [np.array(v) for v in byw.values()]
    rng = np.random.default_rng(seed)
    draws = np.empty((nboot, X.shape[1]))
    for d in range(nboot):
        idx = np.concatenate([widx[j] for j in rng.integers(0, len(widx), len(widx))])
        draws[d] = np.linalg.lstsq(X[idx], y[idx], rcond=None)[0]
    return np.linalg.lstsq(X, y, rcond=None)[0], draws.std(axis=0, ddof=1), np.percentile(draws, 2.5, axis=0), np.percentile(draws, 97.5, axis=0)


def _ctx_adj(name, coef, r, lam=1.0):
    """The corrected projection for one row: the fitted correction (scaled by lam, used for the shrunk versions)
    is subtracted, or scales the projection when multiplicative."""
    if name == "additive":
        return r["mean"] - lam * (coef[0] + coef[1] * (not r["covered"] and (r["wx"] or 0) >= 0.3)
                                  + coef[2] * (r["line"] is not None and r["line"] <= -7)
                                  + coef[3] * (r["implied"] is not None and r["implied"] < 20))
    if name == "continuous":
        return r["mean"] - lam * (coef[0] + coef[1] * (r["wx"] or 0.0) + coef[2] * max(0.0, -(r["line"] or 0.0))
                                  + coef[3] * (max(0.0, 20.0 - r["implied"]) if r["implied"] is not None else 0.0))
    return r["mean"] * (1 - lam * (coef[0] + coef[1] * (not r["covered"] and (r["wx"] or 0) >= 0.3)
                                   + coef[2] * (r["line"] is not None and r["line"] <= -7)
                                   + coef[3] * (r["implied"] is not None and r["implied"] < 20)))


def sec_ctxfit():
    rows = [r for r in scored() if r["mean"] >= calibrate.MIN_MEAN and r["sleeper"] is not None]  # the sec_context filter
    # The three buckets verbatim from sec_context: line is the team's spread, implied its implied team total.
    rough = lambda r: (not r["covered"]) and (r["wx"] or 0) >= 0.3
    dog = lambda r: r["line"] is not None and r["line"] <= -7
    low = lambda r: r["implied"] is not None and r["implied"] < 20
    train, hold = [r for r in rows if r["season"] == 2025], [r for r in rows if r["season"] == 2026]
    y = [r["mean"] - r["actual"] for r in train]  # bias, same sign as sec_context: positive = projected too high
    one = [1.0] * len(train)
    xb = [one, [1.0 if rough(r) else 0.0 for r in train], [1.0 if dog(r) else 0.0 for r in train],
          [1.0 if low(r) else 0.0 for r in train]]
    beta, bse = _ols(xb, y)
    # Continuous alternative: dome rows carry wx=0 (checked 2026-12-11), so wx only counts outdoors; dogsize is the
    # full yardage, not the bucket's 7-point floor; lowtot is points short of 20 (a missing total = no adjustment).
    dogsize = lambda r: max(0.0, -(r["line"] or 0.0))
    lowtot = lambda r: max(0.0, 20.0 - r["implied"]) if r["implied"] is not None else 0.0
    cbeta, cse = _ols([one, [(r["wx"] or 0.0) for r in train], [dogsize(r) for r in train], [lowtot(r) for r in train]], y)
    # Multiplicative alternative: the error as a share of the projection, so the correction is a percentage of it.
    mbeta, mse = _ols(xb, [(r["mean"] - r["actual"]) / r["mean"] for r in train])
    two = sum(1 for r in train if sum([rough(r), dog(r), low(r)]) >= 2)

    print("### Context corrections, fitted jointly on 2025 (bias = proj - actual; positive = projected too high)\n")
    print("TRAIN = 2025: %d player-weeks, %d of them in two or more buckets. HELD OUT = 2026: %d player-weeks.\n"
          % (len(train), two, len(hold)))
    if beta is None or cbeta is None or mbeta is None:
        print("(a fit was singular - nothing else to report)")
        return
    print(table(["Term", "Additive pts ± SE", "Continuous pts ± SE", "Multiplicative % of proj ± SE"],
                [["Intercept", f(beta[0]) + " ± " + f(bse[0]), f(cbeta[0]) + " ± " + f(cse[0]), f(mbeta[0] * 100, 1) + " ± " + f(mse[0] * 100, 1)],
                 ["rough weather / wx load", f(beta[1]) + " ± " + f(bse[1]), f(cbeta[1]) + " per wx ± " + f(cse[1]), f(mbeta[1] * 100, 1) + " ± " + f(mse[1] * 100, 1)],
                 ["underdog 7+ / dog size", f(beta[2]) + " ± " + f(bse[2]), f(cbeta[2]) + " per yd ± " + f(cse[2]), f(mbeta[2] * 100, 1) + " ± " + f(mse[2] * 100, 1)],
                 ["total under 20 / pts short", f(beta[3]) + " ± " + f(bse[3]), f(cbeta[3]) + " per pt ± " + f(cse[3]), f(mbeta[3] * 100, 1) + " ± " + f(mse[3] * 100, 1)]]))

    # By position: cells with n >= 200 refit on TRAIN; the page would use the pooled numbers for the rest.
    print("\nThe three pooled numbers by position (n < 200 shows the pooled fit, marked pooled):")
    posres = {}
    prows = []
    for p in POSITIONS + ["DEF"]:  # scored() drops DEF, so that row can only ever be pooled
        g = [r for r in train if r["pos"] == p]
        if len(g) >= 200:
            pb, ps = _ols([[1.0] * len(g), [1.0 if rough(r) else 0.0 for r in g], [1.0 if dog(r) else 0.0 for r in g],
                           [1.0 if low(r) else 0.0 for r in g]], [r["mean"] - r["actual"] for r in g])
            src = "fitted"
        else:
            pb, ps, src = beta, bse, "pooled"
        posres[p] = {"n": len(g), "src": src, "intercept": pb[0], "rough": pb[1], "rough_se": ps[1], "dog": pb[2], "dog_se": ps[2],
                     "low": pb[3], "low_se": ps[3],
                     "n_buckets": [sum(1 for r in g if f_(r)) for f_ in (rough, dog, low)]}
        prows.append([p, len(g), f(pb[1]) + " ± " + f(ps[1]), f(pb[2]) + " ± " + f(ps[2]), f(pb[3]) + " ± " + f(ps[3]), src])
    print(table(["Position", "n (2025)", "Rough ± SE", "Dog 7+ ± SE", "Total<20 ± SE", "Source"], prows))

    # Held out: apply each candidate's correction to the 2026 projections and see if the error shrank.
    def adj(name, r):
        if name == "no correction":
            return r["mean"]
        if name == "additive":
            return r["mean"] - (beta[0] + beta[1] * rough(r) + beta[2] * dog(r) + beta[3] * low(r))
        if name == "continuous":
            return r["mean"] - (cbeta[0] + cbeta[1] * (r["wx"] or 0.0) + cbeta[2] * dogsize(r) + cbeta[3] * lowtot(r))
        return r["mean"] * (1 - (mbeta[0] + mbeta[1] * rough(r) + mbeta[2] * dog(r) + mbeta[3] * low(r)))

    buckets = [("rough weather", rough), ("dog 7+", dog), ("total<20", low)]
    hrows = []
    hres = {}
    for name in ("no correction", "additive", "continuous", "multiplicative"):
        cp = [adj(name, r) for r in hold]
        mae_b, mae_a = mean([abs(r["mean"] - r["actual"]) for r in hold]), mean([abs(p - r["actual"]) for r, p in zip(hold, cp)])
        cells = []
        for bn, bf in buckets:
            g = [(r, p) for r, p in zip(hold, cp) if bf(r)]
            cells.append("%s→%s" % (f(mean([r["mean"] - r["actual"] for r, _ in g])), f(mean([p - r["actual"] for r, p in g]))))
        hrows.append([name, f(mae_b), f(mae_a)] + cells + [sum(1 for p in cp if p < 0.0)])
        hres[name] = {"mae_before": mae_b, "mae_after": mae_a, "negatives": sum(1 for p in cp if p < 0.0),
                      "buckets": {bn: {"n": sum(1 for r in hold if bf(r)), "bias_before": mean([r["mean"] - r["actual"] for r in hold if bf(r)]),
                                       "bias_after": mean([p - r["actual"] for r, p in zip(hold, cp) if bf(r)])} for bn, bf in buckets}}
    print("\nHeld out (2026): bias per bucket before→after, and overall error (correction subtracted from the projection)")
    print(table(["Candidate", "MAE before", "MAE after", "Rough weather bias b4→aft", "Dog 7+ bias b4→aft", "Total<20 bias b4→aft", "Corrected proj < 0"], hrows))

    # ---- 1. week-blocked bootstrap SEs for the three pooled numbers, fitted on ALL 30 weeks (both seasons) ----
    # In-sample: these three describe 2025+2026 together and are NOT hold-out proof - check 2 is that.
    Xall = np.array([[1.0, float(rough(r)), float(dog(r)), float(low(r))] for r in rows])
    yall = np.array([r["mean"] - r["actual"] for r in rows])
    est, bse_b, plo, phi = _wboot(Xall, yall, [(r["season"], r["week"]) for r in rows])
    TERMS = ["Intercept", "rough weather", "underdog 7+", "total under 20"]
    print("\n1. The three numbers with week-blocked bootstrap uncertainty - all %d weeks, IN SAMPLE, %d draws of whole weeks:"
          % (len({key_sw(k) for k in base()}), nboot := 2000))
    print(table(["Term", "Estimate ± bootstrap SE", "2.5th–97.5th percentile"],
                [[TERMS[i], f(est[i]) + " ± " + f(bse_b[i]), "[" + f(plo[i]) + ", " + f(phi[i]) + "]"] for i in range(4)]))
    bootres = {"n_weeks": len({key_sw(k) for k in base()}), "draws": nboot, "seed": 20261211,
               "note": "in-sample, fitted on both seasons; row-wise SEs understate uncertainty because players in one game move together",
               "terms": {TERMS[i]: {"est": float(est[i]), "boot_se": float(bse_b[i]), "p2_5": float(plo[i]), "p97_5": float(phi[i])} for i in range(4)}}

    # ---- 2. fit-and-test in BOTH directions: a fixed correction must earn its keep whichever season taught it ----
    def _ctx_fit(name, fr):
        """Refit one candidate's coefficients on any rows, so a direction is just (fit rows, test rows)."""
        if name == "additive":
            X = np.array([[1.0, float(rough(r)), float(dog(r)), float(low(r))] for r in fr])
            yv = np.array([r["mean"] - r["actual"] for r in fr])
        elif name == "continuous":
            X = np.array([[1.0, r["wx"] or 0.0, max(0.0, -(r["line"] or 0.0)),
                           max(0.0, 20.0 - r["implied"]) if r["implied"] is not None else 0.0] for r in fr])
            yv = np.array([r["mean"] - r["actual"] for r in fr])
        else:
            X = np.array([[1.0, float(rough(r)), float(dog(r)), float(low(r))] for r in fr])
            yv = np.array([(r["mean"] - r["actual"]) / r["mean"] for r in fr])
        return np.linalg.lstsq(X, yv, rcond=None)[0]

    def _dir(name, fit_rows, ev_rows, lam=1.0, wxpos=None):
        if wxpos is None:
            coef = _ctx_fit(name, fit_rows)
            cp = [_ctx_adj(name, coef, r, lam) for r in ev_rows]
        else:
            cp = [r["mean"] - lam * wxpos.get(r["pos"], (0.0,))[0] * (r["wx"] or 0.0) for r in ev_rows]  # wxpos[pos] = (slope, se, lo, hi)
        mae_b, mae_a = mean([abs(r["mean"] - r["actual"]) for r in ev_rows]), mean([abs(p - r["actual"]) for r, p in zip(ev_rows, cp)])
        bb = {bn: [mean([r["mean"] - r["actual"] for r in ev_rows if bf(r)]),
                   mean([p - r["actual"] for r, p in zip(ev_rows, cp) if bf(r)])] for bn, bf in buckets}
        return {"mae_before": mae_b, "mae_after": mae_a, "change": mae_a - mae_b, "bias_buckets": bb,
                "negatives": sum(1 for p in cp if p < 0.0)}

    dirs = {"fit 2025 -> test 2026": (train, hold), "fit 2026 -> test 2025": (hold, train)}
    print("\n2. Fit-and-test in both directions (MAE before → after (change); bucket bias before→after in the tested season)."
          "\n   Pass = MAE does not get worse in either direction:")
    mrows, mres = [], {}
    for name in ("additive", "continuous", "multiplicative"):
        cells, ok = [], True
        mres[name] = {}
        for dn, (fr, ev) in dirs.items():
            x = _dir(name, fr, ev)
            mres[name][dn] = x
            ok = ok and x["change"] <= 0
            cells.append("%s→%s (%s); %s" % (f(x["mae_before"], 3), f(x["mae_after"], 3), sgn(x["change"], 3),
                                             "; ".join("%s %s→%s" % (bn, f(a), f(b)) for bn, (a, b) in x["bias_buckets"].items())))
        mrows.append([name] + cells + ["PASS" if ok else "fail"])
    print(table(["Candidate", "fit 2025 → test 2026", "fit 2026 → test 2025", "Pass"], mrows))

    # ---- 3. weather by position: one intercept, a separate wx slope per position ----
    # scored() drops D/ST, so DEF has no rows here at all - stated, not invented.
    def _wxfit(fr):
        wX = np.column_stack([np.ones(len(fr))] + [np.array([r["wx"] or 0.0 if r["pos"] == p else 0.0 for r in fr]) for p in POSITIONS])
        estp, sep, lop, hip = _wboot(wX, np.array([r["mean"] - r["actual"] for r in fr]), [(r["season"], r["week"]) for r in fr])
        return {p: (float(estp[i + 1]), float(sep[i + 1]), float(lop[i + 1]), float(hip[i + 1])) for i, p in enumerate(POSITIONS)}

    wx25, wx26 = _wxfit(train), _wxfit(hold)
    print("\n3. Weather by position (error on wx, one intercept, slope per position; scored() drops D/ST so DEF has no rows):")
    wrows = []
    for p in POSITIONS:
        s25, n25 = wx25[p], sum(1 for r in train if r["pos"] == p)
        s26, n26 = wx26[p], sum(1 for r in hold if r["pos"] == p)
        wrows.append([p, n25, f(s25[0]) + " ± " + f(s25[1]) + " [" + f(s25[2]) + ", " + f(s25[3]) + "]",
                      n26, f(s26[0]) + " ± " + f(s26[1]) + " [" + f(s26[2]) + ", " + f(s26[3]) + "]"])
    print(table(["Position", "n 2025", "wx slope ± boot SE [2.5–97.5] 2025", "n 2026", "wx slope ± boot SE [2.5–97.5] 2026"], wrows))
    print("   Evaluated both directions (subtract slope×wx; pass = MAE not worse either way):")
    wx_eval = {}
    for dn, (fr, ev) in dirs.items():
        x = _dir("weather-pos", fr, ev, wxpos=wx25 if fr is train else wx26)
        wx_eval[dn] = x
        print("   " + dn + ": MAE " + f(x["mae_before"], 3) + "→" + f(x["mae_after"], 3) + " (" + sgn(x["change"], 3) + "), rough-weather bias "
              + f(x["bias_buckets"]["rough weather"][0]) + "→" + f(x["bias_buckets"]["rough weather"][1])
              + ", corrected proj < 0: " + str(x["negatives"]) + " -> " + ("PASS" if x["change"] <= 0 else "fail"))
    wx_pass = all(x["change"] <= 0 for x in wx_eval.values())
    print("   DEF: no rows - scored() leaves D/ST out as in calibrate.py.")

    # ---- 4. shrunk versions: nothing replicated outright, so half strength and a fitted share get their try ----
    # (spec said "any candidate that survives check 2 or 3"; none does, so all candidates plus weather-by-position are tested.)
    def _lam_score(name, lam, wxpos=False):
        tot = 0.0
        for fr, ev in dirs.values():
            tot += _dir(name, fr, ev, lam, wxpos=(wx25 if fr is train else wx26) if wxpos else None)["change"]
        return tot / 2

    crows, cres = [], {}
    for name in ("additive", "continuous", "multiplicative", "weather-pos"):
        wp = name == "weather-pos"
        half = _lam_score(name, 0.5, wp)
        lams = {str(l): _lam_score(name, l, wp) for l in (0.0, 0.25, 0.5, 0.75, 1.0)}
        wl = min(lams, key=lams.get)
        crows.append([name, sgn(half, 3), "λ=" + wl + " (avg change " + sgn(lams[wl], 3) + ")", "all λ change MAE" if max(lams.values()) <= 0 else "not all λ help"])
        cres[name] = {"half_change": half, "lams": lams, "lambda_best": float(wl)}
    print("\n4. Shrunk versions (avg MAE change across both directions; λ chosen by leave-one-season-out, judged the same way):")
    print(table(["Candidate", "Half strength (λ=0.5)", "Best λ", "Note"], crows))
    lrows, lres = [], {}
    for name in ("additive", "continuous", "multiplicative"):
        wl = cres[name]["lambda_best"]
        cells = []
        for dn, (fr, ev) in dirs.items():
            x = _dir(name, fr, ev, wl)
            lres.setdefault(name, {})[dn] = {"lambda": wl, **{k: x[k] for k in ("mae_before", "mae_after", "change", "bias_buckets")}}
            cells.append(dn + ": " + "; ".join("%s %s→%s" % (bn, f(a), f(b)) for bn, (a, b) in x["bias_buckets"].items()))
        lrows.append([name, "λ=" + str(wl)] + cells)
    print(table(["Candidate", "λ", "fit 2025 → test 2026 bucket biases", "fit 2026 → test 2025 bucket biases"], lrows))

    # ---- 5. pooled per-position weather slopes, both seasons together ----
    # One season's slopes borrow that season's weather (RB flipped sign 2025 vs 2026); the pooled fit is what a
    # correction would carry. The mean >= 8 column asks whether the same slope belongs on a 4-point bench row and
    # a 20-point starter - the site only ever applies it to projections near and above a league starter's floor.
    wxpool, wxstart = _wxfit(rows), _wxfit([r for r in rows if r["mean"] >= 8])
    npool = {p: sum(1 for r in rows if r["pos"] == p) for p in POSITIONS}
    nstart = {p: sum(1 for r in rows if r["mean"] >= 8 and r["pos"] == p) for p in POSITIONS}
    print("\n5. Pooled per-position weather slopes, all 30 weeks together (week-blocked bootstrap, 2000 draws, seed 20261211;"
          "\n   mean >= 8 ≈ a league starter's projection - bench rows shown separately for the same reason):")
    prows5 = [[p, npool[p], f(wxpool[p][0]) + " ± " + f(wxpool[p][1]) + " [" + f(wxpool[p][2]) + ", " + f(wxpool[p][3]) + "]",
               nstart[p], f(wxstart[p][0]) + " ± " + f(wxstart[p][1]) + " [" + f(wxstart[p][2]) + ", " + f(wxstart[p][3]) + "]"] for p in POSITIONS]
    print(table(["Position", "n all weeks", "wx slope ± boot SE [95%]", "n mean ≥ 8", "wx slope ± boot SE [95%]"], prows5))
    print("   DEF: no rows - scored() leaves D/ST out as in calibrate.py.")

    # ---- 6. trained or classic per row: the replay rows cannot say ----
    # Checked 2026-12-11: a row carries mean, sd, mIf, sdIf, pPlay, base, proj, projPart, mult, pos, team, opp, home, covered,
    # wx, line, implied, role (a depth-chart role: '', reduced, expanded, backup - not trained/classic), doubt, form, cur,
    # prior, moved, n, prev, inj, ros, fut, newStaff (driver.html rowsOf lines 143-146). None records where the number came
    # from; trained vs classic is a whole-config setting (section trained replays them as separate configs). The split is
    # on record as absent rather than forgotten; a fixtures-ml replay flagging rows would be needed to fit the two groups.
    print("\n6. Trained or classic per row: NOT DISTINGUISHABLE in the replay rows - configs.base.rows[pid] carries no key"
          " saying where a projection came from (checked every key of all 12144 rows and driver.html rowsOf); recorded as"
          " trained_split in the JSON.\n   Per-position weather slopes cannot be refit by trained/classic from this file.")
    save("ctxfit", {"train_n": len(train), "train_multi_bucket": two, "hold_n": len(hold),
                    "additive": {"coef": beta, "se": bse}, "continuous": {"coef": cbeta, "se": cse},
                    "multiplicative": {"coef": mbeta, "se": mse}, "by_position": posres, "heldout_2026": hres,
                    "boot_pooled": bootres, "both_directions": mres, "weather_by_position": {"slopes_2025": wx25, "slopes_2026": wx26, "eval": wx_eval, "pass": wx_pass},
                    "shrunk": cres, "lambda_buckets": lres,
                    "pooled_weather_positions": {"all": {"n": npool, "slopes": wxpool}, "starters_mean_ge_8": {"n": nstart, "slopes": wxstart}},
                    "trained_split": "not recorded in the replay rows"})


# ---------- what the LIVE projections users actually see still miss in rough weather ----------
# Developer command, not something CI runs, and not part of `all` (it reads the committed forecasts/ folder, not only
# the replay output). The page shows the trained model's numbers whenever the model ran, so the weather correction
# about to be pasted into index.html must be measured against what users were shown, not only against the classic
# replay: join the site's own frozen pregame files (forecasts/, the ones calibrate.py:112 scores) to the fixture
# weather and the box scores, with the classic-path rows of the same weeks beside them. Bias = projection - actual
# (positive = projected too high) and the three buckets are ctxfit's; a week counts once its fixtures and actuals are
# on disk - only a played week can be judged. See out/results/wxlive.json.
# Three formulas come EXACTLY from index.html and must stay in step with it: wxLoad (:1942-1946); covered = s => !!s
# && s.roof !== 'open' over siteOf's STADIUMS lookup (:1884 and :1880, table at :1100 - a dome or a retractable roof
# counts as covered); implied(g, T) (:1874). A covered game carries weather 0, exactly like driver.html:140.


def _wx_roofs():
    """team -> roof, parsed out of the STADIUMS table; siteOf (index.html:1880) looks every game's site up by its home
    team, so that is the only key needed (no neutral-site venue appears in the 2026 fixtures)."""
    body = open(os.path.join(HERE, "..", "..", "index.html"), encoding="utf-8").read().split("const STADIUMS = {", 1)[1].split("};", 1)[0]
    return {t: roof for t, roof in re.findall(r"([A-Z]{2,3}): \['[^']*', [-\d.]+, [-\d.]+, '(\w+)'\]", body)}


def _wx_load(w):
    """wxLoad verbatim from index.html:1942-1946 (cl = the page's own clamp)."""
    if not w:
        return None
    cl = lambda x, a, b: max(a, min(b, x))
    ew = (w.get("wind") or 0) + 0.25 * max(0, (w.get("gust") or 0) - (w.get("wind") or 0))
    prob = w.get("prob")
    likely = 0.5 + 0.5 * min(1.0, prob / 60) if prob is not None else 1.0
    return {"wind": cl((ew - 10) / 10, 0, 1.5), "rain": cl((w.get("rain") or 0) / 0.25, 0, 1.2) * likely,
            "snow": cl((w.get("snow") or 0) / 0.5, 0, 1.2), "cold": cl((32 - w["t"]) / 20, 0, 1) if w.get("t") is not None else 0}


def _wx_ctx(fx, roofs):
    """team -> wx load, that team's line, implied team total, covered, for one fixture week: implied is index.html:1874
    reproduced (a null line counts as 0 there too), covered games carry wx 0 like driver.html:140. Note: live rows take
    the "total under 20" bucket from the implied TEAM total here, classic rows from driver.html's implied for the
    PLAYER - each path's own number, as the probe this comes from had them."""
    out = {}
    for g in fx["games"]:
        L = _wx_load(fx.get("wx", {}).get(g["id"]))
        load = sum(L.values()) if L else 0.0
        covered = roofs.get(g["home"], "open") != "open"
        for t in (g["home"], g["away"]):
            line = None if not g.get("fav") else (g["line"] if g["fav"] == t else -(g["line"] or 0))
            ou, ln = g.get("ou"), (g.get("line") or 0)
            imp = None if ou is None else (ou / 2 if not g.get("fav") else ((ou + ln) / 2 if g["fav"] == t else (ou - ln) / 2))
            out[t] = {"wx": 0.0 if covered else load, "line": line, "implied": imp, "covered": covered}
    return out


def _wx_weeks():
    """(usable week keys, forecast files found): a week is usable once its fixtures and actuals are both on disk."""
    files = sorted(glob.glob(os.path.join(HERE, "..", "..", "forecasts", "*-w*.json")))
    keys = [k for p in files for k in [os.path.basename(p)[:-5]]
            if os.path.exists(os.path.join(OUT, "fixtures", "%d-w%02d.json" % key_sw(k))) and actuals(*key_sw(k))]
    return keys, len(files)


def _wx_live(keys):
    """Player-weeks from the site's own frozen forecasts, filtered as scored() and calibrate.py filter: he played, an
    ordinary position, projected 3+ (MIN_MEAN). players[pid] = [mean, sd, base, sleeper_projection, made_iso,
    chance_played] (calibrate.py:112); the mean is the number the user was shown that week."""
    rows = []
    for key in keys:
        s, w = key_sw(key)
        book = json.load(open(os.path.join(HERE, "..", "..", "forecasts", key + ".json"), encoding="utf-8"))
        fx = json.load(open(os.path.join(OUT, "fixtures", "%d-w%02d.json" % (s, w)), encoding="utf-8"))
        ctx, act = _wx_ctx(fx, _wx_roofs()), actuals(s, w)
        for pid, v in book["players"].items():
            a = act["P"].get(pid)
            c = ctx.get(a[2]) if a and a[1] in POSITIONS else None
            if c and v[0] is not None and v[1] is not None and v[0] >= calibrate.MIN_MEAN:
                rows.append(dict(c, key=key, pid=pid, pos=a[1], mean=v[0], actual=a[0]))
    return rows


def _wx_classic(keys):
    """The replay's classic-path rows for the same weeks: configs.base.rows[pid], whose mean/wx/line/implied/covered
    are the page's own numbers (driver.html rowsOf); same filter as _wx_live."""
    rows = []
    for ln in open(os.path.join(OUT, "replay", "baseline.jsonl"), encoding="utf-8"):
        r = json.loads(ln)
        if r["key"] not in keys or "error" in r:
            continue
        act = actuals(*key_sw(r["key"]))
        for pid, v in r["configs"]["base"]["rows"].items():
            a = act["P"].get(pid)
            if not a or v["pos"] not in POSITIONS or v.get("mean") is None or v["mean"] < calibrate.MIN_MEAN:
                continue
            rows.append({"key": r["key"], "pid": pid, "pos": v["pos"], "mean": v["mean"], "actual": a[0], "wx": v.get("wx") or 0.0,
                         "line": v.get("line"), "implied": v["implied"], "covered": bool(v.get("covered"))})
    return rows


def _wx_stats(rows):
    """n, overall bias and MAE, then the bias inside ctxfit's three buckets - rough = outdoor with wx load >= 0.3."""
    buckets = [lambda r: (not r["covered"]) and (r["wx"] or 0) >= 0.3,          # the sec_ctxfit lambdas, verbatim
               lambda r: r["line"] is not None and r["line"] <= -7,
               lambda r: r["implied"] is not None and r["implied"] < 20]
    e = [r["mean"] - r["actual"] for r in rows]
    return {"n": len(rows), "bias": mean(e), "mae": mean([abs(x) for x in e]),
            "buckets": [{"bias": mean([r["mean"] - r["actual"] for r in rows if b(r)]), "n": sum(1 for r in rows if b(r))} for b in buckets]}


def _wx_fit(rows):
    """One intercept plus one weather slope per position (rows of other positions carry 0 there) - ctxfit part 3's
    recipe and _wboot's: week-blocked bootstrap, 2000 draws, seed 20261211, whole fixture weeks resampled."""
    X = np.column_stack([np.ones(len(rows))] + [np.array([r["wx"] or 0.0 if r["pos"] == p else 0.0 for r in rows]) for p in POSITIONS])
    est, sd, lo, hi = _wboot(X, np.array([r["mean"] - r["actual"] for r in rows]), [r["key"] for r in rows])
    nb = {p: sum(1 for r in rows if r["pos"] == p) for p in POSITIONS}
    cell = lambda i: {"slope": float(est[i + 1]), "se": float(sd[i + 1]), "lo": float(lo[i + 1]), "hi": float(hi[i + 1]), "n": nb[POSITIONS[i]]}
    return {"intercept": float(est[0]), **{p: cell(i) for i, p in enumerate(POSITIONS)}}


def sec_wxlive():
    keys, found = _wx_weeks()
    live, cls = _wx_live(keys), _wx_classic(set(keys))
    print("### What the site's LIVE projections still miss in rough weather\n")
    print("Live = the number users were shown (forecasts/, the trained model whenever it ran); classic = the replay's "
          "base rows for the same %d weeks.\n" % len(keys))
    def brow(tag, rows):
        st = _wx_stats(rows)
        return [tag, st["n"], f(st["bias"]), f(st["mae"], 3)] + [f(b["bias"]) + " (n " + str(b["n"]) + ")" for b in st["buckets"]]
    print(table(["Rows", "Player-weeks", "Bias", "MAE", "Rough wx (outdoors, load >= 0.3)", "Underdog 7+", "Team total under 20"],
                [brow("live (what users saw)", live), brow("classic path", cls)]))
    sl, sc = _wx_fit(live), _wx_fit(cls)
    print("\nWeather slope in points per unit of wx load, one intercept per fit, week-blocked bootstrap (2000 draws, seed 20261211):")
    print("   intercept: live " + f(sl["intercept"]) + ", classic " + f(sc["intercept"]))
    cell = lambda s, p: f(s[p]["slope"]) + " ± " + f(s[p]["se"]) + " [" + f(s[p]["lo"]) + ", " + f(s[p]["hi"]) + "]"
    print(table(["Position", "live wx slope ± boot SE [95%]", "live n", "classic wx slope ± boot SE [95%]", "classic n"],
                [[p, cell(sl, p), sl[p]["n"], cell(sc, p), sc[p]["n"]] for p in POSITIONS]))
    print("   D and DEF: no rows - defences' scores sit in actuals' D dict, not P, and scored()/calibrate.py drop D/ST;"
          " nothing is fitted or invented for them.")

    # Which live rows the trained model actually supplied: the classic path passes its own projection through
    # untouched and driver.html rowsOf rounds every mean to 2 dp, so a live mean equal to the classic mean of the same
    # player-week (within 0.05, well above 2-dp rounding) came from the classic path - backups, kickers and the like -
    # and one that differs by more came from the trained model. That is the assumption; no file flags the source
    # per row (ctxfit part 6 checked every key of the replay rows).
    cmap = {(r["key"], r["pid"]): r["mean"] for r in cls}
    sup = [r for r in live if abs(r["mean"] - cmap.get((r["key"], r["pid"]), r["mean"] + 99.0)) > 0.05]
    ss = _wx_fit(sup)
    print("\nTrained-supplied live rows only (mean differs from the classic row for the same player-week by > 0.05):")
    print("   intercept " + f(ss["intercept"]) + "; " + str(len(sup)) + " of " + str(len(live)) + " live rows are trained-supplied.")
    print(table(["Position", "wx slope ± boot SE [95%]", "n"], [[p, cell(ss, p), ss[p]["n"]] for p in POSITIONS]))
    print("\nWeeks used: " + (", ".join(keys) if keys else "NONE - the forecasts folder looks stale or empty") + ".")
    print("Live forecast files found: %d, of which %d usable (a week needs its fixtures and actuals on disk to be judged)." % (found, len(keys)))
    save("wxlive", {"weeks": keys, "forecast_files": found,
                    "live": {"stats": _wx_stats(live), "fit": sl}, "classic": {"stats": _wx_stats(cls), "fit": sc},
                    "trained_supplied": {"note": "a live row whose mean differs from the classic row of the same player-week by > 0.05 "
                                                 "came from the trained model; equal means came from the classic path (driver.html rounds to 2 dp)",
                                         "n": len(sup), "fit": ss}})


def sec_spread():
    rows = [r for r in scored() if r["mean"] >= calibrate.MIN_MEAN and r["sd"]]
    print("### Is the likely range the right width?\n")
    out, res = [], {}
    for name, g in [("All", rows)] + [(p, [r for r in rows if r["pos"] == p]) for p in POSITIONS]:
        z = [(r["actual"] - r["mean"]) / r["sd"] for r in g]
        az = sorted(abs(x) for x in z)
        med = az[len(az) // 2]
        cover = {k: mean([1 if abs(x) <= q else 0 for x in z]) for k, q in (("50", 0.674), ("80", 1.2816), ("90", 1.645))}
        sd_pred = mean([r["sd"] for r in g])
        sd_obs = statistics.pstdev([r["actual"] - r["mean"] for r in g])
        below = mean([1 if r["actual"] < r["mean"] - 0.674 * r["sd"] else 0 for r in g])
        above = mean([1 if r["actual"] > r["mean"] + 0.674 * r["sd"] else 0 for r in g])
        out.append([name, len(g), f(sd_pred), f(sd_obs), f(cover["50"] * 100, 1) + "%", f(cover["80"] * 100, 1) + "%", f(cover["90"] * 100, 1) + "%",
                    f(below * 100, 1) + "%", f(above * 100, 1) + "%", f(med / 0.674)])
        res[name] = {"n": len(g), "sd_pred": sd_pred, "sd_obs": sd_obs, "cover": cover, "below": below, "above": above, "scale": med / 0.674}
    print(table(["Group", "n", "Avg predicted sd", "Observed sd of misses", "Inside 50% range", "Inside 80%", "Inside 90%",
                 "Below range", "Above range", "sd scale for 50%"], out))
    print("\n(The 'sd scale' is how much wider the range would need to be for half of scores to land inside it. "
          "Ranges are clipped at 0 here, unlike calibrate.py's coverage50 which also clips the low end at 0.)")
    save("spread", res)


# ---------- rest-of-season values (what Waivers uses) ----------
def ros_pairs(rep=None, cfg="base", lite=False):
    """(row, k, predicted, actual) for each future week k=1..4 with a positive value and a result."""
    rep = rep or base()
    b = base()
    out = []
    for key, r in sorted(rep.items()):
        if "error" in r:
            continue
        s, w = key_sw(key)
        rows = r["configs"][cfg]["rows"]
        brows = b[key]["configs"]["base"]["rows"]
        for pid, x in rows.items():
            bx = brows.get(pid)
            if not bx or bx["pos"] == "DEF":
                continue
            fut = x[3:] if lite else x["fut"]
            for k, v in enumerate(fut, start=1):
                if v is None or v <= 0 or (bx["fut"][k - 1] or 0) <= 0:
                    continue
                a = pts_of(s, w + k, pid)
                if a is None:
                    continue
                out.append((bx, k, v, a, s, w))
    return out


def sec_ros():
    pr = ros_pairs()
    print("### Rest-of-season values (Waivers) vs. what the player scored in each of the next four weeks\n")
    head = ["Group", "n", "MAE", "Bias (value - actual)", "±"]
    groups = [("All", pr)] + [(p, [x for x in pr if x[0]["pos"] == p]) for p in POSITIONS]
    groups += [(f"{k} week{'s' if k > 1 else ''} ahead", [x for x in pr if x[1] == k]) for k in (1, 2, 3, 4)]
    groups += [("Slow start flagged (projDoubt)", [x for x in pr if x[0]["doubt"]]),
               ("Bigger role (expanded)", [x for x in pr if x[0]["role"] == "expanded"]),
               ("Smaller role (reduced)", [x for x in pr if x[0]["role"] == "reduced"]),
               ("Changed teams since last season", [x for x in pr if x[0]["moved"]]),
               ("Projection 1.6x+ his form, no flag", [x for x in pr if not x[0]["role"] and not x[0]["doubt"] and x[0]["proj"] and x[0]["form"] and x[0]["proj"] > 1.6 * x[0]["form"]]),
               ("Projection under half his form, no flag", [x for x in pr if not x[0]["role"] and x[0]["proj"] and x[0]["form"] and x[0]["proj"] < 0.5 * x[0]["form"]])]
    out, res = [], {}
    for name, g in groups:
        d = [v - a for _, _, v, a, _, _ in g]
        out.append([name, len(g), f(mean([abs(x) for x in d])), f(mean(d)), f(se(d))])
        res[name] = {"n": len(g), "mae": mean([abs(x) for x in d]), "bias": mean(d)}
    print(table(head, out))
    save("ros", res)


# ---------- waiver audit: predicted window gain vs. realized lineup gain ----------
SLOTS = [("QB", {"QB"}), ("RB", {"RB"}), ("RB", {"RB"}), ("WR", {"WR"}), ("WR", {"WR"}), ("TE", {"TE"}), ("FLEX", {"RB", "WR", "TE"}),
         ("D/ST", {"DEF"}), ("K", {"K"})]
_fx, _owned = {}, {}


def fixture(s, w):
    k = (s, w)
    if k not in _fx:
        p = os.path.join(OUT, "fixtures", "%d-w%02d.json" % (s, w))
        _fx[k] = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else None
        _owned[k] = set(replay.owned_proxy(_fx[k])) if _fx[k] else set()
    return _fx[k]


def lineup_points(ids, s, w, rep=None, cfg="base", stream=True):
    """Points the lineup scores in week w when set by that week's forecasts (the fixture's replay): the best forecast
    at each slot, flex last; a slot nobody on the roster can fill goes to the streamer (third-best free agent by
    forecast at the position, as computeWaivers assumes from next week on; stream=False leaves it empty, as
    computeWaivers does for the week the move is made). None when that week wasn't replayed or has no results."""
    rep = rep or base()
    key = "%d-w%02d" % (s, w)
    if key not in rep or "error" in rep[key] or not actuals(s, w):
        return None
    rows = rep[key]["configs"][cfg]["rows"]
    fixture(s, w)
    owned = _owned[(s, w)]
    cand = sorted((x["mean"], pid) for pid, x in rows.items() if pid in ids)
    cand.reverse()
    used, total = set(), 0.0
    order = [i for i, sl in enumerate(SLOTS) if sl[0] != "FLEX"] + [i for i, sl in enumerate(SLOTS) if sl[0] == "FLEX"]
    for i in order:
        elig = SLOTS[i][1]
        pick = next((pid for m, pid in cand if pid not in used and rows[pid]["pos"] in elig), None)
        if pick is None:
            if not stream:
                continue
            pool = sorted(((x["mean"], pid) for pid, x in rows.items() if x["pos"] in elig and pid not in owned and pid not in ids), reverse=True)
            if pool:
                total += pts_of(s, w, pool[min(2, len(pool) - 1)][1]) or 0
            continue
        used.add(pick)
        total += pts_of(s, w, pick) or 0
    return total


def audit_moves(rep=None, cfg="base", only_best=True):
    rep = rep or base()
    out = []
    for key, r in sorted(rep.items()):
        if "error" in r or "waivers" not in r["configs"][cfg]:
            continue
        s, w = key_sw(key)
        for rk, W in r["configs"][cfg]["waivers"].items():
            idx = [W["best"]] if only_best else [i for i, m in enumerate(W["moves"]) if not m["marginal"]]
            for i in idx:
                if i is None or i < 0:
                    continue
                m = W["moves"][i]
                before = set(W["roster"])
                after = (before - {m["d"]}) | {m["f"]}
                pred, predL, real, weeks = 0.0, 0.0, 0.0, []
                for j, wk in enumerate(m["weeks"]):
                    st = wk != w   # the week of the move itself has no streamer, as in computeWaivers
                    a, b = lineup_points(after, s, wk, rep, cfg, st), lineup_points(before, s, wk, rep, cfg, st)
                    if a is None or b is None:
                        continue
                    pred += m["per"][j]; predL += m["perL"][j]; real += a - b; weeks.append(wk)
                if not weeks:
                    continue
                fl = m["flags"]
                big = (fl["prev"] or 0) >= 10 or (fl["proj"] or 0) >= 10
                slow = bool(fl["doubt"]) or (fl["n"] >= 2 and fl["proj"] and fl["cur"] is not None and fl["cur"] < 0.6 * fl["proj"])
                borrowed = bool(fl["bump"]) or fl["role"] == "expanded" or bool(fl["fill"])
                out.append({"key": key, "season": s, "week": w, "roster": rk, "add": m["name"], "pos": m["pos"], "team": m["team"], "drop": m["dname"],
                            "pred": pred, "predL": predL, "real": real, "nweeks": len(weeks), "H": m["H"], "hz": m["hz"], "why": m["why"], "flags": fl,
                            "big": big, "slow": slow, "moved": fl["moved"], "borrowed": borrowed, "f": m["f"]})
    return out


def corr(x, y):
    if len(x) < 3:
        return None
    mx, my = mean(x), mean(y)
    sx, sy = math.sqrt(sum((a - mx) ** 2 for a in x)), math.sqrt(sum((b - my) ** 2 for b in y))
    return sum((a - mx) * (b - my) for a, b in zip(x, y)) / (sx * sy) if sx and sy else None


def slope(x, y):
    mx, my = mean(x), mean(y)
    v = sum((a - mx) ** 2 for a in x)
    return sum((a - mx) * (b - my) for a, b in zip(x, y)) / v if v else None


def audit_summary(moves):
    if not moves:
        return {"n": 0}
    p, q, rl = [m["pred"] for m in moves], [m["predL"] for m in moves], [m["real"] for m in moves]
    return {"n": len(moves), "pred": mean(p), "predL": mean(q), "real": mean(rl), "real_se": se(rl), "hit": mean([1 if x > 0 else 0 for x in rl]),
            "corr": corr(p, rl), "slope": slope(p, rl), "per_week_pred": sum(p) / sum(m["nweeks"] for m in moves),
            "per_week_real": sum(rl) / sum(m["nweeks"] for m in moves)}


def sec_waivers(rep=None, cfg="base", label="baseline", quiet=False):
    best = audit_moves(rep, cfg, True)
    allm = audit_moves(rep, cfg, False)
    res = {"best": audit_summary(best), "all": audit_summary(allm)}
    groups = [("Best moves, all", best), ("Best moves, 2025", [m for m in best if m["season"] == 2025]),
              ("Best moves, 2026 (held out)", [m for m in best if m["season"] == 2026])]
    groups += [("Best moves, reviewer's roster (A)", [m for m in best if m["roster"] == "A"]),
               ("Best moves, drafted rosters (B-M)", [m for m in best if m["roster"] != "A"])]
    groups += [(f"Best moves adding a {p}", [m for m in best if m["pos"] == p]) for p in ["QB", "RB", "WR", "TE", "K", "DEF"]]
    groups += [("Big name (10+ pts/g last season or projected)", [m for m in best if m["big"]]),
               ("Slow start (flagged, or under 60% of projection)", [m for m in best if m["slow"]]),
               ("Changed teams", [m for m in best if m["moved"]]),
               ("Borrowed role (injured teammate)", [m for m in best if m["borrowed"]]),
               ("Big name + slow start", [m for m in best if m["big"] and m["slow"]]),
               ("None of those", [m for m in best if not (m["big"] or m["slow"] or m["moved"] or m["borrowed"])]),
               ("Every non-marginal move listed", allm)]
    res["groups"] = {g: audit_summary(x) for g, x in groups}
    if quiet:
        return res, best
    print(f"### Waivers: predicted gain vs. realized lineup gain ({label})\n")
    print(table(["Group", "Moves", "Predicted (shown)", "Predicted, lineup only", "Realized", "±", "Realized > 0", "Correlation", "Slope"],
                [[g, s_["n"], f(s_.get("pred"), 1), f(s_.get("predL"), 1), f(s_.get("real"), 1), f(s_.get("real_se"), 1),
                  f((s_.get("hit") or 0) * 100, 0) + "%", f(s_.get("corr")), f(s_.get("slope"))] for g, s_ in [(g, audit_summary(x)) for g, x in groups]]))
    # the 15 worst misses: one per roster and player (a fixed roster gets the same advice for several weeks)
    seen, worst = set(), []
    for m in sorted(best, key=lambda m: m["real"] - m["pred"]):
        k = (m["roster"], m["f"], m["season"])
        if k in seen:
            continue
        seen.add(k)
        worst.append(m)
        if len(worst) == 15:
            break
    print("\nThe 15 worst misses among Best moves (one per roster and player):\n")
    print(table(["Week", "Roster", "Add", "Drop", "Predicted", "Realized", "Flags", "Reason the model gave"],
                [[m["key"], m["roster"], f"{m['add']} ({m['pos']}, {m['team']})", m["drop"] or "–", f(m["pred"], 1), f(m["real"], 1),
                  ", ".join(x for x, on in (("big name", m["big"]), ("slow start", m["slow"]), ("team change", m["moved"]), ("borrowed role", m["borrowed"])) if on) or "–",
                  m["why"].replace("|", "/")[:220]] for m in worst]))
    res["worst"] = worst
    save("waivers" if label == "baseline" else "waivers-" + label, res)
    return res, best


# ---------- constant sweeps ----------
def sweep_metrics(rep, cfg):
    """Weekly MAE and rest-of-season MAE for a config, on the baseline's scored set, by split."""
    b = base()
    out = {}
    for key, r in rep.items():
        if "error" in r or key not in b:
            continue
        s, w = key_sw(key)
        brows = b[key]["configs"]["base"]["rows"]
        rows = r["configs"][cfg]["rows"]
        half = "2026" if s == 2026 else ("2025a" if w <= 10 else "2025b")
        for pid, x in rows.items():
            bx = brows.get(pid)
            if not bx or bx["pos"] == "DEF" or bx["mean"] < calibrate.MIN_MEAN:
                continue
            a = pts_of(s, w, pid)
            if a is not None:
                o = out.setdefault(half, {"wk": [], "wkA": [], "ros": [], "z": []})
                o["wk"].append(abs(x[0] - a))
                if abs(x[0] - bx["mean"]) > 0.05:
                    o["wkA"].append((abs(x[0] - a), abs(bx["mean"] - a)))
                if x[1]:
                    o["z"].append((x[0], x[1], a, bx["pos"], (s, w)))
            for k, v in enumerate(x[3:], start=1):
                if v is None or v <= 0 or (bx["fut"][k - 1] or 0) <= 0:
                    continue
                a2 = pts_of(s, w + k, pid)
                if a2 is not None:
                    out.setdefault(half, {"wk": [], "wkA": [], "ros": [], "z": []})["ros"].append(abs(v - a2))
    return out


def sec_sweep(name="sweep"):
    rep = replay.load(name)
    cfgs = list(next(iter(rep.values()))["configs"].keys())
    rows, res = [], {}
    basem = sweep_metrics(rep, "base")
    for c in cfgs:
        m = sweep_metrics(rep, c)
        def mae(h, k):
            return mean(m.get(h, {}).get(k, [])) if h != "2025" else mean(m.get("2025a", {}).get(k, []) + m.get("2025b", {}).get(k, []))
        def d(h, k):
            a, b_ = mae(h, k), (mean(basem.get(h, {}).get(k, [])) if h != "2025" else mean(basem.get("2025a", {}).get(k, []) + basem.get("2025b", {}).get(k, [])))
            return a - b_ if a is not None and b_ is not None else None
        aff = m.get("2025a", {}).get("wkA", []) + m.get("2025b", {}).get("wkA", [])
        cov = {}
        for h in ("2025", "2026"):
            z = m.get("2025a", {}).get("z", []) + m.get("2025b", {}).get("z", []) if h == "2025" else m.get("2026", {}).get("z", [])
            e = calibrate.evaluate([{"week": wk, "pos": p, "mean": mu, "sd": sd, "sleeper": None, "actual": a} for mu, sd, a, p, wk in z])
            cov[h] = e
        res[c] = {"wk": {h: mae(h, "wk") for h in ("2025", "2025a", "2025b", "2026")}, "ros": {h: mae(h, "ros") for h in ("2025", "2025a", "2025b", "2026")},
                  "affected": len(aff), "affected_gain": mean([b_ - a for a, b_ in aff]) if aff else None,
                  "cov": {h: cov[h]["coverage50"] if cov[h] else None for h in cov}, "brier": {h: cov[h]["pairs"]["brier"] if cov[h] else None for h in cov}}
        rows.append([c, f(d("2025", "wk"), 3), f(d("2025a", "wk"), 3), f(d("2025b", "wk"), 3), f(d("2026", "wk"), 3),
                     f(d("2025", "ros"), 3), f(d("2025a", "ros"), 3), f(d("2025b", "ros"), 3), f(d("2026", "ros"), 3), len(aff),
                     f(res[c]["affected_gain"], 2), f((cov["2025"] or {}).get("coverage50", 0) * 100, 1), f((cov["2025"] or {}).get("pairs", {}).get("brier"), 4)])
    print(f"### Constant sweeps ({name}): change in MAE vs. the shipped model (negative = better)\n")
    print("Baseline MAE: weekly 2025 " + f(res["base"]["wk"]["2025"], 3) + ", 2026 " + f(res["base"]["wk"]["2026"], 3) +
          "; rest of season 2025 " + f(res["base"]["ros"]["2025"], 3) + ", 2026 " + f(res["base"]["ros"]["2026"], 3) + "\n")
    print(table(["Config", "Weekly 2025", "2025 wk2-10", "2025 wk11-18", "Weekly 2026 (held out)", "ROS 2025", "ROS wk2-10", "ROS wk11-18",
                 "ROS 2026 (held out)", "Player-weeks changed", "Avg gain where changed", "Coverage 2025 %", "Brier 2025"], rows))
    save(name, res)


# ---------- does recent usage predict next week better than recent points? ----------
def sec_usage():
    """Per player-week (3+ earlier games this season): last-3-game average of PPR points vs. of usage-implied points
    (targets, carries, pass attempts, snap share, fitted per position on 2025 weeks 1-9), predicting the next game."""
    seasons = {2025: range(1, 19), 2026: range(1, 5)}
    games = {}
    for s, wks in seasons.items():
        for w in wks:
            a = actuals(s, w)
            if not a:
                continue
            for pid, x in a["P"].items():
                pts, pos, tm, opp, tgt, ra, snp, tsnp, rec, patt = x[:10]
                games.setdefault((s, pid), []).append({"w": w, "pos": pos, "pts": pts, "tgt": tgt, "ra": ra, "pa": patt, "snap": (snp / tsnp) if tsnp else None})
    feats = lambda g: [1.0, g["tgt"], g["ra"], g["pa"], g["snap"] or 0.0]
    # fit expected points per game from same-game usage, per position (least squares), on 2025 weeks 1-9
    coef = {}
    for p in ("QB", "RB", "WR", "TE"):
        X, y = [], []
        for (s, pid), gl in games.items():
            for g in gl:
                if s == 2025 and g["w"] <= 9 and g["pos"] == p:
                    X.append(feats(g)); y.append(g["pts"])
        coef[p] = lstsq(X, y)
    xfp = lambda g: sum(c * v for c, v in zip(coef[g["pos"]], feats(g))) if g["pos"] in coef else None
    # base model forecasts for the same player-weeks, to see whether usage adds anything to Benny's own number
    b = base()
    model = {}
    for key, r in b.items():
        if "error" in r:
            continue
        s, w = key_sw(key)
        for pid, x in r["configs"]["base"]["rows"].items():
            model[(s, w, pid)] = (x["mean"], x["proj"], x["form"])
    recs = []
    for (s, pid), gl in games.items():
        gl.sort(key=lambda g: g["w"])
        for i in range(3, len(gl)):
            g, prev = gl[i], gl[i - 3:i]
            if g["pos"] not in coef:
                continue
            fp = mean([x["pts"] for x in prev])
            xu = mean([xfp(x) for x in prev])
            mm = model.get((s, g["w"], pid))
            recs.append({"s": s, "w": g["w"], "pos": g["pos"], "y": g["pts"], "fp": fp, "xu": xu, "model": mm[0] if mm else None,
                         "proj": mm[1] if mm else None})
    test = lambda r: r["s"] == 2026 or r["w"] >= 10
    out, res = [], {}
    for p in ("All", "QB", "RB", "WR", "TE"):
        g = [r for r in recs if test(r) and (p == "All" or r["pos"] == p)]
        if not g:
            continue
        # best single-variable linear fit of next-game points on each predictor, fitted on the training weeks
        tr = [r for r in recs if not test(r) and (p == "All" or r["pos"] == p)]
        res_p = {}
        for k in ("fp", "xu"):
            c = lstsq([[1.0, r[k]] for r in tr], [r["y"] for r in tr])
            pred = [c[0] + c[1] * r[k] for r in g]
            res_p[k] = (mean([abs(a - r["y"]) for a, r in zip(pred, g)]), corr([r[k] for r in g], [r["y"] for r in g]))
        c = lstsq([[1.0, r["fp"], r["xu"]] for r in tr], [r["y"] for r in tr])
        both = mean([abs(c[0] + c[1] * r["fp"] + c[2] * r["xu"] - r["y"]) for r in g])
        # added to Benny's forecast: residual on (usage - points) gap
        gm = [r for r in g if r["model"] is not None]
        trm = [r for r in tr if r["model"] is not None]
        cm = lstsq([[1.0, r["model"], r["xu"] - r["fp"]] for r in trm], [r["y"] for r in trm]) if trm else None
        mae_model = mean([abs(r["model"] - r["y"]) for r in gm])
        mae_mu = mean([abs(cm[0] + cm[1] * r["model"] + cm[2] * (r["xu"] - r["fp"]) - r["y"]) for r in gm]) if cm else None
        cm0 = lstsq([[1.0, r["model"]] for r in trm], [r["y"] for r in trm]) if trm else None
        mae_m0 = mean([abs(cm0[0] + cm0[1] * r["model"] - r["y"]) for r in gm]) if cm0 else None
        out.append([p, len(g), f(res_p["fp"][0]), f(res_p["fp"][1]), f(res_p["xu"][0]), f(res_p["xu"][1]), f(both), f(mae_model), f(mae_m0), f(mae_mu),
                    f(cm[2], 3) if cm else "–"])
        res[p] = {"n": len(g), "mae_points": res_p["fp"][0], "corr_points": res_p["fp"][1], "mae_usage": res_p["xu"][0], "corr_usage": res_p["xu"][1],
                  "mae_both": both, "mae_model": mae_model, "mae_model_refit": mae_m0, "mae_model_plus_usage": mae_mu, "usage_gap_coef": cm[2] if cm else None}
    print("### Recent usage vs. recent points as a predictor of the next game (test: 2025 wk 10-18 + 2026)\n")
    print(table(["Position", "n", "MAE last-3 points", "Corr", "MAE last-3 usage", "Corr", "MAE both", "MAE Benny", "MAE Benny (refit)",
                 "MAE Benny + usage gap", "Usage-gap coefficient"], out))
    print("\nUsage coefficients (pts per game = a + b·targets + c·carries + d·pass attempts + e·snap share), fitted on 2025 wk 1-9:")
    print(table(["Pos", "a", "targets", "carries", "pass att", "snap share"], [[p] + [f(x, 3) for x in coef[p]] for p in coef]))
    res["coef"] = coef
    # the same fit without snap share, which the page's weekly rows don't carry: what an in-model test can use (formOf).
    # QBs on carries and pass attempts, everyone else on targets and carries (a QB's rare catch or a back's rare pass
    # only adds noise). Stored as [a, per target, per carry, per pass attempt].
    coef4 = {}
    for p in ("QB", "RB", "WR", "TE"):
        X, y = [], []
        for (s, pid), gl in games.items():
            for g in gl:
                if s == 2025 and g["w"] <= 9 and g["pos"] == p:
                    X.append([1.0, g["ra"], g["pa"]] if p == "QB" else [1.0, g["tgt"], g["ra"]]); y.append(g["pts"])
        c = [round(x, 3) for x in lstsq(X, y)]
        coef4[p] = [c[0], 0.0, c[1], c[2]] if p == "QB" else [c[0], c[1], c[2], 0.0]
    res["coef4"] = coef4
    print("\nWithout snap share (used for the in-model test, USAGE_W in driver.html):")
    print(table(["Pos", "a", "targets", "carries", "pass att"], [[p] + [f(x, 3) for x in coef4[p]] for p in coef4]))
    save("usage", res)


def lstsq(X, y):
    """Ordinary least squares by normal equations (small k)."""
    k = len(X[0])
    A = [[sum(r[i] * r[j] for r in X) for j in range(k)] for i in range(k)]
    b = [sum(r[i] * t for r, t in zip(X, y)) for i in range(k)]
    for i in range(k):
        A[i][i] += 1e-9
    # Gaussian elimination
    for i in range(k):
        piv = max(range(i, k), key=lambda r: abs(A[r][i]))
        A[i], A[piv] = A[piv], A[i]; b[i], b[piv] = b[piv], b[i]
        for r in range(i + 1, k):
            fct = A[r][i] / A[i][i]
            for c in range(i, k):
                A[r][c] -= fct * A[i][c]
            b[r] -= fct * b[i]
    x = [0.0] * k
    for i in reversed(range(k)):
        x[i] = (b[i] - sum(A[i][c] * x[c] for c in range(i + 1, k))) / A[i][i]
    return x


# ---------- base vs. tuned, on held-out weeks ----------
def sec_compare(name="compare"):
    rep = replay.load(name)
    cfgs = list(next(iter(rep.values()))["configs"].keys())
    print(f"### Shipped vs. tuned ({name})\n")
    head = ["Config", "Split", "Player-weeks", "MAE Benny", "MAE Sleeper", "Bias", "Inside range", "Brier", "ROS MAE", "ROS bias"]
    out, res = [], {}
    for c in cfgs:
        rows = scored(rep, c)
        pr = ros_pairs(rep, c)
        for label, sel, selr in (("2025 (tuned on)", lambda r: r["season"] == 2025, lambda x: x[4] == 2025),
                                 ("2026 wk 1-4 (held out)", lambda r: r["season"] == 2026, lambda x: x[4] == 2026)):
            g = [r for r in rows if sel(r)]
            e = evaluate(g)
            d = [v - a for _, _, v, a, s, w in pr if selr((None, None, None, None, s, w))]
            both = [r for r in g if r["mean"] >= calibrate.MIN_MEAN and r["sleeper"] is not None]
            out.append([c, label, e["n"], f(e["mae"]["model"], 3), f(e["mae"]["sleeper"], 3), f(mean([r["mean"] - r["actual"] for r in both])),
                        f(e["coverage50"] * 100, 1) + "%", f(e["pairs"]["brier"], 4), f(mean([abs(x) for x in d]), 3), f(mean(d))])
            res.setdefault(c, {})[label] = {"eval": e, "ros_mae": mean([abs(x) for x in d]), "ros_bias": mean(d), "ros_n": len(d)}
    print(table(head, out))
    if all("waivers" in next(iter(rep.values()))["configs"][c] for c in cfgs):
        for c in cfgs:
            r_, _ = sec_waivers(rep, c, c, quiet=True)
            res[c]["waivers"] = r_
        print("\nWaivers, best moves, predicted vs. realized:")
        print(table(["Config", "Group", "Moves", "Predicted (shown)", "Realized", "±", "Realized > 0", "Correlation", "Slope"],
                    [[c, g, s_["n"], f(s_.get("pred"), 1), f(s_.get("real"), 1), f(s_.get("real_se"), 1), f((s_.get("hit") or 0) * 100, 0) + "%", f(s_.get("corr")), f(s_.get("slope"))]
                     for c in cfgs for g, s_ in res[c]["waivers"]["groups"].items()
                     if g in ("Best moves, all", "Best moves, 2025", "Best moves, 2026 (held out)", "Big name + slow start", "Slow start (flagged, or under 60% of projection)",
                              "Borrowed role (injured teammate)", "Changed teams")]))
    save(name, res)


TRAINED_SPLITS = (("2019-24", lambda s: 2019 <= s <= 2024), ("2025", lambda s: s == 2025), ("2026 wk 1-4", lambda s: s == 2026))


def sec_trained(name="trained"):
    """The page on the trained model against the classic one (replay.py configs FILE --dir fixtures-ml, with a config
    "base" (Settings: Classic) and one or more trained ones): the forecasts on the same player-weeks, Start/Sit's chance
    to outscore, the lineup each sets for every roster and what it scored, and Waivers' Best moves, shown vs. realized."""
    rep = replay.load(name)
    cfgs = list(next(r for r in rep.values() if "error" not in r)["configs"])
    others = [c for c in cfgs if c != "base"]
    res = {}
    print(f"### Trained vs. classic, through the page ({name})\n")
    # forecasts: the same player-weeks for every config (the classic model projects 3+, he played)
    out = []
    for c in others:
        for label, sel in TRAINED_SPLITS:
            pairs = []
            for key, r in rep.items():
                if "error" in r:
                    continue
                s_, w = key_sw(key)
                if not sel(s_):
                    continue
                rb, rt = r["configs"]["base"]["rows"], r["configs"][c]["rows"]
                for pid, x in rb.items():
                    y = rt.get(pid)
                    a = pts_of(s_, w, pid)
                    if y and a is not None and x["pos"] != "DEF" and x["mean"] >= calibrate.MIN_MEAN:
                        pairs.append((x["mean"], y["mean"], a))
            if not pairs:
                continue
            eb, et = (evaluate([r for r in scored(rep, k) if sel(r["season"])]) for k in ("base", c))
            mb, mt = mean([abs(b - a) for b, t, a in pairs]), mean([abs(t - a) for b, t, a in pairs])
            sb, st = math.sqrt(mean([(b - a) ** 2 for b, t, a in pairs])), math.sqrt(mean([(t - a) ** 2 for b, t, a in pairs]))
            out.append([c, label, len(pairs), f(mb, 3), f(mt, 3), f(sb, 3), f(st, 3), f(eb["pairs"]["brier"], 4), f(et["pairs"]["brier"], 4),
                        f(eb["coverage50"] * 100, 1) + "%", f(et["coverage50"] * 100, 1) + "%"])
            res.setdefault(c, {}).setdefault(label, {})["forecast"] = {"n": len(pairs), "mae": [mb, mt], "rmse": [sb, st],
                                                                       "brier": [eb["pairs"]["brier"], et["pairs"]["brier"]], "cov": [eb["coverage50"], et["coverage50"]]}
    print(table(["Config", "Split", "Player-weeks", "Miss classic", "Miss trained", "RMSE classic", "RMSE trained", "Brier classic", "Brier trained",
                 "In range classic", "In range trained"], out))
    # lineups: every roster, every week, set by each model's forecasts, scored with what happened
    out = []
    for c in others:
        for label, sel in TRAINED_SPLITS:
            d = []
            for key, r in rep.items():
                if "error" in r or "waivers" not in r["configs"]["base"]:
                    continue
                s_, w = key_sw(key)
                if not sel(s_):
                    continue
                for rk, Wv in r["configs"]["base"]["waivers"].items():
                    a, b = lineup_points(Wv["roster"], s_, w, rep, "base"), lineup_points(Wv["roster"], s_, w, rep, c)
                    if a is not None and b is not None:
                        d.append(b - a)
            if d:
                se_ = statistics.stdev(d) / math.sqrt(len(d)) if len(d) > 1 else 0
                out.append([c, label, len(d), f(mean(d), 2), f(se_, 2), f(100 * sum(x > 0 for x in d) / len(d), 0) + "%",
                            f(100 * sum(x < 0 for x in d) / len(d), 0) + "%", f(100 * sum(x == 0 for x in d) / len(d), 0) + "%"])
                res.setdefault(c, {}).setdefault(label, {})["lineups"] = {"n": len(d), "gain": mean(d), "se": se_}
    print("\nLineups (roster-weeks): points the trained model's lineup scored over the classic model's\n")
    print(table(["Config", "Split", "Roster-weeks", "Gain a week", "±", "Trained scored more", "Classic scored more", "Same lineup"], out))
    # Waivers' Best moves
    out = []
    for c in cfgs:
        best = audit_moves(rep, c, True)
        for label, sel in TRAINED_SPLITS:
            x = audit_summary([m for m in best if sel(m["season"])])
            if x["n"]:
                out.append([c, label, x["n"], f(x.get("pred"), 1), f(x.get("real"), 1), f(x.get("real_se"), 1), f((x.get("hit") or 0) * 100, 0) + "%", f(x.get("corr"))])
                res.setdefault(c, {}).setdefault(label, {})["waivers"] = x
    print("\nWaivers, Best moves: gain shown vs. gain the lineup realized\n")
    print(table(["Config", "Split", "Moves", "Shown", "Realized", "±", "Helped", "Correlation"], out))
    save(name, res)


def main():
    secs = sys.argv[1:] or ["forecast"]
    if "all" in secs:
        secs = ["forecast", "context", "spread", "ros", "waivers", "sweep", "usage"]
    for s in secs:
        name = None
        if ":" in s:
            s, name = s.split(":", 1)
        fn = {"forecast": sec_forecast, "context": sec_context, "ctxfit": sec_ctxfit, "spread": sec_spread, "ros": sec_ros, "waivers": sec_waivers,
              "sweep": sec_sweep, "usage": sec_usage, "compare": sec_compare, "trained": sec_trained, "wxlive": sec_wxlive}[s]
        fn(name) if name else fn()
        print()


if __name__ == "__main__":
    main()
