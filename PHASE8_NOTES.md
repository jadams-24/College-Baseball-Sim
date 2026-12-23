# Phases 8–11 — The yardstick (data-prep notes)

`benchmarks_phase8_11.json` is the definition of "realistic" for roster rules, recruiting, development and
program building, the way `benchmarks.json` is for the on-field engine. It is built by
`tools/build_phase8_11_yardstick.py` from committed aggregates plus the hand-researched entries in
`data/phase8_11/manual_entries.json`. Every entry carries its source URL, fetch date, sample size and a
confidence grade (A official or primary, directly usable; B public, usable after processing; C partial or
a proxy; D no data, a GUESS). Nothing here feeds the engine; the Phase 8–11 gates read it
(`design/phase9_recruiting.md`, Section 13). The summary is `reports/phase8_11_yardstick.md`.

Session rules (owner, 2026-10-10): this session touches only `data/`, `design/`, `reports/`, `tools/`,
this file and the benchmarks file; aggregated tables only, never player names or rows; nothing is fetched
from www.ncaa.com.

## 1. Rule and calendar check (2026-10-10)

Sources read in full: the 2026-27 Division I baseball recruiting calendar
(https://ncaaorg.s3.amazonaws.com/compliance/recruiting/calendar/2026-27/2026-27D1Rec_MBARecruitingCalendar.pdf,
"Updated: July 30, 2026") and the 2026-27 Division I Manual as published by LSDBi on 2026-10-10
(https://web3.ncaa.org/lsdbi/reports/getReport/90008, page footers dated 10/10/26). Grade A for every
row below. Each spec date was checked against the bylaw text, not a secondary guide.

**Calendar, 2026-27 (Bylaw 13.17.1, revised 4/17/25; the PDF agrees with the formulas):**

| Period | 2025-26 (spec) | 2026-27 (verified) | Formula |
|---|---|---|---|
| Contact | Aug 1–17 | Aug 1–16 | March 1 through the Sunday before the third Monday of August |
| Quiet | Aug 18 – Sep 11 | Aug 17 – Sep 10 | third Monday of August through the second Thursday of September |
| Contact | Sep 12 – Oct 12 | Sep 11 – Oct 11 | Friday after the second Thursday of September through the second Sunday of October |
| Quiet | Oct 13 – Feb 28 | Oct 12 – Feb 28, 2027 | Monday after the second Sunday of October through February |
| Dead (signing week) | Nov 10–13 | Nov 9–12 | Monday–Thursday of the week of the initial signing date |
| Recruiting Shutdown | Nov 25–30 | Nov 24–29 | Tuesday before Thanksgiving through the Sunday after |
| Recruiting Shutdown | Dec 22–27 | Dec 22–27 | fixed |
| Dead (ABCA) | Jan 8–11 | Jan 7–10 | the convention's official days |
| Contact | Mar 1 – Jul 31 | Mar 1 – Jul 31 | March 1 through mid-August (see first row) |
| Dead | May 25 – Jun 1 | May 31 – Jun 7 | last Monday in May through the following Monday |
| Dead | Jun 20–22 | Jun 19–21 | Saturday before Father's Day through the Monday after |
| Dead | Jul 3–5 | Jul 3–5 | fixed |

Nothing changed in the formulas. One correction to the spec's wording: the contact period that "ends
July 31" in the spec's table actually runs through the Sunday before the third Monday of August, so the
August 1 rush sits inside a contact period that began March 1 (the spec's own first row already says
Contact Aug 1–17; the "Mar 1 – Jul 31" row should read "Mar 1 – Aug 16/17").

**Rules (bylaw, status on 2026-10-10):**

| Item | Spec (Section 12.1) | Manual 2026-27 | Change? |
|---|---|---|---|
| Calls to or from a prospect | from Aug 1 of the junior year | 13.1.3.2.3 (baseball): no calls received before Aug 1 at the beginning of the junior year (adopted 4/26/23) | none |
| Recruiting materials, electronic correspondence | Aug 1 of the junior year | 13.4.1.1 (baseball), adopted 4/26/23 | none |
| Off-campus contact | Sep 1 of the junior year | 13.1.1.1.1 (baseball), revised 6/24/26: still Sep 1 of the junior year | wording only |
| Official visits | Sep 1 of the junior year | 13.6.2.1.2 (baseball and women's lacrosse), revised 6/24/26 and 6/29/26: Sep 1 of the junior year | none |
| Unofficial visits with athletics involvement | Sep 1 of the junior year | 13.7.1.2, revised 6/24/26, 6/29/26: Sep 1 of the junior year | none |
| Official visits per school | one before Oct 15 after high school, one after; one more after a head-coach change | 13.6.2.2 and 13.6.2.2.1 | none |
| Written offers of aid or a settlement-related benefits agreement | not before Aug 1 of the senior year | 13.9.3.1, revised 10/8/25 | none |
| Signing date | second Wednesday in November, 7 a.m. (Nov 12, 2025; Nov 11, 2026) | 13.02.13.1(f): the second Wednesday (7 a.m.) in November for all other sports; undergraduate transfers from the first day (7 a.m.) of their notification-of-transfer period, postgraduate transfers from Oct 1 (13.02.13.2) | none |
| Signed prospect: other schools stop contact | yes, with five releases | 13.1.1.2 and 13.1.1.2.1 (a)–(e): aid reduced or cancelled, academically ineligible, not enrolled full time, a release requested within 30 days of the head coach's departure, or a granted release (two business days to answer, default grant) | none |
| Roster limit 34, due the day before the first counted contest or Dec 1 | yes | 17.2 (adopted 6/6/25 effective 7/1/25) and 17.2.1 (adopted 6/23/25); only the women's flag football limit was revised (8/25/26) | none |
| Portal windows | Dec 1–15 and 30 days from seven days after selections | 13.1.1.4.1(h), spring sports other than golf, outdoor track and softball; the bylaw was revised repeatedly through 10/8/26 but the baseball windows are unchanged | none |
| Portal exceptions | head coach leaves (30 days); aid reduced (30 days, from 1/14/26); grad transfers | 13.1.1.4.1.1.1(a) head-coach departure, 30 consecutive days; 13.1.1.4.2.1 postgraduates may use the undergraduate exceptions | none found |
| Eligibility clock | five years from the earlier of first full-time enrollment or the academic year after the 19th birthday; no waivers | 12.6, revised 6/24/26 effective 8/1/26 **and 9/9/26**: new 12.6.1 (a 19th birthday between Sep 1 and Dec 31 starts the clock the following fall), 12.6.2 (enrollment between May 1 and Nov 1 starts the clock that fall; Nov 1 to May 1 starts it the next regular term), 12.6.3 (a clock ending with a fall term runs to the day before the spring term; a championship that starts inside the period extends it to the team's last game); 12.6.10 no waivers | **clarified 9/9/26: add the three sub-rules to the Phase 8 clock** |
| Incremental scholarships above the 2024-25 limits | count against the cap up to $2.5M | 16.13.1.5 | none |

Not re-verified here (outside the Manual): the revenue-share cap for 2026-27, the MLB draft rules and
the GOALS tables; see the draft and portal sections.

## 2. Roster composition, 2025 (roster aggregates)

Source: `data/ncaa_2025/roster_aggregates/` (the fetch of 2026-10-09: 233 of 283 WMT-sample teams parsed,
8,620 players; 50 P4, 122 mid, 60 low schools; tiers from `pbp/teams_2025.csv`). These are spring 2025
rosters, the last season before the 34-man limit (effective 7/1/25), so roster sizes are a "before"
baseline; the first "after" season (2026) needs a new fetch (`design/phase9_data_requests.md`, item 4).
Computed by `tools/build_phase8_11_yardstick.py` into `benchmarks_phase8_11.json`
(`roster_composition_2025`) and `data/phase8_11/`.

- **Class shares** (listed class, redshirt markers dropped; `Gr` = graduate or 5th/6th year):

| Tier | Players | Fr | So | Jr | Sr | Gr | unknown |
|---|---|---|---|---|---|---|---|
| P4 | 2,020 | .290 | .219 | .281 | .158 | .050 | .003 |
| Mid | 4,524 | .255 | .201 | .286 | .195 | .044 | .019 |
| Low | 2,033 | .220 | .193 | .290 | .224 | .042 | .032 |
| All | 8,577 | .255 | .204 | .286 | .193 | .045 | .018 |

  Grade B (listed class strings; the redshirt flag and class by position come with the next roster run,
  `class_detail_by_tier.csv`). P4 rosters are younger (more freshmen, fewer seniors): the draft and the
  portal take P4 juniors.
- **Roster size** (players listed): P4 40.4 ± 3.4 (p10–p90 36–44), mid 37.1 ± 7.1, low 33.9 ± 9.3.
  The mid and low spread includes partially parsed pages (minimum 5), so the P4 figure is the clean one;
  grade B for P4, C for mid and low. 94% of P4 rosters exceeded 34 in spring 2025.
- **Pitchers**: share of listed players whose position is a pitcher .506 (P4), .489 (mid), .475 (low);
  with two-way players .536 / .523 / .504. Grade B.
- **Age**: no roster page in the 2025 fetch is known to list a birthdate (the fetcher now keeps one when
  a page does; `coverage.csv` will say how many). Age by class is therefore GUESS (D), built from the
  class shares plus the redshirt share and the usual 18-year-old freshman: see the yardstick report.

## 2a. Roster run of 2026-10-10 (run 38066352243)

The fetch rosters workflow rerun on the Phase 8 aggregator added `class_detail_by_tier.csv` (class x
redshirt marker x position group), `d1_transfer_flow.csv` (tier of each D1 transfer's previous school) and
`age_by_class.csv` (empty: no page lists a birthdate; `share_birthdate_or_age_filled` = 0). 233 teams and
8,620 players, as in the run of 2026-10-09. Results in the report, sections 1 and 2;
`roster_composition_2025.redshirt_by_class`, `.class_by_position` and `.d1_transfer_flow` in the benchmarks
file. The workflow pushed its branch but could not open a pull request (Actions may not create them), so
the four files were cherry-picked onto the round-2 branch.

## 3. Geography, 2025 (roster aggregates, IPEDS school states)

`geography_2025` in the benchmarks file; `data/phase8_11/players_by_home_state_2025.csv` (where each
state's players go, by tier) and `in_state_share_by_school_state_2025.csv` (how in-state the schools of
each state are). Grade B (state-level hometowns). The tier-level in-state shares match
`reports/proximity_2025.md` (P4 .427, mid .457, low .386).

## 4. Development and retention, 2022–2026 (WMT player seasons)

`tools/fetch_wmt_player_seasons.py`; aggregates in `data/wmt_player_seasons/` (fetched 2026-10-10). The
WMT stats API (`/api/statistics/teams?season_id=<id>`; `/teams/<id>/players?with[]=season_stats`)
lists, for each client school and season, every rostered player's season totals with class, position
and a person id that persists across seasons and schools, so consecutive seasons of the same player can
be paired without names leaving the working directory. Season ids: 2022 15860, 2023 16340, 2024 16580,
2025 16840, 2026 17040 (probed). Coverage is WMT's client list (51 D1 programs a season: 34–37 P4,
12–16 mid, 1 low), so the curves are "players who stayed in the WMT world": survivors.

Method. Rates per PA (batters: PA = AB + BB + HBP + SF + SH) or per BF (pitchers); a pair is the same
person in consecutive seasons with 50+ PA or 50+ BF in both (GUESS: the floor). Changes on the logit
scale for rates (smoothed (x + .5) / (n + 1)) and raw for ERA, SLG, ISO and OPS; mean, SD, SE and a
precision-weighted mean per class in the first season, also by tier and by first-season playing-time
tercile (the regression-to-the-mean diagnostic). Retention: a player-season's status the next season
(same program by name, another client program, absent), by class, tier, role x tercile and played /
rostered. Results in `reports/phase8_11_yardstick.md`, section 6; `development_2022_2026_wmt` in the
benchmarks file. Grade B for the shapes, C for the levels.

Findings to carry into Phase 10's gate design:
- Hitters: OPS +.059 Fr→So (K% −.10 logit, BB% +.09, HR% +.18), about +.025 a year afterwards,
  −.033 for fifth-years. Pitchers: K% +.07 logit and BB% −.07 Fr→So, flat afterwards.
- Regression to the mean is as large as the development signal (bottom-third freshmen +.087 OPS, top
  third +.046; top-third juniors −.014): the gate must compare like with like (the sim's survivors on
  the same selection), not the marginal curve against a true-talent change.
- Retention to the same program: Fr .60, So .63, Jr .49, Sr .12; the 2026 roster limit cut freshman
  retention to .525 and the P4 stat roster from 41.4 to 38.8.

## 4a. Transfer portal (NCAA Research dashboards)

The NCAA's DI and DII transfer-portal dashboards and the transfer-composition dashboard (Tableau Public,
NCAA Research) can be filtered to baseball; the baseball rows were pulled through the dashboards'
session API on 2026-10-10 (no download exists). `data/phase8_11/portal_ncaa_dashboard_2023_2025.csv`,
`transfer_composition_d1_baseball_2015_2024.csv`; `transfer_portal_2021_2026` in the benchmarks file;
report section 5. Grade A for 2023–2025; 2021–2022 only secondhand (C). The dashboards do not expose
month of entry (December vs June: D) or conference (P4 / mid / low: D). D2 → D1 baseball transfers
(162 / 203 / 261 in 2023–25) come from the DII dashboard's destination sheet.

## 5. Crossover games: D1 against non-D1 opponents, 2025 scoreboard

`d1_vs_non_d1_2025`: 90 finals with exactly one D1 team (after dropping TBA placeholders and the
New Orleans alias), 61 distinct non-D1 opponents, almost all tagged IND by the feed (D2, D3 and NAIA
mixed). D1 won 90%, 12.2 to 4.3 runs a game, a log run ratio of 1.05. Grade C: the opponents' level is
unknown and D1 hosted 93% of the games. A proper D2 placement needs the D2 scoreboard feed (data request).

## 6. MLB draft (MLB Stats API)

`https://statsapi.mlb.com/api/v1/draft/<year>`, MLB's own feed, lists every pick 2021–2026 with school
name, school class (HS SR, 4YR JR/SO/SR/5S/GR, JC J1–J3), slot value and signing bonus.
`tools/fetch_mlb_draft.py` matches four-year schools to the 307 D1 programs (`data/schools/schools.csv`,
`name_aliases.csv`, an alias table in the tool) on the current conference map and writes counts only to
`data/mlb_draft/`. Unsigned proxy: a pick with no bonus on file (equals MLB.com's deadline-day unsigned
counts in rounds 1–10 for 2021–2025 and Baseball America's 576 of 615 signed in 2025; an upper bound in
rounds 11–20, where bonuses are reported less completely). Validation: D1 count 428 = NCAA's 428 (2023),
432 against 431 (2025). This replaces the Baseball-Reference hand export of
`design/phase9_data_requests.md`, item 2. Report section 4; `mlb_draft_2021_2026` in the benchmarks file.

## 7. JUCO and D2 (conference team-stat pages)

`tools/fetch_d2_juco_team_stats.py` reads the team-totals tables of eight D2 conferences (Sidearm
`stats.aspx?path=baseball&year=2025`) and five junior-college leagues (PrestoSports
`/sports/bsb/2024-25/teams`) and pools them (`data/phase8_11/d2_juco_league_rates_2025.csv`). Team totals
include games against other levels; the D2 set is the hosts that answered (12 conferences returned 502,
TLS errors or 404), not a random sample. Grade B. The NJCAA national lines and NCAA's own D2 lines were
unreachable (data requests 5 and 8).

## 8. Survivor bias in the development curves (round 2, 2026-10-10)

`survivor_selection()` in `tools/fetch_wmt_player_seasons.py`. For each role, class and rate: the
season-t level of the players who enter a consecutive-season pair (survivors) against all players over
the floor in season t, and the leavers; the survivors' year-to-year correlation r; the implied
regression-to-the-mean part of the measured change, (1 − r) × (population mean − survivors' mean),
raw and on the logit scale. The rule is the first-order correction for selection on the observed
season-t value; r is the survivors' own correlation (attenuated by the selection itself), so the terms
are approximate. Results and reading: report section 9. Not applied to the curves (owner request).

## 9. Program money (EADA 2024-25)

`money_eada()` in `tools/build_phase8_11_yardstick.py`: the committed EADA baseball extract joined to
`data/schools/schools.csv` on UNITID, quantiles by tier of operating expenses, total expenses, revenue,
participants and assistant coaches, and conference medians. EADA's coaching-salary fields are
institution-level averages over all men's teams, so baseball coaching pay is not derivable from it.

## 10. Program money beyond EADA (round 2, 2026-10-10)

Web research (session subagent) on baseball-specific revenue share, scholarships, NIL, draft money, coaching
pay, attendance and public-records program finances; every row with URL, fetch date, n and grade in
`data/phase8_11/manual_entries.json` → `program_money_public_2025_26`, the MFRS table in
`data/phase8_11/mfrs_baseball_fy2025.csv`. Report section 11. The EADA User's Guide (September 2026
edition) confirms that EADA coaching salaries are institution-level averages across all men's teams.
Blocked: On3 (403), Forbes (403), the NCAA attendance page (redirects home), S3 guesses (404).

## 11. Recruit rankings → outcomes (round 2, 2026-10-10)

`tools/build_recruit_outcomes.py` (fetches the MLB Stats API draft feeds and prospect registry 2018–2026 into
a working directory outside the repository, matches ranked HS prospects to later drafts by MLB person id,
writes `data/recruiting/recruit_outcomes.csv`, counts only; `tools/summarize_recruit_outcomes.py` makes the
per-class tables). The commitment is parsed from the Pipeline blurb with about 150 school aliases; the 2019
feed lacks schoolClass, so HS status is inferred from the school name and age (99.0% agreement where the
class is known). Terms: Perfect Game and Prep Baseball Report forbid automated access, so no ranking page of
theirs was fetched; Baseball America's terms carry no such clause, its 2018 HS Top 100 (free) was used as a
recruiting-style comparison and its 2019–2024 lists are paywalled (data request 9: a subscriber's hand
export in the same layout runs through the matcher unchanged). Results: report section 12;
`recruit_rankings_outcomes_2019_2024` in the benchmarks file.

## 12. Recruit pool and coaching carousel (round 2, 2026-10-10)

Web research (session subagent): NFHS participation surveys 2023-24 and 2024-25 (by-state tables parsed
from the official PDFs), the NCAA 2024-25 sponsorship report and probability page, the NCAA 2020 recruit map
(values read from the map image, grade B); Wikipedia season pages, Baseball America trackers 2020–2024 and
College Baseball Insights carousels for 254 D1 head-coach changes after the 2019–2025 seasons, with tenure
and the hire's previous post from the trackers and coach biographies. The per-change working table (with
names, public figures) stays outside the repository; `data/phase8_11/coaching_changes_2019_2026.csv`,
`coaching_tenure_2019_2025.csv` and `recruit_pool_by_state_2024_25.csv` carry counts only (checked against
the working table's tokens). Report sections 13 and 14; `recruit_pool_2024_25` and
`coaching_carousel_2019_2025` in the benchmarks file.

## Confidence summary

| Block | Grade | Why |
|---|---|---|
| Rules and calendar | A | Manual and calendar PDF read bylaw by bylaw |
| Roster composition, geography | B | Listed strings on 233 roster pages; state-level hometowns |
| Age by class | D | GUESS until a birthdate source exists |
| MLB draft | A/B | MLB's feed; D1 tiers by name match (validated); D2/D3/NAIA split C |
| Transfer portal 2023–25 | A | NCAA Research dashboards, baseball rows |
| Portal by conference tier, December vs June | D | Not published |
| Development curves | B/C | Survivors at 51 WMT client programs; regression to the mean sized |
| D2 and JUCO league rates | B | Conference proxies |
| JUCO → D1, D2 → D1 per year | C / A | Derived (JUCO); NCAA DII dashboard (D2) |
| D2 talent offset | C | 90 crossover games; Massey blocked |

## Who leaves: class, role and playing time (2026-11-26)

Departures were by class only. They now use `retention_by_class.csv`, scope `class_role_tercile`, seasons pooled
(`config.phase8.retention`): P(same program next season) by class, role (batter, pitcher) and playing time (under
50 PA/BF, else thirds of PA or BF within the role). Freshmen who played return .77 to .92, those under the floor
.44 to .47; the most-used juniors return .40 to .42 against .57 to .63 for the middle third (the draft). The
newcomers' class mix is no longer a fixed table: each offseason it is the mix that fills each tier's shortfall
against the 2025 class shares after the returners move up, so the shares hold whatever the departure rule.
Eight offseasons from a drawn league (role-rank buckets): 51 to 52% of a roster is new each year, class shares within
.011 of the 2025 rosters'. The sim's rosters hold only players who appear, so its share of players under the floor is
smaller than the real rosters' until rosters deepen (plan step 6). No game changes: the 300-game log hash and the
stat-line hash equal main's. Plan: `plans/phase8_retention_2026-11-26.md`.

## Development (2026-11-27)

A returning player's true talent changes each offseason (`engine/roster.py`, `config.phase8.development`): the mean
change of his class, rate by rate on the logit scale (`aging_by_class` less `survivor_bias.rtm_bias_logit`; the
yardstick's curves stay uncorrected), plus his own yearly rate (`Player.dev`, his potential, drawn once from its own
stream) plus one offseason's noise (both GUESS sizes, in rating points). Batters: K, BB, HR, BABIP; pitchers: K, BB,
HR. Batters' mean gains after the freshman season: HR +.208, K −.116, BB +.088, BABIP +.017 (logit); smaller after the
sophomore and junior seasons; about zero after the senior one.

Steady state: returners gain, so each role group's newcomers arrive lower by the shift that brings the group's
mean talent relative to its teams back to a fresh league's (`_steady`). A transfer arrives with his earlier classes'
gains. A bench batter who out-hits the regular at his position takes the job (`_promote`).

Twelve offseasons from a drawn league: every group's mean of every rate stays within .034 logit of the draw; classes
separate (regulars' Power: Fr 47, So 50 to 51, Jr 51, Sr 52, 5th 54 to 55; Avoid K: Fr 47, 5th 54 to 55); a returner's
Power changes by +1.9 points on average (SD 2.3). Known and left for the balancing pass (owner, 2026-11-27: push
forward, balance later): the spread within a role group grows 4 to 13% on the developed rates (individual
development adds variance and nothing removes it yet), and bench batters' Contact and Power spread, zero or near
zero in the draw, becomes real through development and promotions. The first season is untouched (300-game log hash
and stat-line hash equal main's); the multi-year league has not been through the 40-season gates.

Tools (owner decision 2026-11-27): Glove, Arm and Stamina improve and Speed slightly, by GUESS mean gains per class
(`config.phase8.DEV_TOOLS`), each with the player's own rate and noise. A rating change moves the value the engine
reads by the draw's own linear map (error log-odds at his position, the arm, the leash, the shared part of the
base-running components). Newcomers arrive lower the same way, so each group's league mean holds: after eight
offseasons Glove 49.8, Arm 50.1, Speed 50.0 (50.1, 50.3, 50.0 in the draw), mean error log-odds +.006; by class Glove
runs Fr 46.8 to 5th 53.5, relievers' Stamina 47.9 to 52.7. Gap and Hold still do not develop.

## Camp and cuts (2026-11-28)

Each offseason every team brings in `CAMP_EXTRA` more players than it has openings (3 bench-type batters and 3
relievers from their own donor league, classes from the same mix) and cuts back to the size the engine plays with.
The AI cuts the lowest current value among bench batters, relievers and the extras; a held team (the user's) keeps
its camp in `league.camps` until `cut_roster`. Rules (`check_cuts`): cut as many on each side as there are extras,
keep a player at every fielding position. A cut regular's job goes to the best hitter left at his position, a cut
DH's to the best bench bat, a cut starter's to the best arm of the group below (he keeps his Stamina rating).
Six offseasons: the AI cuts about 2 returning players a team each year (the other 4 cuts are extras); role-group
means of every rate stay within .037 logit of the draw; class shares within .03 of the 2025 rosters' (the newcomers'
class mix does not count the cuts yet: balancing pass). The first season is untouched (log hash and stat lines equal
main's). An offseason takes about 12 s.

## The draft (2026-11-28)

`engine/roster.py` `run_draft`, inside `plan_offseason`: the D1 picks of each class are the feed's yearly mean
(So 22, Jr 261, Sr 120, fifth-year 34; 437 in all), taken as the best players of the class by pro value with
scouting noise, ordered into the round bands by the pooled D1 share of each band (round 1: 4.9%, rounds 2-5: 21.4%,
6-10: 29.2%, 11-20: 44.6%). Each pick signs with `DRAFT_SIGN` (GUESS). A signed pick leaves; an unsigned one returns;
everyone else returns with his cell's rate raised by the share of the cell the draft took, so every cell of class,
role and playing time still returns at the source's rate while the draft decides which players go (the star junior
leaves, the weak one stays). Outcomes, not inputs, five drafts: P4 230 to 253 picks (feed 238 to 279), mid 139 to 171
(151 to 164), low 36 to 44 (18 to 32); programs with a pick 143 to 164 (148 to 171); 16 to 22 unsigned. The low tier
is drafted too often and P4 a little too seldom (no exposure or conference premium in the pro value): balancing pass.

## Money pools (2026-12-04)

`program/money.py` (its own layer, not `engine/`: it reads the school report cards, which the engine never does), constants in `config.phase8` (money section): one roster budget per program, as bookkeeping (plan
decision 4). Nothing in the engine, the offseason or any gated row reads it, and its only draw (each player's
in-state flag) has its own keyed stream: setting it up and running it leaves every player, roster and order identical
(`tests/test_money.py`).

- **Scholarships:** equivalents by the school's EADA baseball budget percentile within its tier (P4 20 to 34, mid 8 to
  15, low 5 to 12; the 40 opt-outs at most 11.7). A deal is a share of a scholarship (5% steps); its dollars are that
  share of the College Board 2025-26 cost of attendance: public in-state 30,990, out-of-state 50,920, private 65,470
  (IPEDS HD2024 says which schools are public). Aid above 11.7 equivalents counts against the athletics-wide cap up to
  $2.5M (16.13.1.5).
- **Revenue share:** P4 median about 390K (Texas Tech 389,500; LSU's 1.08M plan at the top), mid only above its
  median (up to 150K), low and opt-outs zero.
- **NIL collective:** capacity by tier (P4 about 1.0M, mid 200K, low 40K at the median), scaled by Brand Exposure and
  Facilities; 80% committed to players, the rest a reserve. Not the school's money, outside the cap.
- **Year to year:** returners keep their deals; leavers free theirs; newcomers are paid from what is free, by value.
  The revenue share and the collective move 30% a year toward a target set by winning and the postseason.

First draw (seed 7), median P4 / mid / low: equivalents 29 / 12 / 8; scholarship dollars 1.37M / 537K / 421K;
revenue share 389K / 0 / 0; NIL capacity 972K / 193K / 38K. Every number past the cost of attendance and the rules
is GUESS (GUESSES.md). Not yet: offers, asking prices, raises, NIL that falls through, AI budget choices (Phase 9).

## Programs that move (2026-12-22, Install 8B)

Until now a team's (o, d) was drawn once and every newcomer was drawn around it, so win pct correlated about .73 between any two seasons
of a dynasty, one year apart or ten. The scoreboards say .59 one year apart falling to about .40 after four and .37 at eight (282 schools in
all seven of 2017-2019 and 2022-2025; bootstrap SE .026 to .054).

`engine.roster.move_programs`, each offseason: a team's own part of (o, d), beyond its tier and conference, is a lasting part
(`PROGRAM_LASTING` = .35 of its variance) plus a form that carries over .25 and is redrawn from the tier's fitted team covariance. The draw
leans toward a better team by last season's results against expectation. Tier means are held exactly and the spread is stationary by
construction. The change goes through engine.league's own maps: the batters' and pitchers' offsets and the team error rate.

The two rates were fitted on a win-pct model of the engine's own seasons (logit slope 2.10 per log run of o + d, home .21, a roster-luck
term sized to reproduce the engine's flat .73), then measured in full dynasties: `scripts/check_programs.py` (with the app),
`reports/programs.md`.

Two dynasties of 12 years (seeds 101 and 303, the AI making every choice), real against sim: win pct correlation .59 / .60 at one year,
.52 / .47 at two, .46 / .44, .40 / .40, .42 / .39, .41 / .38, .41 / .39 and .37 / .38 at eight. Programs whose two-year average rose .150
in seven years 12% / 12%, fell 10% / 13%. Ten different champions in 12 years in each, at most two titles for one school. Runs, HR, BA,
K%, BB% and ERA hold from year 1 to year 12 (R/G 6.77 to 6.85, ERA 6.16 to 6.25), and so does the spread of team strength (.527 to .542).

Players: a returner makes up half the gap between the level he came on (`Player.lvl`) and the new one; the newcomers carry the rest,
weighted by role usage. A returning reliever clearly better than the last weekend starter takes his job (one a year, about 85 teams).

Also: the class mix corrects for what the cuts add (sophomores and seniors ran 2 points short, juniors 3 over; now within 1), which
closes that item of the balancing pass. Draft picks by tier read .52 to .54 P4 (.54 before, feed .57 to .61): still open.

Season 1 is untouched: `scripts/check_log_identity.py` gives main's hashes (300 games f9ed3c2e..., stat lines 063460ca...), so the game
maps need no drift check.

Watch: a hitter's projected Contact falls 2 to 4 points for underclassmen, because the source's BABIP change is negative after the
sophomore and junior seasons. It is the data's sign, and it reads oddly next to the other ratings: for Install 9A's development work.

## Individual bench batters merged (2026-12-22, PR #24)

CI's 40 seasons passed every gate and agreed with the committed reports except one row: P4's win% SD, .1119 against .1205 ± .0081 (floor .1124).
Owner decision: merge, the miss is insignificant next to eight near-identical bench bats. The row is a watch item (CLAUDE.md, Phase 7).
The committed reports are still the run before this change; CI's run agrees with them within sampling error. Regenerate them with the next
engine change that needs it.
