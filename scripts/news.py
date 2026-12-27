"""Player news for the player pages' News tab and Research → News: what changed for each player since the last run,
written by Benny from its own data, plus ESPN headlines that name a player (headline and link only, never the story).

Usage: python scripts/news.py [--snapshot snapshot.json] [--out news] [--offline]

Run by .github/workflows/refresh-data.yml every 3 hours, after snapshot.json and player-ids.json are built. Sources:
  injury   a status change on Sleeper's projection rows (snapshot.json proj, index 4): "listed Out", "off the report"
  team     a team change in share-players.json (player_ids.py, refreshed about daily): signed, released, joined
  depth    a skill player moving onto or off the top of his team's depth chart (nflverse's daily depth charts)
  trend    Sleeper's most-added players in the last 24 hours (a list in the feed, and an item when one enters the top 10)
  article  ESPN's NFL news, kept when it tags a player Benny knows (or its headline names one in full): headline, time
           and link. Its tag says whether the headline is injury or team news, so it also shows under those filters.
Every source compares with the last run (news/state.json). A source's first run only records what it sees, so the feed
starts empty instead of announcing every injury already on the report. Depth charts run at most every 20 hours.
Injury tags are guarded: a snapshot no newer than the last one read (snap_at) is skipped, so an old file can't report
changes backwards, and a run where most tags vanish at once is taken for a bad read from Sleeper and skipped too.

news/feed.json: {"v": 1, "updated", "items": [...14 days, newest first, at most 400], "trend": {"add": [[id, count]],
  "drop": [...], "at"}}
news/players/<sleeperId>.json: {"v": 1, "id", "items": [...his last 50, any age]}
news/est.json: {"v": 1, "updated", "est": {sid: {"g", "l", "s", "d", "w", "k"}}} — how long the news says each player on
  the injury report is out (inj_estimates), read from the feed and from his own file above, and folded onto
  snapshot.json's "injEst" for the app's expected return week.
An item: {"id", "t", "k", "ids", "names", "title", "sub", "src", "url", "note"}, and "tag" on articles. id is stable (an
item is never written twice); k is injury | team | depth | trend | article; tag is injury | team | null; note is left
null for a later "what it means" line.
"""
import argparse
import gzip
import json
import os
import re
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
ESPN_NEWS = "https://site.api.espn.com/apis/site/v2/sports/football/nfl/news?limit=50"
TRENDING = "https://api.sleeper.app/v1/players/nfl/trending/{kind}?lookback_hours=24&limit=25"
SLOW_HOURS = 20          # depth charts: nflverse publishes them about daily
FEED_DAYS, FEED_MAX, PLAYER_MAX, SEEN_MAX = 14, 400, 50, 4000
REL = 2.0                # a player matters once he's projected (or scored last season) this many points a game
SKILL = {"QB", "RB", "WR", "TE"}
STARTER = {"QB": 1, "RB": 1, "TE": 1, "WR": 3}   # the depth-chart spots that count as a starter
INJ_LABEL = {"IR": "on injured reserve", "PUP": "on the PUP list", "NA": "inactive", "Sus": "suspended",
             "COV": "on the COVID list", "DNR": "not reporting"}
SRC = "Benny's Picks"
MASS_CLEAR = 40, 0.25    # injury tags: from at least this many relevant tagged players to under this share of them is a bad read


def iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def item(k, iid, t, players, title, sub=None, src=SRC, url=None):
    """One feed item; players is [(sleeper id, name)]."""
    return {"id": iid, "t": t, "k": k, "ids": [p[0] for p in players], "names": [p[1] for p in players],
            "title": title, "sub": sub, "src": src, "url": url, "note": None}


def inj_text(s):
    return INJ_LABEL.get(s, s)


def relevance(st, rows, prev_ppg):
    """How much each player matters: the most he has been projected, or scored a game last season, as remembered."""
    rel = dict(st.get("rel", {}))
    for sid, v in (prev_ppg or {}).items():
        if v and isinstance(v[0], (int, float)):
            rel[sid] = max(rel.get(sid, 0), float(v[0]))
    for r in rows:
        if isinstance(r[5], (int, float)):
            rel[r[0]] = max(rel.get(r[0], 0), float(r[5]))
    return {k: round(v, 1) for k, v in rel.items() if v >= 1}


