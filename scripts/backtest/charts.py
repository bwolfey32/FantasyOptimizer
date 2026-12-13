"""Two charts for the bennyspicks.us decision replay. waivers.png compares the gain the site
promised (pred) with the gain the lineup actually made (real +- real_se) per group of best
moves, and how often a move helped; bias.png is the average points a projection was over the
real score, this model vs Sleeper, by game context.

Inputs: python3 scripts/backtest/replay.py baseline, then
        python3 scripts/backtest/analyze.py forecast context spread ros waivers
"""
import argparse
import json
import os
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

PROMISED, ACTUAL, ACCENT = "#c8ccd2", "#5c616a", "#d1495b"
GROUPS = [("Best moves, all", "All best moves"), ("Best moves, 2025", "2025"),
          ("Best moves, 2026 (held out)", "2026 held out"),
          ("Best moves, reviewer's roster (A)", "Reviewer's own roster"),
          ("Best moves adding a QB", "add a QB"), ("Best moves adding a RB", "add a RB"),
          ("Best moves adding a WR", "add a WR"), ("Best moves adding a TE", "add a TE"),
          ("Best moves adding a DEF", "add a DEF"), ("Best moves adding a K", "add a K")]
ACCENTED = {"add a TE", "Reviewer's own roster"}
CONTEXTS = [("Home", "Home"), ("Away", "Away"), ("Dome / closed roof", "Dome"),
            ("Outdoors, fair weather", "Outdoors, fair"),
            ("Outdoors, rough weather (wind/rain/snow/cold)", "Outdoors, rough"),
            ("Favored by 7+", "Fav by 7+"), ("Favored by 0.5-6.5", "Fav by 0.5-6.5"),
            ("Underdog by 0.5-6.5", "Dog by 0.5-6.5"), ("Underdog by 7+", "Dog by 7+"),
            ("Team total 26+", "Team total 26+"), ("Team total under 20", "Team total <20")]


def load(path, how):
    if not os.path.exists(path):
        sys.exit(f"missing input {path} - run it first: {how}")
    with open(path) as fh:
        d = json.load(fh)
    if not d:
        sys.exit(f"input {path} is empty - re-run: {how}")
    return d


def frame(ax, rows, title, labelsize=9):
    ax.set_yticks(list(range(len(rows))), [s for s, _ in rows], fontsize=labelsize)
    ax.invert_yaxis()
    ax.set_title(title, fontsize=11, loc="left", weight="bold")
    ax.legend(frameon=False, fontsize=8, loc="lower right")
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.tick_params(axis="y", length=0)


def waivers(res, out):
    d = load(os.path.join(res, "waivers.json"), "analyze.py waivers")
    rows = []
    for key, short in GROUPS:
        r = d.get("groups", {}).get(key)
        if r is None:
            print(f"SKIPPED {key}: not under groups in waivers.json")
        else:
            rows.append((short, r))
    y, real = range(len(rows)), [r["real"] for _, r in rows]
    fig, ax = plt.subplots(figsize=(8, 5), dpi=120)
    ax.barh([i + .19 for i in y], real, .38, xerr=[r["real_se"] for _, r in rows],
            error_kw={"lw": 1, "capsize": 2}, color=[ACCENT if s in ACCENTED else ACTUAL for s, _ in rows],
            label="actually gained")
    ax.barh([i - .19 for i in y], [r["pred"] for _, r in rows], .38, color=PROMISED, label="promised by the site")
    top = max(max(r["pred"], r["real"] + r["real_se"]) for _, r in rows)
    low = min(0, min(r["real"] - r["real_se"] for _, r in rows))
    for i, (s, r) in enumerate(rows):
        ax.text(max(r["pred"], r["real"]) + top * .02, i, f"{r['hit'] * 100:.0f}% helped  n={r['n']}",
                va="center", fontsize=7.5, color="#3a3f45")
    ax.axvline(0, color="#8a8f96", lw=1)
    ax.set_xlim(min(low * 1.15, 0), top * 1.34)
    ax.set_xlabel("lineup points over the window, 2025-26 and 2026 weeks")
    frame(ax, rows, "Waiver advice pays at QB and WR, not at RB and TE")
    print(f"{len(rows)} of {len(GROUPS)} waiver groups plotted")
    return save(fig, out, "waivers.png")


def bias(res, out):
    d = load(os.path.join(res, "context.json"), "analyze.py context")
    rows = []
    for key, short in CONTEXTS:
        r = d.get(key)
        if r is None:
            print(f"SKIPPED {key}: not a key in context.json")
        else:
            rows.append((f"{short} (n={r['n']})", r))
    y = range(len(rows))
    fig, ax = plt.subplots(figsize=(8, 4.5), dpi=120)
    ax.barh([i + .19 for i in y], [r["bias_model"] for _, r in rows], .38,
            xerr=[r["se_model"] for _, r in rows], error_kw={"lw": .8, "capsize": 2}, color=ACCENT, label="this model")
    ax.barh([i - .19 for i in y], [r["bias_sleeper"] for _, r in rows], .38,
            xerr=[r["se_sleeper"] for _, r in rows], error_kw={"lw": .8, "capsize": 2}, color=PROMISED, label="Sleeper")
    ax.axvline(0, color="#3a3f45", lw=1)
    ax.set_xlabel("average points the projection was over the real score (+ = too high)")
    frame(ax, rows, "Both run high in bad weather and low totals; Sleeper everywhere", labelsize=8)
    print(f"{len(rows)} of {len(CONTEXTS)} contexts plotted")
    return save(fig, out, "bias.png")


def save(fig, out, name):
    path = os.path.join(out, name)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    ap = argparse.ArgumentParser(description="decision-replay charts: waivers.png and bias.png")
    ap.add_argument("--results", default=os.path.join(here, "out", "results"))
    ap.add_argument("--out", default=os.path.join(here, "out", "charts"))
    ap.add_argument("--which", choices=["both", "waivers", "bias"], default="both")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    made = []
    if a.which in ("both", "waivers"):
        made.append(waivers(a.results, a.out))
    if a.which in ("both", "bias"):
        made.append(bias(a.results, a.out))
    for p in made:
        print(p)
