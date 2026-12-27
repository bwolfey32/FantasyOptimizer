"""Checks on scripts/news.py's change detection, on small made-up inputs (no network).

Run: python -m pytest tests/test_news.py
"""
import os
import sys
from datetime import datetime, timedelta, timezone

import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import news as N  # noqa: E402

NOW = datetime(2026, 10, 6, 21, 0, tzinfo=timezone.utc)
LATER = NOW + timedelta(hours=3)


def row(sid, name, pos="RB", team="ATL", inj=None, proj=12.0):
    return [sid, name, pos, team, inj, proj, "TB", 0]


def test_first_run_only_records():
    st = {}
    rows = [row("1", "Star Back", inj="Out", proj=0.5)]
    assert N.injury_events(st, rows, {"1": 15}, NOW) == []
    assert st["inj"] == {"1": "Out"}
    assert N.team_events(st, {"1": ["Star Back", "RB", "ATL", 1]}, {"1": 15}, NOW) == []
    assert N.depth_events(st, {"1": ["ATL", "RB", 1]}, {}, {"1": 15}, NOW) == []
    assert N.trend_events(st, [("1", 5000)], {}, NOW) == []


def test_injury_changes():
    st = {}
    rel = {"1": 15, "2": 15, "3": 15, "4": 0.5}
    N.injury_events(st, [row("1", "A", inj="Questionable"), row("2", "B"), row("3", "C", inj="Out"), row("4", "D")], rel, NOW)
    out = N.injury_events(st, [row("1", "A", inj="Out"), row("2", "B", inj="Questionable"), row("3", "C"), row("4", "D", inj="Out")], rel, LATER)
    by = {i["ids"][0]: i for i in out}
    assert by["1"]["title"] == "A listed Out" and by["1"]["sub"] == "was Questionable"
    assert by["2"]["sub"] == "new on the injury report"
    assert by["3"]["title"] == "C off the injury report"
    assert "4" not in by                     # doesn't matter enough to report
    # unchanged next run: nothing
    assert N.injury_events(st, [row("1", "A", inj="Out"), row("2", "B", inj="Questionable"), row("3", "C"), row("4", "D", inj="Out")], rel, LATER) == []


def test_new_player_isnt_news():
    st = {}
    N.injury_events(st, [row("1", "A")], {"1": 15, "9": 15}, NOW)
    assert N.injury_events(st, [row("1", "A"), row("9", "Rookie", inj="Questionable")], {"1": 15, "9": 15}, LATER) == []


def test_dropped_off_projections_keeps_status():
    st = {}
    N.injury_events(st, [row("1", "A", inj="IR")], {"1": 15}, NOW)
    N.injury_events(st, [], {"1": 15}, LATER)
    assert st["inj"] == {"1": "IR"}


def test_team_changes():
    st = {}
    rel = {"1": 10, "2": 10, "3": 10}
    N.team_events(st, {"1": ["A", "WR", "DAL", 1], "2": ["B", "WR", None, 2], "3": ["C", "RB", "NYJ", 3]}, rel, NOW)
    out = N.team_events(st, {"1": ["A", "WR", "NYJ", 1], "2": ["B", "WR", "KC", 2], "3": ["C", "RB", None, 3]}, rel, LATER)
    titles = sorted(i["title"] for i in out)
    assert titles == ["A joins NYJ", "B signs with KC", "C is a free agent"]


def test_depth_moves():
    st = {}
    rel = {"1": 10, "2": 10, "3": 1}
    N.depth_events(st, {"1": ["ATL", "RB", 2], "2": ["ATL", "RB", 1], "3": ["ATL", "WR", 5]}, {}, rel, NOW)
    out = N.depth_events(st, {"1": ["ATL", "RB", 1], "2": ["ATL", "RB", 2], "3": ["ATL", "WR", 3]}, {"1": "A", "2": "B", "3": "C"}, rel, LATER)
    by = {i["ids"][0]: i["title"] for i in out}
    assert by["1"].startswith("A moves up to RB1")
    assert by["2"].startswith("B drops to RB2")
    assert by["3"].startswith("C moves up to WR3")   # a new starter is news even before he matters
    # a team change is the team source's news, not a depth move
    assert N.depth_events(st, {"1": ["NYJ", "RB", 3]}, {}, rel, LATER) == []


