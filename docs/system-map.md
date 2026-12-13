# Benny's Picks: how it works, and what it does with your data

This page is for anyone who needs to explain the site to a visitor, a league-mate or themselves in six months.
It says what runs where, what leaves a visitor's browser, and what protects a signed-in person's data. The
picture is in [`system-map/system-map.png`](system-map/system-map.png), built from
[`system-map/system-map.diagram.json`](system-map/system-map.diagram.json).

## A visit with no account

A visitor's own team never leaves their browser. The app writes it to browser storage under `bp:v1:state`
(`index.html:1282`) and reads it back from there. It loads no Supabase code and makes no request to Benny's
Picks servers beyond the site's own files.

Three things do leave, and all three are ordinary lookups:

| Where | What goes out | When |
| --- | --- | --- |
| Sleeper, ESPN, Open-Meteo | Season, week, position, stadium. Your Sleeper username or ESPN league id once you link a team (`index.html:3013`, `:2961`) | Every refresh of the data |
| Google (Fonts, AdSense) | The page's address, plus Google's own advertising identifiers and cookies once AdSense has a slot | On page load |
| PostHog | Page views and named events, with a random id in local storage. No cookie | On page load, unless Do Not Track or `?analytics=off` |

PostHog records session video with typed text masked (`index.html:1334`). Session replay has no cookie, and it
stops for visitors who opt out. Signing in links that random id to the account's own id, not to the email
address (`index.html:1555`).

When the page fails, PostHog also gets the error, with each message cut to its first line and 200 characters
(`index.html:1337-1347`). A separate count names only the kind of failure and the section it happened in, and the
message itself stays on the visitor's device in the last five entries under `bp:v1:errs` (`index.html:1354`). All
of it rides the same analytics gate, so Do Not Track, Global Privacy Control, `?analytics=off` and the export
mode send nothing.

## A visit with an account

Signing in sends the email address and a one-time code to Supabase, or hands the sign-in to Google. After that
the app holds a token, and every request carries it (`index.html:5656`). What goes up is the person's own state
document: team names, rosters, league ids, settings, and Benny's saved lineups.

Buying Pro sends only the plan name to the checkout function (`index.html:1682`). The function passes the email
to Stripe so the customer exists there (`supabase/functions/checkout/index.ts:37`). The card itself never
reaches Benny's Picks.

## What runs where

| Part | What it does | What starts it |
| --- | --- | --- |
| GitHub Pages | Serves the repo as files. That is the whole site | Every push, and a call from the refresh job |
| Refresh data job | Opens `index.html#export` in headless Chrome, then writes the data files, the weekly pages, the player pages and the sitemap, and commits them | Every three hours, by a GitHub schedule and a Netlify timer |
| Retrain model job | Rebuilds the history, checks no feature can see its own game, trains, commits the models | Tuesday 13:00 UTC |
| Self-test job | Runs the rules test and the advice audit in Chrome, and the discussion's database rules against real Postgres | Every push and pull request |
| Netlify `share/` | Builds the card for each shared link and reads what it needs from the public side of the database | A visitor opening a share link |
| Supabase | Sign-in, each person's saved data, the public discussion, the paid plan | The page, and Stripe's webhook |
| Stripe | Takes the money and says who has paid | Its own webhook |

## What keeps a signed-in person's data private

Every policy on `user_state` and `lineups` says `auth.uid() = user_id`, for reading and for writing
(`supabase/schema.sql:50-54`). So the claim in the README that only that person can read their teams is the
database's rule, not just a promise in the page.

`entitlements` has no insert or update policy at all (`supabase/schema.sql:73-76`). Only the Stripe webhook,
which holds the secret key, can write it. A signed-in person cannot grant themselves Pro.

`admins`, `bans` and `blocked_terms` have no policies and no grants (`supabase/community.sql:16-24`). The
discussion is the deliberate exception: comments, handles and reactions are readable by anyone holding the
public key (`supabase/community.sql:124-125,314-316`). A comment's text cannot be edited afterwards, because
the only writable columns are the two that hide it (`:329-332`).

Signing out wipes the local copy of teams, history, sync data and the Pro copy (`index.html:1604`). **Delete
account** runs a database function that removes the person's rows (`supabase/schema.sql:79-84`).

## What a stranger's words can do on the page

Comments and handles are the only visitor-written text that reaches other visitors, and the page has one way in:
every remote string passes through `esc()` before it reaches `innerHTML` (`index.html:1131`). It replaces all of
`& < > " '`, so both kinds of quote are covered.

A comment's links are built by a rewrite that only accepts addresses starting `http://`, `https://` or `www.`
and then checks the protocol again (`index.html:5801-5817`). So `javascript:` cannot become a link. The match
excludes `"` and `<`, so an address cannot break out of its attribute. Mentions are capped at
`[A-Za-z0-9_]{3,20}`, in the page and again in the database (`index.html:5804`, `supabase/community.sql:117`).
Addresses from the address bar go through the same check: `#u/<name>` must match the handle pattern, and an
unknown `#player/<id>` prints "Player not found" without echoing what was typed (`index.html:4357`, `:5519`).

Nothing in this repo lets a stranger put markup on someone else's page. To confirm it on the live site, post
`<img src=x onerror=alert(1)>` as a comment on a player and look at the rendered comment in another browser.

## Secrets

No secret is committed. What sits in the page is public by design: the Supabase publishable key and project url
(`index.html:1292`), the PostHog key (`:1304`) and the AdSense publisher id (`:9`). Stripe's keys, the Stripe
webhook secret and the Supabase secret key live in their own dashboards, and `supabase/README.md:55` states the
rule: never put the secret key in the page. The only GitHub secret any workflow asks for is `GITHUB_TOKEN`.
Netlify holds one more, `GH_DISPATCH_TOKEN`, outside the repo.

## Worth knowing

These are the loose ends, none of them broken today.

- `privacy.html` names Sleeper, ESPN, Open-Meteo, Stripe and PostHog. It does not name Google Fonts or
  jsdelivr.net, which serves the Supabase and PostHog libraries (`index.html:44-46`, `:1293`, `:1304`).
- Nothing says how the site feels about AI crawlers. `robots.txt` allows every agent, and `llms.txt` at the
  repository root invites them in.
- PostHog's replay sample rate and its masking list are set in the PostHog dashboard, so the repo cannot show
  what visitors actually get. Check it there.
- AdSense is present but idle until `ADS.slot` is filled (`index.html:4994`). The policy already says ads start
  when a partner does. Consent messaging for the EEA is still open (`supabase/README.md:217`).
- Nothing checks that `robots.txt`, `ads.txt`, `llms.txt`, `CNAME` and `assets/site.webmanifest` agree with the
  page or each other, and nothing rebuilds them. `sitemap.xml` is the exception: `scripts/weekly_pages.py:358`
  writes it every three hours, so edit that script rather than the file.
- `SEASON_END` in the paid-plan function and the label in the page both need changing each season
  (`supabase/README.md:197-200`).
- The refresh job swallows a failing step so the site keeps working, and `scripts/health.py` fails the run at
  the end if anything went stale. Keep that step at the end.

## Not settled from this repository

The Supabase dashboard's settings, the live PostHog project, the Netlify environment and anything between here
and the domain: DNS, certificates and redirects. Those need the dashboards, not the code.
