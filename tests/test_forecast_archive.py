"""Checks on the weekly archive of Benny's trained numbers in scripts/extract_snapshot.py (no network).

The crawlable player pages want to show what his model projected against what he actually scored, and that needs each
week kept as it was: model/proj.json is overwritten every week. These run the script the way the refresh workflow does,
on a made-up export, and watch what lands in forecasts-ml/.

Run: python -m pytest tests/test_forecast_archive.py
"""
import html
import json
import os
import subprocess
import sys

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts", "extract_snapshot.py")


def snapshot(week):
    """An export the script accepts: at least 300 projections, 200 schedule rows and 300 defensive players. Projection
    rows are [id, name, position, points, injury status, ...]; fc rows are [mean, sd, base, Sleeper, game state,
    chance he plays], one pregame and one already started."""
    return {"season": 2026, "week": week, "detWeek": week, "createdAt": "2026-12-13T01:00:00Z",
            "proj": [[str(i), f"P{i}", "RB", 1.0, "", 0] for i in range(320)],
            "sched": [[w, "ARI", "DAL"] for w in range(1, 211)],
            "idp": {"now": [[str(i), "DEF"] for i in range(320)]},
            "fc": {"4046": [18.2, 6.3, 12.0, 15.1, "pre", 1], "4034": [9.9, 4.1, 8.0, 9.2, "in", 0.78]},
            "fut": {"4046": [17.1, 15.0, 14.2]}}


def trained(week, ids=None):
    """model/proj.json as scripts/model/predict.py writes it; slot 0 of a row is the PPR projection, slot 2 its sd."""
    return {"season": 2026, "week": week, "made": "2026-12-11T05:51:48Z", "models": ["near", "far"],
            "ids": ids if ids is not None else {"4046": [18.9, 6.0, 6.1], "4035": [9.4, 3.2, 4.0]}}


def run(tmp, week, ml):
    """Write the export block into dom.html, put `ml` in place as model/proj.json (None for no trained file at all),
    and run the script in that folder. Returns the return code, all its output, and this week's archive path."""
    d = str(tmp)
    os.makedirs(os.path.join(d, "model"), exist_ok=True)
    if ml is not None:
        with open(os.path.join(d, "model", "proj.json"), "w", encoding="utf-8") as f:
            json.dump(ml, f)
    with open(os.path.join(d, "dom.html"), "w", encoding="utf-8") as f:
        f.write('<html><body><pre id="snapshot-out">' + html.escape(json.dumps(snapshot(week))) + "</pre></body></html>")
    p = subprocess.run([sys.executable, SCRIPT, "dom.html", "snapshot.json"], cwd=d, capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr, os.path.join(d, "forecasts-ml", "2026-w%02d.json" % week)


def test_a_week_is_frozen_with_the_trained_numbers(tmp_path):
    rc, out, path = run(tmp_path, 14, trained(14))
    assert rc == 0, out
    assert "players frozen to 2026-w14.json" in out, out
    kept = json.load(open(path, encoding="utf-8"))
    assert (kept["season"], kept["week"]) == (2026, 14)
    assert kept["made"] == "2026-12-11T05:51:48Z", "the model's own date has to survive, or the record can't be read"
    assert kept["frozen"] == "2026-12-13T01:00:00Z", "and so does the export's, which says when the week was captured"
    assert kept["ids"] == trained(14)["ids"]


def test_the_first_export_of_a_week_wins(tmp_path):
    """A retrain part-way through a week must not quietly rewrite what the site had projected for it."""
    rc, _, path = run(tmp_path, 14, trained(14, {"4046": [18.9, 6.0, 6.1]}))
    assert rc == 0
    before = open(path, "rb").read()
    rc, out, _ = run(tmp_path, 14, trained(14, {"9999": [1.0, 1.0, 1.0]}))
    assert rc == 0 and "already kept for this week" in out, out
    assert open(path, "rb").read() == before


def test_trained_numbers_for_another_week_are_not_archived(tmp_path):
    """proj.json can lag the snapshot if a retrain didn't run: keeping week 13's numbers as week 14's would be a lie."""
    rc, out, path = run(tmp_path, 14, trained(13))
    assert rc == 0, out
    assert not os.path.exists(path)
    assert "WARNING extract_snapshot" in out, out
    assert os.path.exists(os.path.join(str(tmp_path), "snapshot.json")), "the week still saves; only the archive skips"


def test_no_trained_file_at_all_is_not_an_error(tmp_path):
    rc, out, path = run(tmp_path, 14, None)
    assert rc == 0, out
    assert not os.path.exists(path) and "Trained forecasts" not in out


def test_the_classic_forecasts_file_is_untouched(tmp_path):
    """forecasts/ is what calibrate.py scores and is globbed for *-w*.json, so the trained archive stays out of it and
    its own rule still holds: only a forecast made before kickoff is kept."""
    rc, out, _ = run(tmp_path, 14, trained(14))
    assert rc == 0, out
    book = json.load(open(os.path.join(str(tmp_path), "forecasts", "2026-w14.json"), encoding="utf-8"))
    assert list(book["players"]) == ["4046"], "4034's game had already started"
    assert sorted(os.listdir(os.path.join(str(tmp_path), "forecasts"))) == ["2026-w14.json"], \
        "no trained file may land in the folder calibrate.py globs for *-w*.json"