def injury_events(st, rows, rel, now):
    """A status change for a player on this week's projections. Players who drop off the projections keep their last
    status, so a waived player isn't reported healthy. The state keeps only tagged players (inj) and everyone seen
    (inj_seen), so a healthy player newly tagged is news but a player seen for the first time isn't. An id carries the
    minute, so a status that goes back and forth in a day is reported each time."""
    t, stamp, out = iso(now), now.strftime("%Y%m%d%H%M"), []
    seed = "inj" not in st
    prev, known = st.get("inj", {}), set(st.get("inj_seen", []))
    cur = dict(prev)
    for r in rows:
        cur[r[0]] = r[4] or None
    was_n = sum(1 for k, v in prev.items() if v and rel.get(k, 0) >= REL)
    now_n = sum(1 for k, v in cur.items() if v and rel.get(k, 0) >= REL)
    if not seed and was_n >= MASS_CLEAR[0] and now_n < was_n * MASS_CLEAR[1]:
        warn(f"injury tags skipped: {was_n} relevant players were tagged, {now_n} are now (a bad read from Sleeper?)")
        return []
    for r in rows:
        sid, name, s = r[0], r[1], r[4] or None
        was = prev.get(sid)
        if seed or sid not in known or was == s or rel.get(sid, 0) < REL:
            continue
        if s is None:
            out.append(item("injury", f"inj-{sid}-ok-{stamp}", t, [(sid, name)], f"{name} off the injury report", f"was {inj_text(was)}"))
        else:
            out.append(item("injury", f"inj-{sid}-{s}-{stamp}", t, [(sid, name)], f"{name} {'listed' if s in ('Questionable', 'Doubtful', 'Out') else 'now'} {inj_text(s)}",
                            f"was {inj_text(was)}" if was else "new on the injury report"))
    st["inj"] = {k: v for k, v in cur.items() if v}
    st["inj_seen"] = sorted(known | {r[0] for r in rows})
    return out


def team_events(st, share, rel, now):
    """A team change in Sleeper's player file for anyone who matters."""
    t, day, out = iso(now), now.strftime("%Y-%m-%d"), []
    seed = "team" not in st
    prev = st.get("team", {})
    cur = {}
    for sid, v in share.items():
        if v[1] not in SKILL and v[1] != "K":
            continue
        cur[sid] = v[2]
        if seed or sid not in prev or prev[sid] == v[2] or rel.get(sid, 0) < REL:
            continue
        a, b, name = prev[sid], v[2], v[0]
        if a and b:
            title, sub = f"{name} joins {b}", f"from {a}"
        elif b:
            title, sub = f"{name} signs with {b}", "was a free agent"
        else:
            title, sub = f"{name} is a free agent", f"no longer on {a}'s roster"
        out.append(item("team", f"team-{sid}-{b or 'FA'}-{day}", t, [(sid, name)], title, sub))
    st["team"] = cur
    return out


def depth_chart(frame, gsis2sid, espn2sid=None):
    """The newest daily chart: {sleeper id: [team, pos, rank]} for QBs, RBs, WRs and TEs (his best rank if he's listed
    in several formations). Players are matched on the chart's ESPN id, then its gsis id."""
    d = frame[frame.pos_abb.isin(list(SKILL))].dropna(subset=["gsis_id"])
    if d.empty:
        return {}
    d = d[d.dt == d.dt.max()]
    out = {}
    espn = d.espn_id if "espn_id" in d else [None] * len(d)
    for e, g, team, pos, rk in zip(espn, d.gsis_id, d.team, d.pos_abb, d.pos_rank):
        sid = (espn2sid or {}).get(str(int(e)) if isinstance(e, (int, float)) and e == e else str(e or "")) or gsis2sid.get(g)
        if not sid:
            continue
        rk = int(rk)
        if sid not in out or rk < out[sid][2]:
            out[sid] = [team, pos, rk]
    return out