def test_depth_chart_newest_snapshot_and_ids():
    f = pd.DataFrame({"dt": ["2026-10-05T06:00:00Z", "2026-10-06T06:00:00Z", "2026-10-06T06:00:00Z", "2026-10-06T06:00:00Z"],
                      "team": ["ATL"] * 4, "espn_id": [11, 11, 11, 22], "gsis_id": ["g1", "g1", "g1", "g2"],
                      "pos_abb": ["RB", "RB", "RB", "WR"], "pos_rank": [1, 3, 2, 1]})
    assert N.depth_chart(f, {"g2": "200"}, {"11": "100"}) == {"100": ["ATL", "RB", 2], "200": ["ATL", "WR", 1]}


def test_trending_entry():
    st = {}
    N.trend_events(st, [("1", 900), ("2", 800)], {}, NOW)
    out = N.trend_events(st, [("3", 1000), ("1", 900)], {"3": "Hot Pickup"}, LATER)
    assert [i["ids"] for i in out] == [["3"]] and "1,000" in out[0]["sub"]


def art(aid, headline, athletes, premium=False):
    return {"id": aid, "headline": headline, "published": "2026-10-06T20:50:56Z", "premium": premium,
            "links": {"web": {"href": f"https://www.espn.com/nfl/story/_/id/{aid}"}},
            "categories": [{"type": "athlete", "athleteId": a} for a in athletes] + [{"type": "league", "description": "NFL"}]}


def test_articles_map_espn_ids():
    espn2sid = {"301": "1", "302": "2", "303": "3", "304": "4", "305": "5", "306": "6"}
    names = {"1": "Jalen Hurts", "2": "B Two", "3": "C Three", "4": "D Four", "5": "E Five", "6": "F Six"}
    out = N.article_items([
        art(1, "Hurts limited in practice", [301, 999]),
        art(2, "Nobody we know", [999]),
        art(3, "Premium story", [301], premium=True),
        art(4, "Buzz: offense just got harder for Jalen Hurts", [301, 302, 303, 304, 305, 306]),
        art(5, "Week 5 buzz", [301, 302, 303, 304, 305, 306]),
    ], espn2sid, names)
    by = {i["id"]: i for i in out}
    assert set(by) == {"espn-1", "espn-4", "espn-5"}  # unknown players and premium stories dropped
    assert by["espn-1"]["ids"] == ["1"] and by["espn-1"]["src"] == "ESPN" and by["espn-1"]["url"].startswith("https://")
    assert by["espn-4"]["ids"] == ["1"]               # a roundup goes to the player its headline names
    assert by["espn-5"]["ids"] == []                  # or to nobody: it stays in the feed only


def test_merge_dedup_and_retention():
    old = [N.item("injury", "a", "2026-09-01T00:00:00Z", [("1", "A")], "old"), N.item("injury", "b", "2026-10-05T00:00:00Z", [("1", "A")], "b")]
    new = [N.item("injury", "b", "2026-10-06T00:00:00Z", [("1", "A")], "b again"), N.item("team", "c", "2026-10-06T01:00:00Z", [("1", "A")], "c")]
    items = N.merge(old, new, NOW)
    assert [i["id"] for i in items] == ["c", "b"]     # 14 days, newest first, an id once
    many = [N.item("trend", f"x{k}", N.iso(NOW - timedelta(minutes=k)), [], "x") for k in range(500)]
    assert len(N.merge([], many, NOW)) == N.FEED_MAX
    assert len(N.player_items([], many)) == N.PLAYER_MAX


def test_seen_ids_never_repeat():
    new = [N.item("injury", "a", N.iso(NOW), [], "a"), N.item("injury", "a", N.iso(NOW), [], "a"), N.item("injury", "b", N.iso(NOW), [], "b")]
    assert [i["id"] for i in N.fresh(new, ["b"])] == ["a"]


