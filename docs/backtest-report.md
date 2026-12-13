# Backtest: how Benny's projections and Waivers advice held up

*December 11, 2026. Replays of 2025 weeks 2-18 and 2026 weeks 1-13, scored against what players actually scored.*

This backtest rebuilds the data the site would have had before each past week's first kickoff, runs the site's own
`index.html` on it, and checks every forecast and every Waivers suggestion against the results. Every number below
comes from the model as it is in `index.html` today: the trained projection for QB, RB, WR and TE numbers, Benny's
hand-tuned numbers for Waivers values and moves, kickers and D/STs, with the measured weather cost (`WX_FIX`) taken off
every projection, the trained one and the hand-tuned one alike.

## The short version

| | The model today | Sleeper's projection alone |
|---|---|---|
| **Average miss per player, per week** (7,537 player-weeks scored) | **5.00 pts** | 5.09 pts |
| Average miss, 2025 weeks 2-18 | **5.01** | 5.13 |
| Average miss, 2026 weeks 1-13 | **5.00** | 5.04 |
| Bias, from the site's own frozen 2026 forecasts (the 10 played weeks) | +0.02 | – |
| Share of scores inside the "likely range" (should be 50%) | 51.2% | – |
| Chance to outscore: when Benny leans hard (80%+, about 85% on average), how often he's right | 84% | – |
| Chance-to-outscore score (Brier, lower is better), 2025 / 2026 | 0.218 / 0.215 | – |
| Waivers' week-by-week values (next 1-4 weeks): average miss, and how far too low on average | 4.25, 0.30 low | – |
| **Waivers Best move: gain shown vs. gain that happened** (297 moves) | +6.3 shown, **+7.8** happened | – |
| Best moves that actually helped | 66% | – |

In plain terms:

- **Benny's weekly projections are more accurate than Sleeper's in every split.** Over 2025 weeks 2-18 he misses by
  5.01 points a player-week against Sleeper's 5.13; over 2026 weeks 1-13 by 5.00 against 5.04. Judged from the site's
  own frozen 2026 forecasts (the ten played weeks) the numbers are unbiased: +0.02 a player-week over 2,252 rows,
  missed by 4.97 on average. Fantasy scores are mostly noise: even a perfect model would miss by several points
  a week.
- **The likely ranges hold what they should.** 51.2% of scores land inside a range meant to hold half of them, 81.0%
  inside the 80% range, 89.7% inside the 90% range. The 15% widening (`SD_SCALE`) is what made them honest.
- **The 20-point tails are still optimistic.** Where the site implies a 39% chance of 20 points it happened 32% of the
  time (965 player-weeks); 57% implies 51% (318) and 71% implies 55% (11). The low end runs the other way: an implied
  2% happened 4% (4,677). Fitting a slope to the chance of 10, 15 or 20 points gives under 1 every time, with its whole
  week-blocked interval below 1, so the tail is genuinely too fat.
- **Waivers advice helps, and promises less than it delivers.** Across 297 Best moves the shown gain averaged +6.3
  points over the window, and the lineup gained +7.8 (± 0.8); 66% helped, 64% in the 2026 weeks. TE and RB adds are
  discounted by a realization factor before the move is shown (`REALIZE`, below).
- **The slow-start rule fires only for a running back, receiver or tight end who changed teams since last season**
  (the Jennings pattern). It no longer fires for rookies, players without a last season, or quarterbacks: for those, a
  projection well above their early games usually means a real new role.

## How the test works

1. **Historical data** (`scripts/backtest/build_fixtures.py`). For each week it writes a data bundle in the exact format
   the site's export uses. The bundle holds Sleeper's projections for that week, Sleeper's weekly stats for the earlier
   weeks of the season, last season's totals, ESPN's schedule and betting lines, kickoff weather, team records from
   earlier results, and defensive personnel. Nothing from the week's games goes in: results are kept in a separate file
   that the page never sees. A few things can't be recovered exactly and are approximated (see
   [Limitations](#limitations)).
2. **Replay** (`scripts/backtest/replay.py` + `driver.html`). It serves the repo, opens `index.html?fixture=…#selftest`
   in headless Chrome for each week, and collects every player's forecast, his Waivers values for the next four weeks,
   and the Waivers moves for 13 fantasy rosters:
   - the reviewer's 17-player roster from `tests/selftest.html`;
   - all 12 teams of a 12-team league drafted from week-1 projections, held fixed all season.

   `index.html` is not changed. To test other constant values, the harness rewrites the handful of functions that
   hold those constants inside the page. Each week it checks that, at the shipped values, the rewritten model gives
   exactly the same numbers as the original. It did, for all 30 weeks.
3. **Scoring** (`scripts/backtest/analyze.py`) reuses `scripts/calibrate.py`'s `evaluate()` (range coverage, chance of
   20+, chance to outscore, average miss vs. Sleeper), adds the checks below, and simulates each Waivers move with
   real scores.

**Fidelity check.** The live site froze its own pregame forecasts for 2026 weeks 4-13 (`forecasts/`). `analyze.py wxlive`
scores those live numbers directly and prints them beside the replay's hand-tuned-path rows for the same ten weeks.