def depth_events(st, chart, names, rel, now):
    """A move onto or off his team's starting spots (QB1, RB1, TE1, the top three WRs). A team change is the team
    source's news, so it only updates the record here."""
    t, day, out = iso(now), now.strftime("%Y-%m-%d"), []
    seed = "depth" not in st
    prev = st.get("depth", {})
    for sid, (team, pos, rk) in chart.items():
        p = prev.get(sid)
        if seed or not p or p[0] != team or p[1] != pos or rel.get(sid, 0) < REL and rk > STARTER[pos]:
            continue
        was_s, now_s = p[2] <= STARTER[pos], rk <= STARTER[pos]
        if was_s == now_s:
            continue
        name = names.get(sid, sid)
        title = f"{name} moves up to {pos}{rk} on {team}'s depth chart" if now_s else f"{name} drops to {pos}{rk} on {team}'s depth chart"
        out.append(item("depth", f"depth-{sid}-{pos}{rk}-{day}", t, [(sid, name)], title, f"was {pos}{p[2]}"))
    st["depth"] = {**prev, **chart}
    return out


def trend_events(st, adds, names, now):
    """A player entering the top 10 of Sleeper's adds."""
    t, day = iso(now), now.strftime("%Y-%m-%d")
    top = [a[0] for a in adds[:10]]
    seed = "trend_top" not in st
    prev = set(st.get("trend_top", []))
    st["trend_top"] = top
    if seed:
        return []
    out = []
    for sid, n in adds[:10]:
        if sid in prev:
            continue
        name = names.get(sid, sid)
        out.append(item("trend", f"trend-{sid}-{day}", t, [(sid, name)], f"{name} is one of the most-added players",
                        f"added in {n:,} Sleeper leagues in the last 24 hours"))
    return out


ROUNDUP = 4   # an article tagging more players than this is a roundup: it goes to the players its headline names


SUFFIX = ("jr", "sr", "ii", "iii", "iv", "v")


def words(text):
    """Lower case, possessives and punctuation gone (apostrophes and hyphens inside a name kept), spaced at both ends."""
    t = (text or "").lower().replace("’", "'").replace(".", "")
    t = re.sub(r"'s\b", " ", t)
    return " " + " ".join(re.sub(r"[^a-z0-9'\-]+", " ", t).split()) + " "


def full_name(name):
    return " ".join(x for x in words(name).split() if x not in SUFFIX)


def named(headline, name, last=True):
    """Whether a headline names him: his full name (or, with last, his last name) as words."""
    h, parts = words(headline), full_name(name).split()
    return bool(parts) and (f" {' '.join(parts)} " in h or last and f" {parts[-1]} " in h)


# what a headline is about, beyond being a headline: an injury, or a team move (an injury wins when it's both)
TAGS = [("injury", re.compile(r"injur|surger|sprain|strain|fractur|concussion|\btorn\b|\b(acl|mcl|achilles|hamstring|ankle|knee|groin)\b"
                              r"|ruled out|\bout for\b|injured reserve|day-to-day|\b(doubtful|questionable)\b|limited in practice"
                              r"|\bmiss(es|ed|ing)?\b.*\b(games?|weeks?|practice|time|season)\b", re.I)),
        ("team", re.compile(r"\b(re-?)?sign(s|ed|ing)?\b|\b(release[sd]?|waive[sd]?|trade[sd]?|acquire[sd]?|claim(s|ed)?|cuts?)\b"
                            r"|practice squad|free agen", re.I))]
IR_WORD = re.compile(r"\bIR\b")   # capitals only: "ir" inside a word is no injury


def headline_tag(headline):
    """injury or team when a headline is that kind of news, or None."""
    if IR_WORD.search(headline or ""):
        return "injury"
    return next((k for k, rx in TAGS if rx.search(headline or "")), None)