def test_headline_tags():
    assert N.headline_tag("Giants' Berrios says he'll undergo season-ending foot surgery") == "injury"
    assert N.headline_tag("Sources: Ravens QB Lamar Jackson dealing with ankle sprain") == "injury"
    assert N.headline_tag("What do Ravens have to do if Lamar Jackson misses games?") == "injury"
    assert N.headline_tag("Source: Seahawks decide not to sign RB Joe Mixon after physical") == "team"
    assert N.headline_tag("Bills place Cook on IR after signing a backup") == "injury"   # an injury wins
    assert N.headline_tag("Rest-of-season rankings: Tetairoa McMillan, George Kittle rise while Jalen Hurts slips") is None
    assert N.headline_tag("Steve Smith Sr.: Bills need to get away from Josh Allen playing hero ball") is None


def test_headline_names_add_players():
    share = {"1": ["D'Andre Swift", "RB", "CHI", 1], "2": ["James Cook", "RB", "BUF", 2], "3": ["Mike Williams", "WR", "NYJ", 3],
             "4": ["Mike Williams", "WR", None, 4], "5": ["Jaxon Smith-Njigba", "WR", "SEA", 5], "6": ["Bench Guy", "WR", "SEA", 6]}
    rel = {"1": 12, "2": 15, "3": 8, "4": 8, "5": 15, "6": 0.5}
    pool = N.headline_pool(share, rel)
    assert set(pool) == {"1", "2", "5"}           # a shared name, or a player who doesn't matter, is never guessed
    names = {k: v[0] for k, v in share.items()}
    out = N.article_items([
        art(1, "Matchup rankings: Upgrade D'Andre Swift, fade James Cook III", [402]),
        art(2, "Pickups: Jaxon Smith-Njigba, Mike Williams among names available", []),
        art(3, "Swift limited in practice", [999]),
    ], {"402": "2"}, names, pool)
    by = {i["id"]: i for i in out}
    assert by["espn-1"]["ids"] == ["2", "1"]      # ESPN's tag, then the name in the headline
    assert by["espn-2"]["ids"] == ["5"]           # no ESPN tag needed when the headline names him in full
    assert "espn-3" not in by                     # a last name alone adds no one
    assert by["espn-1"]["tag"] is None


def test_mass_clear_is_a_bad_read():
    st = {}
    rel = {str(k): 10 for k in range(60)}
    N.injury_events(st, [row(str(k), f"P{k}", inj="Out") for k in range(50)] + [row(str(k), f"P{k}") for k in range(50, 60)], rel, NOW)
    before = dict(st["inj"])
    out = N.injury_events(st, [row(str(k), f"P{k}", inj="Out" if k < 3 else None) for k in range(60)], rel, LATER)
    assert out == [] and st["inj"] == before
    # a week's tags turning over (Out to Questionable) is real news
    out = N.injury_events(st, [row(str(k), f"P{k}", inj="Questionable" if k < 40 else None) for k in range(60)], rel, LATER)
    assert len(out) == 50


def test_status_back_and_forth_in_a_day():
    st = {}
    rel = {"1": 15}
    N.injury_events(st, [row("1", "A")], rel, NOW)
    ids = [N.injury_events(st, [row("1", "A", inj=s)], rel, NOW + timedelta(minutes=m))[0]["id"]
           for s, m in (("Questionable", 10), ("Out", 20), ("Questionable", 30))]
    assert len(set(ids)) == 3 and len(N.fresh([{"id": x} for x in ids], [])) == 3


# ---------- what the news says about how long an absence runs (inj_estimates) ----------

def sig(headline, who, others=()):
    return N.timeline_signal(headline, who, list(others))


def est(items, rows, names=None, carried=None, history=None):
    return N.inj_estimates(items, rows, names or {"1": "Star Back", "2": "Bench Back"}, carried or {}, NOW,
                           history=history)


def it(iid, t, ids, title):
    return {"id": iid, "t": t, "k": "article", "ids": ids, "names": [], "title": title, "sub": None,
            "src": "ESPN", "url": "https://www.espn.com/nfl/story/_/id/" + iid, "note": None, "tag": "injury"}