"Average miss" below is the mean absolute error, in PPR points. Forecasts are scored only for players who played and
whom Benny projected at 3+ points, as `calibrate.py` does. D/STs are left out, because the site scores them itself.

## How accurate is the model today

### By position, week and projection size

| Group | Player-weeks | Benny's miss | Sleeper's miss | Benny too high by | Sleeper too high by | Inside range (target 50%) |
|---|---|---|---|---|---|---|
| All | 7,537 | 5.00 | 5.09 | -0.09 | 0.42 | 51.2% |
| QB | 901 | 6.00 | 6.26 | 0.32 | 1.72 | 52.9% |
| RB | 1,774 | 5.21 | 5.26 | -0.11 | 0.24 | 52.0% |
| WR | 2,730 | 5.12 | 5.20 | -0.12 | 0.41 | 50.6% |
| TE | 1,235 | 4.61 | 4.69 | -0.12 | 0.18 | 50.8% |
| K | 897 | 3.79 | 3.80 | -0.34 | -0.19 | 50.2% |
| 2025 weeks 2-18 | 4,291 | 5.01 | 5.13 | 0.05 | 0.65 | 51.6% |
| 2026 weeks 1-13 | 3,246 | 5.00 | 5.04 | -0.28 | 0.11 | 50.6% |
| Weeks 1-4 | 1,864 | 5.07 | 5.08 | -0.15 | 0.19 | 47.3% |
| Weeks 5-9 | 2,409 | 5.00 | 5.05 | -0.23 | 0.20 | 50.3% |
| Weeks 10-14 | 2,190 | 4.93 | 5.04 | 0.09 | 0.69 | 54.4% |
| Weeks 15-18 | 1,074 | 5.05 | 5.29 | -0.05 | 0.74 | 53.5% |
| Projected 3-8 | 3,202 | 3.94 | 4.05 | -0.40 | 0.11 | 47.7% |
| Projected 8-12 | 2,092 | 5.01 | 5.05 | -0.03 | 0.44 | 52.6% |
| Projected 12-16 | 1,177 | 6.25 | 6.31 | -0.13 | 0.50 | 54.5% |
| Projected 16+ | 1,066 | 6.82 | 6.95 | 0.75 | 1.18 | 55.2% |

Benny beats Sleeper in every split. The margin is widest late in the season (weeks 15-18: 5.05 against Sleeper's 5.29),
where his blend with each player's scoring form has the most form to work with, and thinnest in weeks 1-4 (5.07 to
5.08), when that form is a game or two of noise. Both run high on quarterbacks: Sleeper by 1.7 points a game, Benny by
0.32. Both also run high on the biggest projections. Benny's projections sit 0.09 points under what his players
scored.

### Are the "chance" numbers honest?

| Benny said "chance of 20+" | Happened | n | | Benny said "chance to outscore" | Happened | pairs |
|---|---|---|---|---|---|---|
| 2% | 4% | 4,677 | | 52% | 52% | 31,931 |
| 19% | 16% | 1,566 | | 60% | 61% | 53,192 |
| 39% | 32% | 965 | | 72% | 73% | 48,596 |
| 57% | 51% | 318 | | 85% | 84% | 12,963 |
| 71% | 55% | 11 | | | | |

The chance to outscore is honest at every strength, the strong end included: the strongest bin promises 85% and gives
84%. The chance of a 20-point game is too high where the model is confident: 39% implied becomes 32%, 57% becomes 51%,
71% becomes 55% (11 rows), and the smallest bin undercalls (2% implied, 4% happened). The top tail is where a dud
(injury exit, game script) costs most.

**The tail is too fat, and a normal curve is still the best fix available.** `python3 scripts/backtest/analyze.py tail`
fits one straight line in logit space to the chance of 10, 15 and 20 points, on the live frozen weeks and on the replay,
with week-blocked bootstrap intervals. Its calibration slope is below 1 in all six fits with its whole interval below 1:
0.74 [0.63-0.86] and 0.71 [0.65-0.77] for 10+, 0.61 [0.47-0.77] and 0.57 [0.51-0.65] for 15+, 0.51 [0.34-0.73] and
0.53 [0.46-0.62] for 20+. Fitting that line on the earlier weeks and scoring it on the later ones made held-out Brier
worse in eleven of twelve directions. Why it fails is visible in the bins: the shape is too peaked in the middle band
(a 30-50% chance of 10+ lands 2.6 points of probability too high) and too thin below a 10% chance (3.7% implied, 11.7%
happened), and a single-slope correction trades one against the other. A milder correction, its strength chosen by Brier
on the training weeks, gained 0.0000 to 0.0008 of held-out Brier - inside one to two standard errors, and lost 0.0003 in
one direction - while the average error on the probability itself got worse in eleven of twelve directions, by 0.002 to
0.012. Nothing was changed and the normal curve stands.

### Is the likely range the right width?