def article_items(articles, espn2sid, names, named_pool=None):
    """ESPN headlines that tag a player Benny knows: headline, time and link; the story stays on ESPN. A roundup that
    tags many players is kept for the players its headline names, or for none (it still shows in the feed). ESPN's tags
    miss players a headline names, so anyone in named_pool ({sid: name}: players who matter, with a name no one else
    has) whose full name is in the headline is added."""
    out = []
    for a in articles:
        ids = []
        for c in a.get("categories") or []:
            if c.get("type") != "athlete":
                continue
            sid = espn2sid.get(str(c.get("athleteId") or (c.get("athlete") or {}).get("id") or ""))
            if sid and sid not in ids:
                ids.append(sid)
        url = ((a.get("links") or {}).get("web") or {}).get("href")
        if not a.get("headline") or not url or a.get("premium"):
            continue
        tagged = bool(ids)
        if len(ids) > ROUNDUP:
            ids = [s for s in ids if named(a["headline"], names.get(s, ""))]
        ids += [s for s, nm in (named_pool or {}).items() if s not in ids and named(a["headline"], nm, last=False)]
        if not tagged and not ids:
            continue
        t = a.get("published") or a.get("lastModified")
        try:
            t = iso(datetime.fromisoformat(t.replace("Z", "+00:00")).astimezone(timezone.utc))
        except (AttributeError, ValueError):
            continue
        it = item("article", f"espn-{a.get('id')}", t, [(s, names.get(s, s)) for s in ids], a["headline"].strip(), None, "ESPN", url)
        it["tag"] = headline_tag(it["title"])
        out.append(it)
    return out


def headline_pool(share, rel):
    """The players a headline can name without ESPN tagging him: QBs, RBs, WRs and TEs who matter, whose full name is
    his alone among Sleeper's players."""
    count = {}
    for v in share.values():
        count[full_name(v[0])] = count.get(full_name(v[0]), 0) + 1
    return {sid: v[0] for sid, v in share.items()
            if v[1] in SKILL and rel.get(sid, 0) >= REL and len(full_name(v[0]).split()) > 1 and count[full_name(v[0])] == 1}


# How long an injured player is expected to be out, read from what the news says about him. The engine's own estimate
# counts from the injury tag alone (one game for Out or Doubtful, four for IR: autoReturnWeek in index.html), which is
# right for a week-to-week tag and wrong for a quarterback reported out indefinitely, who then looks like a top waiver
# add the week after he's hurt. These rules only set a floor on the games he must miss, and the floor comes from words
# that state a duration; nothing here guesses a timeline from a diagnosis.
WEEK_NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
            "10": 10, "12": 12}
SEASON_RX = r"\b(?:out|ruled out|side-?lined|done|gone|shut ?down|suspended|missing|miss(?:es)?|loses?|lost|finished)\b" \
            r"[^,.]{0,18}?\b(?:for|rest of|until|through)\b[^,.]{0,18}?\bseason\b|" \
            r"\b(?:miss(?:es)?|missing|out|done|gone|sidelined|side-lined)\s+(?:the |this |his |regular )?season\b|" \
            r"\b(?:out|miss(?:es)?|missing|gone|done|sidelined)\b[^,.]{0,18}?\b(?:for|rest of|until)\s+20\d\d\b|" \
            r"\b(?:for|to)\s+(?:the\s+)?remainder\s+of\s+(?:the|his|this|20\d\d)\s+season\b|" \
            r"\bseason[- ]ending\b|" \
            r"\b(?:his|the|'s)\s+(?:regular |this |the |20\d\d )?season\s+(?:is\s+)?(?:done|over|finished|through)\b|" \
            r"\b(?:ending|ends|wraps|closes)\b[^,.]{0,16}?\b(?:his|the|this|regular|20\d\d)\b[^,.]{0,12}?\bseason\b|" \
            r"\b(?:won'?t|will not)\b[^,.]{0,20}?\b(?:play|return|be back)\b[^,.]{0,14}?\b(?:again|this season)\b"
NEGATED = re.compile(r"(?:\bnot\b|\bno\b|\bnever\b|n't)[^.]{0,26}$", re.I)
# a season claim inside "he says he doesn't know if…" is a hope, and "possibly"/"could"/"may" is a chance, not a
# report; "likely" and "expected" stay, because that is how a team's own verdict reaches a headline
DOUBT = re.compile(r"(?:doesn'?t know|unsure|uncertain|unclear|not sure|hopes?|hopeful|wants? to|aim(?:s|ing)? to|"
                   r"shoot(?:ing)? for|if he can|whether he|possibly|could|may|might|risk of|fear(?:s)?)\D{0,30}$", re.I)