def test_wording_sets_the_games_he_must_miss():
    s = sig("Sources: Saints QB Tyler Shough out indefinitely due to separated shoulder", "Tyler Shough")
    assert s == {"kind": "indef", "games": 4, "quote": "out indefinitely"}
    assert sig("Report: Tyler Shough out six weeks with shoulder injury", "Tyler Shough")["games"] == 6
    assert sig("Report: Tyler Shough out 4 to 6 weeks with shoulder injury", "Tyler Shough")["games"] == 4
    assert sig("Falcons put QB Michael Penix (shoulder) on IR, ending his season", "Michael Penix Jr.")["kind"] == "season"
    assert sig("Seahawks RB Price to miss the rest of the season after tearing his ACL", "Jadarian Price")["kind"] == "season"
    assert sig("Tyreek Hill suspended by NFL for remainder of 2026 season", "Tyreek Hill")["kind"] == "season"
    # how the same verdict reaches a headline
    assert sig("Source: Packers TE Tucker Kraft has torn MCL, likely out rest of season", "Tucker Kraft")["kind"] == "season"
    assert sig("Jalen Hurts expected to miss season after blood clots in QB's lungs", "Jalen Hurts")["kind"] == "season"
    assert sig("Cowboys TE Jake Ferguson has season-ending surgery", "Jake Ferguson")["kind"] == "season"
    assert sig("Sources: Eagles QB Joe Milton's season over due to high ankle sprain", "Joe Milton")["kind"] == "season"
    assert sig("Sources: Seahawks QB Drew Lock to have elbow surgery, out for rest of 2026", "Drew Lock")["kind"] == "season"
    assert sig("Brown's regular season over as Patriots use last IR-return move", "A.J. Brown") == \
        {"kind": "season", "games": None, "quote": "regular season over"}   # quoted back without the apostrophe
    assert sig("Saints QB Tyler Shough out week to week, says Moore", "Tyler Shough") == {"kind": "wkwk", "games": 1, "quote": "week to week"}
    # the tag alone, a diagnosis, or an IR move, say nothing about a duration of their own
    for h in ("Tyler Shough listed Out", "Saints don't plan to put Tyler Shough on IR due to shoulder injury",
              "Source: Patriots to activate WR Romeo Doubs (scapula) from IR", "Tyler Shough underwent shoulder surgery"):
        assert sig(h, "Tyler Shough") is None, h


def test_a_timeline_is_read_only_about_the_man_named_with_it():
    h = "Lions OT Sewell (knee) has 'chance' to return in 6 weeks; RB Gibbs (ankle) 'sore'"
    assert sig(h, "Jahmyr Gibbs", ["Penei Sewell"]) is None      # the 6 weeks were Sewell's
    assert sig("Lions Penei Sewell (knee) out six weeks", "Penei Sewell", ["Jahmyr Gibbs"])["games"] == 6
    p = "Brown's regular season over as Patriots use last IR-return move on Henderson"
    assert sig(p, "TreVeyon Henderson", ["A.J. Brown"]) is None  # the season that ended was Brown's
    assert sig(p, "A.J. Brown", ["TreVeyon Henderson"])["kind"] == "season"


def test_a_question_or_a_hope_is_not_a_timeline():
    for h in ("Will Tyler Shough return this season?", "Tyler Shough not going on IR, but he's unsure if he'll return in 2026",
              "Shough says he doesn't know if he'll be able to return this year", "Report: Tyler Shough is not out for the season",
              "Could Tyler Shough miss three weeks?", "Falcons put QB Tyler Shough on IR, possibly ending his season",
              "Sources: Patriots fear Tyler Shough has broken ankle, could miss rest of season",
              "Tyler Shough may miss the season, but there is hope he returns"):
        assert sig(h, "Tyler Shough") is None, h