| | Avg. spread the model assumed (sd) | Actual spread of misses | Inside 50% range | Inside 80% range | Inside 90% range | Below the range | Above the range |
|---|---|---|---|---|---|---|---|
| All | 6.74 | 6.54 | 51.2% | 81.0% | 89.7% | 26.5% | 22.3% |
| QB | 8.33 | 7.53 | 52.9% | 81.0% | 90.8% | 25.9% | 21.2% |
| RB | 6.97 | 6.91 | 52.0% | 81.1% | 88.7% | 26.7% | 21.3% |
| WR | 6.85 | 6.68 | 50.6% | 81.2% | 90.1% | 26.9% | 22.5% |
| TE | 6.27 | 6.01 | 50.8% | 81.5% | 90.0% | 27.4% | 21.8% |
| K | 4.97 | 4.76 | 50.2% | 79.3% | 89.3% | 24.6% | 25.2% |

The widths fit. To put half of all scores inside the middle range the widths would need a scale of 0.98 (0.93-1.00 by
position): `sd × 1.15` (`SD_SCALE`, shipped) lands the ranges where they should be.

### Bias by game situation (positive = projected too high)

| Situation | Player-weeks | Benny | Sleeper |
|---|---|---|---|
| Home | 3,772 | -0.16 ± 0.11 | +0.34 |
| Away | 3,752 | -0.02 ± 0.11 | +0.50 |
| Dome or closed roof | 2,560 | -0.13 ± 0.13 | +0.20 |
| Outdoors, fair weather | 3,673 | -0.07 ± 0.11 | +0.33 |
| **Outdoors, rough weather** (wind, rain, snow or cold) | 1,291 | **-0.07 ± 0.18** | +1.10 |
| Favored by 7+ | 1,044 | -0.19 ± 0.21 | +0.11 |
| Favored by 0.5-6.5 | 2,754 | -0.15 ± 0.13 | +0.28 |
| Underdog by 0.5-6.5 | 2,706 | -0.11 ± 0.13 | +0.48 |
| **Underdog by 7+** | 1,020 | +0.21 ± 0.19 | **+0.91** |
| Team total 26+ | 1,448 | -0.30 ± 0.19 | -0.11 |
| Team total under 20 | 1,885 | +0.10 ± 0.14 | +0.86 |

Home and away don't differ beyond noise. **The storm-game bias is gone and it did not overshoot.** Outdoors in rough
weather the replayed rows now sit 0.07 points under what his players scored (-0.07 ± 0.18 over 1,291 rows), where
Sleeper runs 1.10 high. What one unit of weather load really costs is 2.8 points for a quarterback, 1.3 for a receiver
and 0.75 for a tight end, and the measured weather cost (`WX_FIX`) comes off every projection - the hand-tuned number on
top of its own factor, the trained number on its own.

What is left after `WX_FIX`, fitted per position on 2025 with the shipped code (`analyze.py ctxfit`), is -0.41 ± 0.86
for a quarterback, +0.24 ± 0.44 for a receiver, -0.04 ± 0.58 for a tight end and +0.03 ± 0.56 for a running back: no
residual cost anywhere inside its own uncertainty. Kickers are the exception at +1.39 ± 0.55, because nothing is taken
off them, and they stay an open question: the site's live forecasts and the replay disagree about kickers, so no kicker
correction ships. Pooled over all 30 weeks the weather slope still in the model is 0.03 ± 0.65 for a quarterback,
0.12 ± 0.35 for a receiver, -0.06 ± 0.45 for a tight end and 0.31 ± 0.34 for a running back. The replay fits no
running-back cost and the model applies none.

Held out on 2026 alone the same section says the shipped amount is a shade strong: 499 rough-weather rows run 0.53
points low with the shipped correction, and every extra correction it tries (additive, continuous, multiplicative, half
strength, weather-by-position) makes that worse or costs accuracy in the other direction. So over 30 weeks the storm
bias is -0.07 and on 2026 weeks alone it is -0.53. That is why the fitted amount stays at the pooled value instead of
being refitted to one season.

`analyze.py wxlive` scores the live numbers on the ten frozen 2026 weeks: +0.02 bias overall, +0.64 still in rough
weather among what users were shown. The replay's hand-tuned-path rows for the same ten weeks run -0.28 overall and -0.63
in rough weather. Benny already corrects most of Sleeper's over-projection of big underdogs and low-total games, and a
small +0.21 ± 0.19 is left when his team is a 7+ point underdog.

### Waivers' week-by-week values

Waivers' values for the next 1-4 weeks were, on average, 0.30 points too low (miss 4.25 over 29,668 value-weeks). A
forecast is scored only where the player played and Benny projected him at 3+ points, which leaves 7,537 player-weeks
for the tables above; taking the weather cost off storm-game projections pushed 93 rows under that line. By group:

| Group | Value-weeks | Value minus what he scored |
|---|---|---|
| Flagged as a slow start (projDoubt) | 7 | **-7.7** (valued far too low) |
| Smaller role (reduced) | 567 | -2.0 |
| Bigger role (expanded) | 380 | -1.9 |
| Running backs | 6,689 | -0.65 |
| Tight ends | 7,104 | -0.34 |
| Receivers | 10,997 | -0.29 |
| Kickers | 2,556 | -0.00 |
| Quarterbacks | 2,322 | +0.50 |
| Changed teams since last season | 3,409 | +0.50 |

The slow-start rule now fires rarely by design (7 value-weeks: it needs a player who changed teams); what it flags is
still valued far too low. It fires only where a move explains the shortfall because, for rookies growing into a role
and backups taking over, Sleeper's higher projection was right more often (see change 5 below).