# strongest first: a season-ending report outranks a week count, which outranks "indefinitely", which outranks
# "week to week" (which only ever restores the tag's own minimum)
TIMELINE_RX = [
    ("season", None, re.compile(SEASON_RX, re.I)),
    ("weeks", 0, re.compile(r"\b(\d+|one|two|three|four|five|six|seven|eight|nine|10|12)[ -]week(?:s)?(?:[- ]long)?"
                            r"(?: injury)?\b|(?:out|miss(?:ing)?|sit(?:ting)?|sideline[d]?|side-lined)\D{0,14}?"
                            r"\b(\d+|one|two|three|four|five|six|seven|eight|nine|10|12)(?: (?:to|or|-) ?\d+)? weeks?\b", re.I)),
    ("indef", 4, re.compile(r"out indefinitely|indefinitely|for the foreseeable future|"
                            r"no (?:set |definitive |fixed |clear )?(?:return )?timeline|no (?:set |definitive |fixed )?"
                            r"return date", re.I)),
    ("wkwk", 1, re.compile(r"week[- ]to[- ]week|day[- ]to[- ]day|short term|not long|few (?:more )?days?"
                           r"|(?:back|return|expected)\D{0,14}(?:this week|next week|week \d)", re.I)),
]
TIMELINE_RANK = {k: len(TIMELINE_RX) - i for i, (k, _, _) in enumerate(TIMELINE_RX)}
CLAUSE_BREAK = re.compile(r"[;:]|\s—\s|\s–\s|\s\|\s|(?<=\S) - (?=\S)|(?<=[?!])(?=\s|$)|\n")
WEEK_WORDS = {str(i): i for i in range(1, 13)} | WEEK_NUM


def clauses(text):
    """A headline cut into the parts that each say one thing, so a timeline is only read about the player named in the
    same part: "Lions OT Sewell (knee) has 'chance' to return in 6 weeks; RB Gibbs (ankle) 'sore'" says nothing about
    Gibbs' return."""
    return [c.strip() for c in CLAUSE_BREAK.split(text or "") if c and c.strip()]


def weeks_in(match):
    """How many weeks a duration says: the first number in it, words or digits, capped at a season."""
    for g in match.groups():
        if g:
            return min(WEEK_WORDS.get(g.lower().strip(), 0), 18)
    return 0


def timeline_signal(text, name, others):
    """How long an absence this text says `name` faces, as {"kind", "games", "quote"}, or None. Headlines call a player
    by his last name, so that's the anchor; what has to hold is that the words sit in the same clause as him and that no
    one else is named in it, which is what keeps "Lions OT Sewell (knee) has 'chance' to return in 6 weeks; RB Gibbs
    (ankle) 'sore'" from giving Gibbs a timeline. A clause that denies it ("not out for the season"), wonders about it
    ("will he return this season?") or only hopes ("unsure if he'll be back") says nothing. And "Brown's season over"
    belongs to Brown alone, even in a clause that mentions someone else."""
    best = None
    text = (text or "").replace("’", "'")
    last = (full_name(name).split() or [""])[-1].lower()
    parts = [c for c in clauses(text) if named(c, name) and not any(named(c, o, last=False) for o in others)]
    for clause in parts:
        for kind, games, rx in TIMELINE_RX:
            m = rx.search(clause)
            if not m:
                continue
            before, after = clause[:m.start()], clause[m.end():m.end() + 30]
            if NEGATED.search(before) or clause.rstrip().endswith("?"):
                continue
            if kind == "season" and m.group(0).startswith("'") and not re.search(rf"\b{re.escape(last)}$", before, re.I):
                continue        # the possessive is someone else's season
            if kind == "season" and (DOUBT.search(before) or re.search(r"\bwon|will\b", m.group(0), re.I)
                                     and not re.search(r"\b(20\d\d|this|the|his)\s+season\b", after, re.I)):
                continue
            g = None if kind == "season" else (weeks_in(m) if kind == "weeks" else games)
            if kind != "season" and not g:      # a season report says "no games left", the rest need a number
                continue
            # quoted back to the reader, so a possessive headline says it plainly: "Brown's season over" -> "season over"
            sig = (TIMELINE_RANK[kind], kind, g, re.sub(r"^'s\s+", "", m.group(0).strip().lower()))
            if best is None or sig[:2] > best[:2]:
                best = sig
    if not best:
        return None
    return {"kind": best[1], "games": best[2], "quote": best[3]}