def test_only_players_on_the_report_get_an_estimate():
    rows = [["1", "Star Back", "RB", "ATL", "Out", 0, "TB", 0], ["2", "Bench Back", "RB", "CAR", None, 8, "NO", 0]]
    items = [it("a", "2026-10-06T00:00:00Z", ["1"], "Report: Star Back out six weeks with a sprained ankle")]
    out = est(items, rows)
    assert list(out) == ["1"]
    assert out["1"] == {"g": 6, "l": "out six weeks", "s": "ESPN", "d": "2026-10-06", "w": None, "k": "weeks"}
    assert est([], rows) == {}                                   # no news, no estimate: the tag's own minimum stands
    # a season report wins over an older week count on the same day, and the newest item wins over an older one
    both = [it("a", "2026-10-05T00:00:00Z", ["1"], "Report: Star Back out six weeks"),
            it("b", "2026-10-05T00:00:00Z", ["1"], "Report: Star Back out for the season")]
    assert est(both, rows)["1"]["g"] is None
    relax = [it("a", "2026-10-04T00:00:00Z", ["1"], "Report: Star Back out indefinitely"),
             it("b", "2026-10-06T00:00:00Z", ["1"], "Star Back is week to week, says coach")]
    assert est(relax, rows)["1"] == {"g": 1, "l": "week to week", "s": "ESPN", "d": "2026-10-06", "w": None, "k": "wkwk"}
    # an item older than the feed is not read
    old = [it("a", "2026-09-01T00:00:00Z", ["1"], "Report: Star Back out for the season")]
    assert est(old, rows) == {}


def test_an_estimate_survives_its_headline_leaving_the_feed():
    rows = [["1", "Star Back", "RB", "ATL", "Out", 0, "TB", 0]]
    carried = {"1": {"w": 5, "est": {"g": 6, "l": "out six weeks", "s": "ESPN", "d": "2026-09-20", "w": 5, "k": "weeks"}}}
    assert est([], rows, carried=carried)["1"] == carried["1"]["est"]
    out = est([], rows, carried=carried)
    assert out["1"]["w"] == 5                                    # the week he was first listed is kept with it
    assert est([], [], carried=carried) == {}                    # off the report again: his estimate goes
    # new wording replaces what was carried
    new = [it("a", "2026-10-06T00:00:00Z", ["1"], "Star Back out week to week")]
    assert est(new, rows, carried=carried)["1"]["k"] == "wkwk"


def test_his_own_file_says_it_after_the_feed_forgets():
    rows = [["1", "Star Back", "RB", "ATL", "Out", 0, "TB", 0]]
    carried = {"1": {"w": 9, "since": "2026-09-25", "est": None}}      # on the report since week 9
    own = [it("a", "2026-09-24T00:00:00Z", ["1"], "Sources: Star Back out indefinitely with a separated shoulder")]
    assert est([], rows, carried=carried, history={"1": own})["1"] == {
        "g": 4, "l": "out indefinitely", "s": "ESPN", "d": "2026-09-24", "w": 9, "k": "indef"}
    # wording from before the day he went down is not about this injury
    early = [it("b", "2026-09-10T00:00:00Z", ["1"], "Report: Star Back out for the season")]
    assert est([], rows, carried=carried, history={"1": early}) == {}
    # the newest of his own items wins, so a later "week to week" relaxes the older report
    later = own + [it("c", "2026-10-01T00:00:00Z", ["1"], "Star Back is week to week, coach says")]
    assert est([], rows, carried=carried, history={"1": later})["1"]["k"] == "wkwk"
    # an item in his file that another player is really about lends nothing
    other = [it("d", "2026-09-24T00:00:00Z", ["1"], "Rapoport: Bench Back out for the season; Star Back practiced")]
    assert est([], rows, carried=carried, history={"1": other}) == {}
    # but "week to week" is perishable: once it is out of the feed it no longer relaxes a tag
    ir = [["1", "Star Back", "RB", "ATL", "IR", 0, "TB", 0]]
    stale = [it("e", "2026-09-20T00:00:00Z", ["1"], "Star Back is week to week, coach says")]
    assert est([], ir, carried=carried, history={"1": stale}) == {}
    fresh = [it("f", "2026-10-05T00:00:00Z", ["1"], "Star Back is week to week, coach says")]
    assert est([], ir, carried=carried, history={"1": fresh})["1"]["g"] == 1