## Waivers audit

Each Best move is replayed with real scores over the window Waivers used (4 weeks, 3 for kickers and D/STs). In every
week, the lineup is set by that week's forecasts, with and without the move. The realized gain is the difference in
points that lineup actually scored. As in `computeWaivers`, an empty slot goes to a streamer (the third-best free agent)
from the next week on.

| Group | Best moves | Gain shown | Gain shown, lineup only | Gain that happened | ± | Helped |
|---|---|---|---|---|---|---|
| All | 297 | +6.3 | +5.4 | **+7.8** | 0.8 | 66% |
| 2025 | 175 | +6.8 | +5.8 | +8.2 | 1.0 | 68% |
| 2026 | 122 | +5.6 | +4.8 | +7.3 | 1.2 | 64% |
| Adding a QB | 94 | +9.4 | +8.2 | +11.9 | 1.4 | 74% |
| Adding a RB | 61 | +5.5 | +4.1 | +6.0 | 1.7 | 52% |
| Adding a WR | 45 | +6.4 | +5.2 | +7.9 | 1.9 | 71% |
| Adding a TE | 51 | +2.8 | +2.3 | +4.3 | 2.1 | 57% |
| Adding a K | 13 | +6.1 | +6.0 | +4.8 | 1.7 | 92% |
| Adding a D/ST | 33 | +4.6 | +4.5 | +6.2 | 2.3 | 67% |
| Big name (10+ a game last season, or projected) | 139 | +7.8 | +6.8 | +8.9 | 1.2 | 68% |
| Slow start (flagged, or scoring under 60% of the projection) | 30 | +6.2 | +4.9 | +9.9 | 2.8 | 73% |
| Changed teams | 68 | +7.7 | +6.6 | +10.1 | 1.7 | 69% |
| Borrowed role (a teammate's injury) | 25 | +6.8 | +5.6 | +6.7 | 2.4 | 64% |
| Big name + slow start | 13 | +5.4 | +4.6 | +8.4 | 3.0 | 77% |
| None of those flags | 125 | +4.8 | +4.0 | +6.7 | 1.1 | 64% |
| Every non-marginal move listed, not just the best | 923 | +5.2 | +4.4 | +8.1 | 0.5 | 69% |

TE and RB adds are multiplied by a realization factor before the move is made and shown (`REALIZE`: 0.43 for a tight
end, 0.73 for a running back), and confidence is capped with it (`REALIZE_CONF`: a TE move is never called high
confidence, an RB move not above medium). The factors were measured from replayed TE and RB gains with
`analyze.py waivers`; the table shows the advice given with the factors in place.

"Gain shown, lineup only" leaves out the bench-insurance credit that `depthValue` adds to the shown gain (about 0.9
points a move). The realized gain can't include that credit. With the realization factors in, the realized gain now
runs above the shown gain on average.

How well the shown gain predicts the realized one: the correlation is 0.36, and the realized gain rises about 1.02
points per point shown - a move shown at +10 delivers about +10 on average. Any single move is still noisy: the
average over 297 moves carries a ± of 0.8.

**The 15 worst Best moves** (the model as shipped; one row per roster and player, since a fixed roster gets the same
advice several weeks running):

| Week | Roster | Add | Drop | Shown | Happened | Flags | Reason Waivers gave |
|---|---|---|---|---|---|---|---|
| 2025 wk 13 | F | Browns D/ST | Vikings D/ST | +3.4 | -26.0 | – | CLE projects more than MIN in 3 of 3 weeks, +1.2 a week; better this week |
| 2025 wk 13 | J | Browns D/ST | Bengals D/ST | +5.4 | -22.0 | – | Raises your usual lineup by +1.1 at D/ST, your weak spot; CLE projects more than CIN in 3 of 3 |
| 2026 wk 2 | K | Jayden Reed, WR GB | Malachi Fields | +6.2 | -18.8 | big name | Raises your usual lineup by +2.2 at WR, your weak spot; starts all 4 |
| 2025 wk 12 | A | Troy Franklin, WR DEN | Bhayshul Tuten | +4.9 | -17.2 | – | Matchup play: starts 3 of the next 4 weeks (WR/FLEX) |
| 2025 wk 11 | H | Cade Otton, TE TB | – | +2.4 | -19.7 | big name | Raises your usual lineup by +1.6 at TE, your weak spot; starts 3 of the next 4 |
| 2025 wk 3 | F | Darnell Mooney, WR ATL | – | +5.0 | -16.5 | big name | Starts 2 of the next 4 weeks (FLEX); 3.7 of the gain is this week |
| 2025 wk 4 | J | Bryce Young, QB CAR | – | +11.7 | -9.7 | big name | Raises your usual lineup by +2.3 at QB, your weak spot; starts 3 of 4 |
| 2026 wk 5 | G | Mike Washington Jr., RB LV | Rashid Shaheed | +9.9 | -11.4 | slow start, borrowed role | Handcuff: about 13.3 a game if Ashton Jeanty misses time |
| 2025 wk 5 | D | Troy Franklin, WR DEN | Xavier Legette | +7.0 | -14.2 | big name | Starts all 4 of the next 4 weeks |
| 2026 wk 12 | E | Chig Okonkwo, TE WAS | – | +2.3 | -18.1 | big name, team change | Fills your weak TE spot; starts all 4 |
| 2026 wk 8 | B | Malik Washington, WR MIA | – | +5.8 | -14.6 | – | Fills your weak WR spot; starts all 4 (WR/FLEX); soft upcoming schedule |
| 2025 wk 8 | F | Kendrick Bourne, WR SF | – | +8.9 | -11.3 | team change | Short-term cover: starts 1 of the next 4 weeks; 8.2 of the gain is this week (Nacua on bye) |
| 2026 wk 5 | D | Baker Mayfield, QB TB | – | +1.9 | -17.8 | big name | Out now, counted from week 6; fills your weak QB spot |
| 2025 wk 8 | I | Kendrick Bourne, WR SF | Marvin Harrison Jr. | +9.6 | -8.9 | team change | Short-term cover: starts 2 of the next 4 weeks; 9.3 of the gain is this week (SNjigba on bye) |
| 2025 wk 2 | E | Bo Nix, QB DEN | Xavier Worthy | +11.7 | -6.1 | big name | Raises your usual lineup by +3.1 at QB, your weak spot; starts all 4 |

The misses fall into three patterns:

1. **A pickup QB who starts over the roster's own QB and has a bad stretch** (Young, Mayfield, Nix). The model starts
   whoever projects higher, so a small edge in the forecast becomes a full swap.
2. **Short-term cover at D/ST and TE**: adds valued on head-to-head edges or bye-week and injury coverage, which swing
   hard against (the two Browns D/ST swaps, Okonkwo, Otton).
3. **Borrowed roles and big names on the way back** (Reed returning, Franklin, Mooney, Bourne covering an injured
   teammate's work).

**The Jennings case itself.** In the 2026 replay Jauan Jennings is never the player a roster is told to add, in any
week, across the whole replay file - the slow-start rule and `bumpOf` keep him out of the suggestions. He is on the
other side of four week-1 moves for one roster, dropped for a quarterback or a depth add. The fix works for the case
that was reported.

## The five shipped changes, each measured by switching it off

`replay.py sweepoff` replays all 30 weeks as the page ships, then again with one change switched off at a time and once
with all five off. Every number below is what the model **loses** when the change is taken away, so positive means worse
without it. 2025 weeks 2-18 were used to choose these values and **the 2026 weeks were never used for choosing**, so the
2026 columns are the honest test. The replay matches the page exactly on every week. Coverage is the share of scores
inside the 50% likely range, measured on the replay's own rows - a slightly wider set than the 7,537 in the forecast
tables, which is why the base row reads 51.6% here and 51.2% there.

| Change switched off | Weekly miss, 2025 | Weekly miss, **2026 held out** | Waivers values miss, 2025 / **2026** | Range coverage, 2025 | Player-weeks moved |
|---|---|---|---|---|---|
| Base: the model as it ships | 5.008 | **5.004** | 5.255 / **5.189** | 51.6% | - |
| 1. Follow Sleeper when it projects a player *below* his form | +0.025 | **+0.024** | +0.040 / **+0.042** | 51.0% | 1,567 |
| 2. Count usage (targets, carries) in each player's scoring form | +0.013 | **+0.002** | +0.018 / **+0.013** | 51.9% | 3,011 |
| 3. Waivers: future matchups at half strength | 0.000 | **0.000** | +0.042 / **+0.051** | 51.6% | - |
| 4. Widen the likely range by 15% | 0.000 | **0.000** | 0.000 / **0.000** | 45.1% | - |
| 5. Slow-start rule only for RB/WR/TE who changed teams | +0.002 | **+0.007** | +0.001 / **0.000** | 51.7% | 28 |
| **All five switched off** | **+0.053** | **+0.047** | **+0.114 / +0.110** | **45.0%** | 3,611 |

How to read it:

- Taking all five away costs 0.053 points per player-week in 2025 and 0.047 in the held-out 2026 weeks - about 1% of the
  average miss. Most of a week's score is luck no model can see, so this is the size of what good tuning is worth.
- Change 3 works only on the weeks after this one, so its weekly columns are flat by design. It is the largest single
  mover of the value miss: +0.042 in 2025 and +0.051 in 2026 without it.
- Change 4 moves no mean at all, only the width of the range, which is what it is for. Without it the 50% range catches
  45.1% of 2025 scores and 44.4% of 2026 ones instead of 51.6% and 50.6%.
- Change 2's switch removes usage from each game's scoring form but not from the current-form rating, so +0.013 and
  +0.002 are a floor on what it is worth, not its full size.
- "Player-weeks moved" counts the players whose projection differs once the change is off. Changes 3 and 4 leave the
  weekly projection alone, which is why they show none.

### 1. Follow Sleeper when it projects a player below his form

Today the weekly projection is 60% Sleeper and 40% the player's scoring form, whichever way they disagree. The data
says the two directions behave differently:

- **When Sleeper projects a player *below* his scoring form**, the best weight on Sleeper was about 1.0 at every ratio.
  Sleeper is usually reacting to something the average can't see, such as a smaller role, an injury, a tough matchup or
  a hot streak about to cool.
- **When Sleeper projects him *above* his form**, about 0.4-0.5 was best.

The change: when the projection is under his form, the projection counts 90% (`PROJ_DOWN = 0.9`), both this week and in
Waivers' values. The "Smaller role" label still starts at half his average.

An alternative was to raise `ROLE_LO` from 0.5 to 0.8-0.9. That gave about the same accuracy, but it would label
hundreds of ordinary players "Smaller role". That's why the rule was built separately from the label.

### 2. Count usage in each player's scoring form

Recent usage predicts next week better than recent fantasy points. Over 2025 weeks 10-18 and 2026, predicting the next
game from each player's last three games:

| Position | Next-game miss from last-3 points | from last-3 usage | Correlation, points / usage |
|---|---|---|---|
| All | 4.43 | **4.26** | 0.63 / **0.65** |
| QB | 6.86 | 6.82 | 0.33 / 0.33 |
| RB | 4.61 | **4.37** | 0.63 / **0.66** |
| WR | 4.42 | **4.32** | 0.57 / **0.58** |
| TE | 3.35 | **3.21** | 0.59 / **0.63** |

Usage means each game re-scored from its volume. The rates were fitted on 2025 weeks 1-9 and are rounded in the code:

- QB: -0.19 + 1.05 per carry + 0.42 per pass attempt
- RB: -0.37 + 1.24 per target + 0.77 per carry
- WR: +0.06 + 1.74 per target + 0.68 per carry
- TE: -0.00 + 1.90 per target + 0.57 per carry

Snap share helped a little more on its own, but the page's weekly rows don't carry snaps. Adding usage directly on top
of Benny's final forecast gained nothing, because Sleeper's projection already reflects usage. Where it helps is
`formOf`: each game counts 75% usage-based points and 25% actual points (`USAGE_W = 0.75`). TD luck then counts less in
the scoring form. Usage is converted to the user's scoring format the same way the points are.

### 3. Waivers: future matchups at half strength

Waivers scales each future week by that opponent's points allowed. In both 2025 and 2026 those future-week adjustments
worked best at a third to a half of their current strength (none at all was better than full strength too): a matchup
weeks away is much less certain than this week's. The change is `MATCHUP_FUT = 0.5` in `matchupMult`, the conservative
end of that range. Halving it once more on top of the shipped value still lowers the Waivers value miss by 0.003 in 2025
and 0.008 in the 2026 weeks, the one patch of the five that still moves a number. This week's projection doesn't use
`matchupMult`, so only Waivers values change, along with the schedule shading and the "soft/tough upcoming schedule"
notes, which now need a bigger difference to appear.

### 4. Widen the likely range by 15%

`sd × 1.15` (`SD_SCALE`). Coverage with it, over all 30 weeks: 51.2% inside the middle range, 81.0% inside the 80%
range, 89.7% inside the 90% range (tables above). "Chance to outscore" is honest at the strong end (85% implied, 84%
happened). The chance-to-outscore score is 0.218 (2025) and 0.215 (2026).

### 5. Narrow the slow-start rule to players who changed teams

The rule now fires only for running backs, receivers and tight ends who changed teams since last season (the Jennings
pattern). It no longer fires for rookies, players without a last season, or quarterbacks: for those, a projection well
above their early games usually means a real new role. This rule touched 11 player-weeks across the 30 replayed weeks,
and those got about 1.4 points closer on average. With so few cases, `DOUBT_K` and the rule's thresholds can't be tuned
reliably, so they stay as shipped.

### How the five changes show up in Waivers

They are in the numbers of the Waivers audit above: all five plus the realization factors give +6.3 shown, +7.8
realized and 66% helped over 297 Best moves, and 64% helped across the 122 Best moves of the 2026 weeks.

## What we tested and left alone

| Constant | Tested | Finding |
|---|---|---|
| `blend` 0.6 (weekly projection weight) | 0.3-0.9 | The weight fitted per games bucket transfers poorly: 2025's weights cost 0.005 of miss on 2026 rows and 2026's cost 0.033 on 2025 rows, and only the thinnest buckets gain. Early weeks prefer more projection weight and late weeks less, and change #1 captures most of that. Keep 0.6. |
| Early-season schedule (0.9 at week 1, easing to 0.6) | several | Nothing to gain on top of the shipped model: weekly miss +0.005 (2025) and +0.004 (2026 held out), 906 player-weeks changed by 0.02 on average. Left out. |
| `ROS_PROJ` 0.75 | 0.5-1.2 | 0.6-0.75 is best for 2025. Higher helps only in early 2026. Keep. |
| `RECENT_W` [1.5, 1.25, 1.1] | flat to [3, 2, 1.5] | All within ±0.003. Keep. |
| `priorGames` 4 → 2 → 1, cap 1.5 after a move | 2-8 games, cap 0.5-4 | All within ±0.003 in 2025. 2026 prefers a little more last-season weight (-0.014), which isn't consistent. Keep. |
| `DOUBT_K` 0.4 and the slow-start thresholds | 0-0.8, ratio 1.5-2.5, gap 2-6 | As shipped, every softening helped. After #5 too few cases remain to tune. Keep. |
| `roleOf` 0.5 / 1.6, `ROLE_LEAD` 0.9 | 0.3-0.9 / 1.3-off / 0.6-1.0 | The low side is handled by #1. The high side and `ROLE_LEAD` are mixed across halves of 2025. Keep. |
| `bumpOf` (borrowed role lasts until the teammate's return) | on/off | Off is slightly better in early 2025 (-0.007) and clearly worse in late 2025 (+0.024) for Waivers values. Keep. |
| QB discount (×0.94) | 0.9-0.97 | Sleeper runs 1.72 points a game high on quarterbacks and Benny 0.32, so the discount has little left to take. A 0.94 discount lowers the 2025 weekly miss by 0.010 across the 513 quarterback rows it touches and lifts coverage to 51.8%, but costs 0.006 on the held-out 2026 weeks and 0.002 on their Waivers values. Not recommended. Check again at season's end. |
| Weather weight (Settings) | ×1.5, ×2.5 | Keep the Settings weight. The measured per-position cost of rough weather (`WX_FIX`) ships on both paths and is what settled the storm-game rows (`WX_FIX`, see Bias by game situation). |
| Matchup strength (Settings) | 0.2-0.8 | Its effect on Waivers is what #3 captures. For this week's projection it's mixed. Keep. |

## Limitations

The results are worth reading with these in mind. The first three matter most.

1. **The 2026 weeks carry no constant tuning.** The 2026 check covers 3,246 player-weeks over 13 weeks, with 122 Best
   moves. The five tuning changes were chosen on 2025 weeks 2-18 only; each also had to help in both halves of 2025
   (weeks 2-10 and 11-18), which all five do. The `REALIZE` and `WX_FIX` factors were measured from the replay, which
   includes the 2026 weeks. Rerun the backtest at the end of 2026.
2. **Waivers runs on stand-ins for real leagues.** ESPN ownership by week can't be recovered. The free-agent pool is
   everyone outside the top 20 QBs, 50 RBs, 60 WRs, 18 TEs, 14 kickers and 16 D/STs, ranked by a mix of this week's
   projection, this season's average and last season's. The rosters are synthetic: one 12-team draft from week-1
   projections, held fixed all season, plus the reviewer's 17 names reused for 2025. The realized gain sets lineups by
   the model's own forecasts and ignores the bench-insurance credit. Read the Waivers numbers as indicative.
3. **Injury designations are rebuilt, not recovered.** Sleeper's own injury tags at the time are gone (its player file
   only has today's). Every injury stub:
   - the official Friday injury report (via nflverse) for Out, Doubtful and Questionable;
   - nflverse weekly roster status RES counted as IR (so PUP, NFI and suspensions all count as IR);
   - a player with past games but no Sleeper projection counted Out only if he was inactive that week;
   - the week an injury started, rebuilt from the same reports;
   - mid-week changes after Friday not seen.

   The slow-start rule, `mateOut`, `bumpOf` and return weeks all read these tags, so findings about them carry this
   uncertainty.
4. **Betting lines are closing lines** (ESPN's odds feed). The live site reads whatever line is posted when it
   refreshes, usually a few points different.
5. **Weather is Open-Meteo's archived short-range forecast**, close to what actually fell. The site uses a forecast from
   hours or days before, and the archive has no rain probability, so rain counts as certain.
6. **Sleeper's projection archive is stamped 1-4 days after each game.** That looks like when the archive was written,
   not edits after kickoff. The site's own frozen pregame records (2026 weeks 4-13) are scored directly against this
   same archive by `analyze.py wxlive`, and Sleeper's errors look like ordinary pregame errors. Benny and Sleeper see
   the same projection either way, so the comparison between them is fair.
7. **2025 coaching staffs.** The site's staff table is 2026's. For 2025 the replay sets "new play-caller" flags from a
   best-effort list of 2025 hires and skips previous-team blending. The flags only widen ranges by 10% and shorten how
   much last season's team stats count.
8. **Defensive personnel.** Each defender's team comes from nflverse's weekly rosters, and a team on bye carries its
   previous week's roster. About 60 defenders a week with games this season have no current team (released players,
   practice squads).
9. **Smaller gaps.**
   - 2025 week 1 isn't replayed (there are no earlier weeks to build from).
   - Scoring is PPR only, and D/STs are left out of forecast scoring, as in `calibrate.py`.
   - Last season's indoor/outdoor splits and ESPN coach records aren't built: both are display only.

## Injuries, teammates, role changes, handcuffs and win chance (October 2026)

Five additions to the model, fitted from nflverse's public injury reports, snap counts and weekly stats for 2023-25
(`scripts/backtest/fit_nflverse.py`, results in `out/results/nflverse.json`). **They run in every replay above**, at
the fitted values (or, where nothing could be fitted, the proposed ones); the tables above already include their
effect. `driver.html`'s configs can switch each one off, as in [How to rerun](#how-to-rerun).

| What | Fit (2023-25, regular season, QB/RB/WR/TE) | Shipped |
|---|---|---|
| Chance a player listed **questionable** plays (regulars: 2+ games, 5+ points a game) | 69% of 634 (95% interval 66-73%); QB 40% of 78, RB 73%, WR 72%, TE 80% | `P_PLAY.Questionable` QB 0.45, RB 0.73, WR 0.72, TE 0.78 (shrunk toward 69%) |
| Chance a player listed **doubtful** plays | 1% of 83 | `P_PLAY.Doubtful` 0.02 |
| Still questionable once inactives are out (90 minutes before kickoff) | not in the data | `P_PLAY.late` 0.97 |
| What a questionable player scores when he plays, over his untagged games | 0.98 on average (median 0.83), 416 games | `PLAY_K.Questionable` 0.97 |
| Of a missing regular's targets and carries, the share his RB/WR/TE teammates add that game | RB 0.95, TE 1.06, WR 1.55 (noisy); 89% of it at his own position | `REDIST.k` 0.9, `REDIST.same` 0.85 |
| Chance a regular (his team's snap leader) has no offensive snap 1-4 weeks later | RB 8.3%, WR 8.6%, TE 8.3%, QB 13% (benchings count) | `HC.pMiss` |
| Next man up's points in the game the regular misses, over the regular's average | RB 0.82 mean, 0.61 median (35 games); QB 0.80 / 0.72 | `HC.succ` RB 0.7, QB 0.75 |
| Role-change flags (snap/carry/target share, last 2 games vs. earlier): change holds the next week | rises 62-72%, drops 55-68% (1,363 flags) | shown; flagged on Waivers |
| How far toward the last 2 games the next week's form should move (usage-weighted points, no projection) | rises: 0 for RB and WR, 0.2 TE (moving toward a rise made it worse); drops: 0.6-0.9 | `RC.formMax` up 0, down 0.6 |

What each one does:

- **Chance to play.** A questionable or doubtful player's number is his chance to play × what he scores if he plays,
  and his range is the mixture of the two (a zero when he sits). Doubtful now counts the same on Lineup and Waivers
  (before, Lineup counted him in full and Waivers as a zero). The forecast record keeps the if-he-plays numbers, so
  calibration still scores players who played.
- **Teammates.** A questionable or doubtful regular's targets and carries are passed to his teammates at the chance he
  sits. A player ruled out is left to Sleeper's projections, which already reflect it.
- **Backups.** A backup running back or quarterback behind a regular who may sit is valued as the starter at the chance
  he starts.
- **Role changes.** A shrinking role moves his form toward the last two games (`RC.formMax.down` 0.6); a rising one is
  shown and flagged on Waivers but isn't in the number yet. The replay fixtures carry the snap counts these read.
- **Handcuffs.** On Waivers, the next running back behind a healthy regular (or quarterback, with a superflex spot) is
  worth `HC.pMiss` × what he'd score starting over what the lineup would have instead. Never worth a player you'd start.
- **Win chance.** Pro, Sleeper teams: the lineup with the best chance to beat this week's opponent, with the
  correlations `pairCorr` assumes, never below the Projected lineup's chance, and charging 0.1 points of win chance per
  projected point given up.

What the replay has not measured yet (each factor can be switched off with the driver configs below):
- Whether Sleeper already shades a questionable player's projection, which would make `PLAY_K` and the chance to play
  count twice. Compare projection over form for tagged and untagged players.
- `REDIST.k` from 0 up.
- `RC.formMax.down` against the projection blend.
- Handcuff moves' realized value.
- The win rate of Win chance vs. Projected lineups, with the drafted teams paired into weekly matchups.

## How to rerun

```
python3 scripts/backtest/build_fixtures.py          # about 120 MB of downloads the first time, cached in scripts/backtest/cache/
python3 scripts/backtest/replay.py baseline         # the model as it is in index.html, all 30 fixture weeks
python3 scripts/backtest/analyze.py forecast spread ros waivers   # the measured tables in this report
python3 scripts/backtest/analyze.py ctxfit wxlive   # the weather and situation fits behind WX_FIX
python3 scripts/backtest/replay.py sweepoff         # the shipped model, then each of the five changes switched off
python3 scripts/backtest/analyze.py sweep:sweepoff
python3 scripts/backtest/replay.py sweep5           # the earlier tuning round: one change at a time (forecasts only)
python3 scripts/backtest/analyze.py sweep:sweep5
python3 scripts/backtest/replay.py compare          # the model vs. the constants before the five changes
python3 scripts/backtest/analyze.py compare:compare
```

`replay.py sweep`, `sweep2`, `sweep3` and `sweep4` are the earlier exploration rounds summarized in
[What we tested and left alone](#what-we-tested-and-left-alone). To add weeks, pass for example `--weeks 2026:5-8` to
`build_fixtures.py` (results for a week are fetched once it has been played).

`driver.html`'s `PATCHES` match the current code (parity is exact on the frozen week), and a patch that no longer
finds its text now stops the run instead of being skipped. The constants added in October 2026 live in plain objects
(`P_PLAY`, `PLAY_K`, `REDIST`, `RC`, `HC`, `WIN`), so a config sets them by dotted name with no source edit, for example
`{"name": "no redistribution", "params": {"REDIST.k": 0}, "full": true}` or `{"params": {"RC.formMax.down": 0.3}}`.
The earlier sweep modes still name some retired experiments (`XFP`, `DOWN_BLEND`); those parameters now do nothing.

```
python3 scripts/backtest/fit_nflverse.py            # the injury, handcuff and role-change fits below (nflverse only)
```