def inj_estimates(items, rows, names, carried, now, days=FEED_DAYS, history=None):
    """What the news says about how long each listed player is out, as {sid: {"g", "l", "s", "d", "w", "k"}}: the games
    he must miss at least (his own team's games, a bye not counted, from the week he was first listed, which is
    index.html's job to walk), the words it read, the source, that item's date, the week he was first listed and which
    kind of wording it was. Only players on the report get one, and a healthy player loses his. The newest wording wins
    and, on one date, the stronger claim does (and of two claims that agree, the plainer wording), so a later "week to
    week" relaxes an older "out indefinitely" and not the other way round -- though a "week to week" only counts while
    it is still in the feed, being the one kind of line that goes stale. The feed only holds FEED_DAYS and the
    injuries that need an estimate are exactly the ones that outlast it, so each player's own file (`history`:
    {sid: items}, what news/players/<sid>.json keeps) is read too, back to the wider of that window and a week before
    the day he went on the report (`carried[sid]["since"]`) -- a team's report is usually filed the day before the tag
    moves, and that floor is what keeps a past injury's "out for the season" off a new one. An estimate from an earlier
    run (`carried`: {sid: {"w", "since", "est"}}, where `w` is the week he was first listed, both kept across runs by
    scripts/extract_snapshot.py) is kept when nothing says otherwise, so an estimate does not quietly reset when its
    last headline rotates out of the feed."""
    out = {}
    feed_cut = iso(now - timedelta(days=days))
    for row in rows or []:
        sid, status = row[0], row[4]
        if not status or not re.match(r"(out|doubtful|ir|pup|sus|na|questionable)", status, re.I):
            continue
        name = names.get(sid) or row[1]
        others = [n for k, n in names.items() if k != sid and n]
        seen = carried.get(sid) or {}
        since = seen.get("since")
        # a team's report is usually filed the day before the tag moves, so his own wording counts from a week before it
        back = feed_cut
        if since:
            try:
                back = iso(datetime.strptime(since, "%Y-%m-%d") - timedelta(days=7))
            except ValueError:
                pass
        cut = min(back, feed_cut)
        found = None
        pool, own = {}, (history or {}).get(sid) or []
        for it in list(items) + list(own):
            if it.get("t", "") < cut or it.get("id") in pool or sid not in it.get("ids", []):
                continue
            pool[it.get("id")] = it
        for it in pool.values():
            sig = timeline_signal(it.get("title", ""), name, others)
            if sig and sig["kind"] == "wkwk" and it.get("t", "") < feed_cut:
                sig = None        # "week to week" is perishable: only news still in the feed relaxes a tag to one game
            if not sig:
                continue
            rank = (it["t"], TIMELINE_RANK[sig["kind"]], -len(sig["quote"]))
            if not found or rank > (found["t"], TIMELINE_RANK[found["kind"]], -len(found["quote"])):
                found = dict(sig, t=it["t"], src=it.get("src") or "news")
        if not found:
            if seen.get("est"):
                out[sid] = seen["est"]
            continue
        g = found["games"]
        out[sid] = {"g": None if found["kind"] == "season" else max(1, min(int(g), 18)),
                    "l": found["quote"], "s": found["src"], "d": found["t"][:10],
                    "w": seen.get("w"), "k": found["kind"]}
    return out


def merge(old, new, now, days=FEED_DAYS, cap=FEED_MAX):
    """The feed: new items added once (by id), the last `days`, newest first, at most `cap`."""
    have = {i["id"] for i in old}
    items = old + [i for i in new if i["id"] not in have]
    cut = iso(now - timedelta(days=days))
    items = [i for i in items if i["t"] >= cut]
    items.sort(key=lambda i: (i["t"], i["id"]), reverse=True)
    return items[:cap]


def player_items(old, new, cap=PLAYER_MAX):
    have = {i["id"] for i in old}
    items = old + [i for i in new if i["id"] not in have]
    items.sort(key=lambda i: (i["t"], i["id"]), reverse=True)
    return items[:cap]


def fresh(new, seen):
    """Drop items already written in an earlier run (an id can come back after it leaves the 14-day feed)."""
    out, s = [], set(seen)
    for i in new:
        if i["id"] not in s:
            out.append(i)
            s.add(i["id"])
    return out


def slow_due(st, key, now):
    at = st.get("slow", {}).get(key)
    if not at:
        return True
    return (now - datetime.fromisoformat(at.replace("Z", "+00:00"))).total_seconds() >= SLOW_HOURS * 3600


def fetch_json(url, timeout=30):
    req = urllib.request.Request(url, headers={"Accept-Encoding": "gzip", "User-Agent": "bennyspicks.us"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = r.read()
        if r.headers.get("Content-Encoding") == "gzip":
            body = gzip.decompress(body)
    return json.loads(body)


def read(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def write(path, obj):
    """Write JSON only when it changed; returns whether it did."""
    text = json.dumps(obj, separators=(",", ":"), ensure_ascii=False)
    try:
        with open(path, encoding="utf-8") as f:
            if f.read() == text:
                return False
    except OSError:
        pass
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    return True


def warn(msg):
    print(f"WARNING news: {msg}", file=sys.stderr)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--snapshot", default=os.path.join(ROOT, "snapshot.json"))
    ap.add_argument("--out", default=os.path.join(ROOT, "news"))
    ap.add_argument("--offline", action="store_true", help="skip ESPN, Sleeper and nflverse (snapshot and team changes only)")
    a = ap.parse_args()
    now = datetime.now(timezone.utc).replace(microsecond=0)

    snap = read(a.snapshot)
    if not snap or not snap.get("proj"):
        sys.exit("news: no snapshot to read")
    share = (read(os.path.join(ROOT, "share-players.json"), {}) or {}).get("p", {})
    pids = (read(os.path.join(ROOT, "player-ids.json"), {}) or {}).get("ids", {})
    st_path = os.path.join(a.out, "state.json")
    st = read(st_path, {}) or {}
    feed = read(os.path.join(a.out, "feed.json"), {}) or {}

    names = {sid: v[0] for sid, v in share.items()}
    names.update({r[0]: r[1] for r in snap["proj"]})
    rel = relevance(st, snap["proj"], snap.get("prevPPG"))
    st["rel"] = rel

    # a snapshot no newer than the last one read (a revert, a local run on an old file) would report changes backwards
    snap_at = snap.get("createdAt") or ""
    if snap_at and st.get("snap_at") and snap_at <= st["snap_at"]:
        warn(f"injury tags skipped: snapshot {snap_at} is no newer than the last one read ({st['snap_at']})")
        new = []
    else:
        new = injury_events(st, snap["proj"], rel, now)
        if snap_at:
            st["snap_at"] = snap_at
    if share:
        new += team_events(st, share, rel, now)
    trend = feed.get("trend")
    espn2sid = {str(v[0]): sid for sid, v in pids.items() if v[0]}
    if not a.offline:
        st.setdefault("slow", {})
        if slow_due(st, "depth", now):
            try:
                sys.path.insert(0, os.path.join(ROOT, "scripts", "model"))
                import nflverse as nv
                gsis2sid = {v[1]: sid for sid, v in pids.items() if v[1]}
                chart = depth_chart(nv.frame("depth_charts_{s}.csv", int(snap["season"]), 12), gsis2sid, espn2sid)
                if chart:
                    new += depth_events(st, chart, names, rel, now)
                    st["slow"]["depth"] = iso(now)
            except Exception as e:  # noqa: BLE001 (a moved or reshaped file: skip this source this run)
                warn(f"depth charts skipped ({e.__class__.__name__}: {e})")
        # every run, so the sidebar's "last 24 hours" is never most of a day old (two calls each 3 hours)
        try:
            adds = [(x["player_id"], int(x["count"])) for x in fetch_json(TRENDING.format(kind="add"))]
            drops = [(x["player_id"], int(x["count"])) for x in fetch_json(TRENDING.format(kind="drop"))]
            new += trend_events(st, adds, names, now)
            trend = {"add": [list(x) for x in adds], "drop": [list(x) for x in drops], "at": iso(now)}
            st["slow"].pop("trend", None)
        except Exception as e:  # noqa: BLE001
            warn(f"Sleeper trending skipped ({e.__class__.__name__}: {e})")
        try:
            arts = article_items(fetch_json(ESPN_NEWS).get("articles", []), espn2sid, names, headline_pool(share, rel))
            # the first run takes the headlines as they are (they're news either way); later runs add the new ones
            new += arts
        except Exception as e:  # noqa: BLE001
            warn(f"ESPN headlines skipped ({e.__class__.__name__}: {e})")

    new = fresh(new, st.get("seen", []))
    st["seen"] = (st.get("seen", []) + [i["id"] for i in new])[-SEEN_MAX:]
    old = feed.get("items", [])
    for i in old:   # headlines written before tags were, or by an older classifier
        if i.get("k") == "article":
            i["tag"] = headline_tag(i.get("title"))
    items = merge(old, new, now)
    changed = write(os.path.join(a.out, "feed.json"), {"v": 1, "updated": iso(now), "items": items, "trend": trend or {"add": [], "drop": [], "at": None}})

    # How long the news says each listed player is out, folded onto snapshot.json for the app's expected return
    # (injEst → injEstOf/returnWeek in index.html). The feed only holds 14 days, so the day and week he was first
    # listed are carried over from the snapshot this run just read, his own news file is read alongside the feed,
    # and an estimate with no matching headline left is carried over too.
    prev_est = (snap.get("injEst") or {}) if snap.get("season") == snap.get("detSeason") else {}
    prev_log = (snap.get("injLog") or {}) if snap.get("season") == snap.get("detSeason") else {}
    carried = {}
    for sid, seen in prev_log.items():     # only players still on the report
        e = prev_est.get(sid)
        carried[sid] = {"w": (e or {}).get("w") or seen[2],
                        "since": (e or {}).get("d") or (seen[3] if len(seen) > 3 else None), "est": e}
    listed = [r[0] for r in snap["proj"] if r[4] and re.match(r"(out|doubtful|ir|pup|sus|na|questionable)", r[4], re.I)]
    hist = {}
    for sid in listed:
        own = (read(os.path.join(a.out, "players", f"{sid}.json"), {}) or {}).get("items") or []
        if own:
            hist[sid] = own
    est = inj_estimates(items, snap["proj"], names, carried, now, history=hist)
    if write(os.path.join(a.out, "est.json"), {"v": 1, "updated": iso(now), "est": est}) and snap.get("injLog") is not None:
        snap["injEst"] = est
        with open(a.snapshot, "w", encoding="utf-8") as f:
            json.dump(snap, f, ensure_ascii=False, separators=(",", ":"))

    by_player = {}
    for i in new:
        for sid in i["ids"]:
            by_player.setdefault(sid, []).append(i)
    for sid, its in by_player.items():
        p = os.path.join(a.out, "players", f"{sid}.json")
        old = (read(p, {}) or {}).get("items", [])
        write(p, {"v": 1, "id": sid, "items": player_items(old, its)})
    write(st_path, st)
    kinds = {}
    for i in new:
        kinds[i["k"]] = kinds.get(i["k"], 0) + 1
    print(f"news: {len(new)} new item(s) {kinds or ''}; feed {len(items)} item(s), {len(by_player)} player file(s) updated{'' if changed else ' (feed unchanged)'}")


if __name__ == "__main__":
    main()
