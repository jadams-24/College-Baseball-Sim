# app/ — playable game UI prototype (2026-10-08)

A browser-playable single game on top of the engine: a connector around `engine.game2.GameSession`, a thin web
API, and a static frontend that works on a phone and on a desktop. Nothing here changes an outcome: the engine
(`engine/`) is used as it is, the human's answers go through the same `Controller.answer` call and the same
positioned random generator as the AI's, and the page narrates what the engine recorded. The engine, `config/`
and `benchmarks.json` are untouched by this workstream.

| Module | Role |
|---|---|
| `world.py` | the exhibition world: the determinism test's league (seed 20261006), one engine per process, rosters with 20–80 ratings |
| `catalogue.py` | the decision catalogue built from `engine.control.DECISIONS`: who is asked, when, the answer's shape, validation against the engine's eligibility rules, feed text; a kind without a specific descriptor gets a generic one, so a decision PR B adds appears in the UI on merge |
| `connector.py` | `HumanController` (orders, autopilot, "ask me"), `RecordingAI` (the opponent, recorded for the feed), `GameRunner` (snapshot and replay, sim targets, the bench coach, save and load) |
| `timeline.py` | play-by-play and box score from the event log, the marks taken at every ask, and the engine's accumulator rows |
| `menu.py` | the action menu of the manager screen: the calls legal now for the user's side, built on the server from the turn and the engine state so the page never decides legality |
| `dynasty.py` | Dynasty mode: the engine's Phase 7 season driven game by game (the user's games on the manager screen, the rest simmed), the postseason pipeline replayed over recorded results, standings, RPI, stats, roster, postseason and summary readers, saves |
| `calendar.py` | the one mapping between engine dates and the real calendar (date 0 the Monday of the opening week, anchored on the engine's season start; weekdays; the n-th weekday of a month for the Phase 9 dates) |
| `schools.py` | the real school identity and report card of every sim team (`data/schools/`, engine PR #17), Omaha Contender regraded from the dynasty's own draw; data only, never read by the engine. `display(tid)` is the one lookup every screen uses for a team's display fields (full school name, short name, 2–5 letter abbreviation from `app/school_names.csv`, conference, tier, location); `conference_check` compares engine conferences with the identity file's |
| `world_steps.py` | the dynasty's world steps: the registry (name, cadence, order, run function returning auto-pause events), `d1_games` registered, the planned slots as documented placeholders |
| `dynasty_api.py` | the dynasty endpoints: world building, team pick, background sim jobs with progress, the user's game, screens, server saves and the browser mirror |
| `api.py` | FastAPI: league, rosters, catalogue, games, sim, orders, questions, modes, coach, box, save, load; serves `static/` |
| `static/v2/` | served at `/`: the main screen (`main.js`), the manager screen (`v2.js`), Dynasty mode (`dynasty.js`), on the design system (`system.css`) |
| `static/` (root) | the first frontend (v1), still served at `/static/index.html`: the same API, plainer screens |

Run locally: `pip install -r requirements.txt && uvicorn app.api:app --reload`, then open http://127.0.0.1:8000.
Tests: `pytest tests/test_app_connector.py tests/test_app_api.py tests/test_app_menu.py` (a few minutes) and
`tests/test_app_dynasty.py` (two full D1 seasons, about 20 minutes each: a dynasty equals the engine's own season run).
Latency: `python3 scripts/bench_app.py` writes `reports/app_latency.md`; `python3 scripts/bench_dynasty.py` writes
`reports/dynasty_latency.md` (the week and season sims on the free tier, and the options).

Workflow (owner decision 2026-10-08): `ui-prototype` is the single live branch; Render auto-deploys every push. The
app tests and the API-vs-engine equality tests run before every push (never push a failing build). CI runs only the
app tests for changes under `app/`, its tests, docs and deploy files (`.github/workflows/app.yml`); engine and
config changes run the full gates (`tests.yml`). Engine PRs merged to `main` are merged into `ui-prototype`
promptly; `ui-prototype` goes back into `main` through a PR at natural checkpoints.

## Design system

`app/static/v2/system.css`: the "Console" look (2026-11-26, owner decision), the late-2000s console baseball-game
feel. It replaces the flat charcoal system of 2026-10-09; the light theme was dropped the same day. Designed for
1440px and 1280px desktops first; phone width keeps working without being optimized. Every screen is built from
its tokens and primitives, so the look changes in that one file:

- The stadium: one photograph behind every screen (`--stadium`), sharp on the main screen, blurred and darkened
  behind the others. Charles Schwab Field Omaha from the third-base side, by Skinzfan23, CC BY-SA 3.0, loaded from
  Wikimedia Commons (File:TD Ameritrade Park Omaha1.jpg) and credited on the main screen's bottom bar. A drawn
  sky-and-grass gradient (`--stadium-drawn`) sits under it and shows when the photograph cannot load. To do:
  commit the file under `app/static/` instead of loading it from Commons.
- Type: Barlow Condensed (600/700/800) for headings, team names, buttons and section titles; IBM Plex Sans for
  body text; Barlow Semi Condensed with tabular numbers, in yellow, for every stat, date and dollar figure
  (`.mono`, `.num`, `.stat`, `.date`). Text carries a drop shadow. Loaded from Google Fonts with system fallbacks.
- The main screen (`index.html` `#main`, `main.js`, `v2.css`): the stadium full screen, a red bar top and bottom,
  the game's own logo top right (inline SVG, original artwork), and the menu stack of slanted silver buttons on
  the left: Continue (the newest dynasty or game, named under the label), Load Dynasty, New Dynasty, Quick Game,
  Coaching Career (locked), Game Preferences. Load Dynasty and Game Preferences open a panel beside the menu.
- One top bar on every other screen, a maroon gradient: the school and conference/tier on the left; the program
  tabs Hub · Roster · Schedule · Recruiting · Portal · Staff · Facilities · Draft (the active tab in yellow with a
  yellow underline; tabs not built yet render disabled); the date and phase on the right; the primary Advance
  button at the far right in gold with dark text.
- Panels: see-through navy cards with a raised edge and a silver outer frame, 3px radius, and a green header strip
  with a yellow condensed uppercase title (a note or count right). Content is centered at max 1440px.
- Tables: 38px rows, a green header row with yellow uppercase labels, zebra rows, a lighter band on the hovered
  row, names in the condensed face. Wide tables scroll inside their card, never the page.
- Dialogs and pop-ups are the game's own (`loading.js` `cbsDialog`; the box score pop-up after "Sim game" in
  `dynasty.js`): never the browser's confirm or prompt. Sim progress is a percent of the running job.
- The History tab (2026-12-22, `app/history.py`): the program year by year with its strength, risers and fallers, awards (national hitter,
  pitcher and freshman, All-America, conference players), school and national record books, and former players with their career lines and
  where they went. The player page shows the career. Bookkeeping only; a dynasty from before it starts remembering with the current season.
- The rotation (2026-12-22, under the Lineup tab): the user orders his weekend and midweek starters from his whole staff; the pitchers
  trade roles (`engine.roster.set_rotation`) and his weekend starters go in that order. No order: the AI's own plan, unchanged.
- Long sims save themselves (every two minutes, between two games; at most 1/20 of the sim's time) and the page mirrors the save, so a
  server restart, even one that loses its disk, goes on from the last save by itself (`/checkpoint`, `resumeSim` in `dynasty.js`).
- The Lineup tab (between Schedule and Recruiting): the batting order and the bench side by side; click two
  players to swap, Up and Down to reorder; every change saves (`/api/dynasties/{id}/lineup`).
- Buttons: glossy navy with a raised edge; gold for the primary action and the active state.
- Rating colors as text: 70+ blue, 60s green, 50s white, 40s orange, under 40 red (the number always shows;
  report-card grades use the same scale, A to F). Status pills: success, accent, warning, loss.
- No emoji or symbol glyphs (the drawer's chevron and the batter marker are CSS); every button is at least 36px tall.

## The manager screen (v2)

A strict grid in the density of a dedicated sim: the scoreboard strip, the matchup banner joined under it, three
equal-height columns (field with the on-deck / in-the-hole bar, strategy, lineup), the sim bar, the play-by-play
drawer. Every panel has a header strip. On a phone the columns stack in the same order with the same density, the
lineup and the feed are tabs, and the sim bar is sticky at the bottom. Zones:

1. **Scoreboard strip**: segmented with vertical dividers: line score, R/H/E, a bases graphic lit gold for occupied
   bases, inning and half, balls, strikes and outs as separate counters.
2. **Matchup banner**: the batter (position, bats L/R/S, batting-order ordinal, today's AB/H/RBI/BB/K) and the
   pitcher (role, throws, IP/H/R/BB/K, pitch count) with his 20–80 ratings; the platoon tag ("L vs R") is the
   side the batter hits from today (`PlayerGameEngine.side_used`: a switch hitter bats opposite the pitcher's
   hand). In a dynasty game both cards and the lineup and bullpen tables carry the season line through yesterday
   (AVG/OBP/SLG/HR; ERA/IP/K); an exhibition keeps TODAY and H-AB, never a faked season. The bar under
   the pitcher is labeled **pitch count**: the engine has no fatigue state (the AI's pull hazard reads the
   outing's pitches and runs, `engine/manager.py`); if the pitcher card ever carries `fatigue`, the page shows and
   labels that instead. It is never the AI's pull probability. Season stats (AVG/HR/SB, W-L/ERA/IP) have their
   slots in the banner, hidden until season play exists: never faked.
3. **Field**: runners as markers (tap or hover: name, Speed, Contact, Power, today's line), the fielders by
   position faintly, the batter at the plate, due up.
4. **Strategy** (`menu.py`): only the calls legal now for the side you are on, in sub-panels. Offense when
   batting: swing away (default), bunt, steal and hit-and-run (only when the engine's lead-runner rule allows a
   steal; the label names the runner who goes; the engine has no double steal, so none is offered), pinch hit,
   pinch run per runner on base. Pitching: pitch (default), pitch around (the intentional ball), intentional walk,
   pitchout (a runner on). Defense: mound visit (greyed with the NCAA 9-4 reason when a second trip with the same
   batter at bat would be refused), pitching change and defensive change (now, mid at-bat, through the pre-pitch
   call; or after the at-bat, through the window's decision). No shift: the engine has no fielder positioning.
   Sim speeds live in their own bar under the columns. Tapping
   queues the order (tap again to cancel); the sim buttons proceed with the AI handling anything not queued. A kind
   switched to "ask me" stops with its question, answered in place. "Ask bench coach" shows the AI's next calls for
   your team. `tests/test_app_menu.py`: every offered call validates against the engine's eligibility rules on
   paused games, batting calls only when the user's team bats the coming pitch, pitching calls only when it fields.
5. **Lineup panel**: your batting order with position, bats, today's results color-coded and H-AB, the batter up
   and on deck marked; the opponent's lineup; the bullpen with each pitcher's status and Stamina. Before the game
   the panel is the lineup and starter editor (the AI's picks prefilled; Play ball sends them).
6. **Play-by-play** drawer (a tab on a phone), newest first, non-events hidden (a call held off, a lineup set, a
   dropped order); moves the AI made for your team carry an **AI** badge, yours **YOU**, the opponent's **OPP**; a
   box score tab.
7. **Callouts**: a brief overlay for the turn's big moment (runs, home run, strikeout, double play, stolen base,
   pitching change, the final), auto-dismissing, a tap skips it; after a long sim only runs and the final.

## How a decision reaches the engine

The engine asks each side's controller for its decisions synchronously, between two pause points: it pauses only
before a pitch, and between the last pitch of one plate appearance and the first of the next it asks the fielding
side about a pitching change and the batting side about a steal, a pinch hitter and a bunt, all inside one step.
A browser cannot answer a synchronous call, and an order placed at the pause before a pitch cannot apply to a
question the engine has already asked. The connector therefore works by **snapshot and replay**:

1. Before a pitch whose aftermath could need the human, the runner snapshots the session (`GameSession.save`
   without the engine, the two teams and the AI manager's tables by reference, plus the engine's accumulator rows
   of this game's players; about 1 ms).
2. The human's controller answers from its order book. When the human must be consulted it raises `AskHuman`:
   *soft* at a boundary (the first ask of the human's team once the sim target is reached: the plate appearance
   ended, the half or inning turned) and *hard* for a kind the human switched to "ask me".
3. The runner restores the snapshot and shows the abandoned pitch's events (the pitch, the result, a steal) with
   the question or the decision buttons. Those events are the real ones: with PR A's keyed streams every draw
   before a decision point depends on the game state and the seed only, never on who answers or how, so the
   replay reproduces them exactly, and the runner checks that it did (`RuntimeError` otherwise).
4. Orders and answers are queued per decision window (the number of completed plate appearances) and consumed
   when the engine asks; the pitch is re-run; anything not queued the AI answers with the same positioned
   generator it would have used (`tests/test_app_connector.py`: the runner's game equals the engine's, the
   questions path and the orders path equal a scripted `Controller`, save and load replay identically). A kind
   asked inside the coming pitch (the pre-pitch calls) targets the pause's own window.

**This is a prototype workaround.** The final engine (Phase 12) should pause natively at decision points, a
change that goes through the engine session with full gates (CLAUDE.md, architecture constraints). What carries
over is the contract: a decision catalogue built from `DECISIONS`, orders and answers per window, a turn that
reports state, events and the pending question, and the signed save.

Decision flow (owner decision 2026-10-08): every kind is on AI autopilot by default; the decision buttons for the
legal actions are shown before every pitch; tapping one queues it, and "next pitch" or any sim button proceeds
with the AI handling anything not queued; settings switch a kind to "ask me", which blocks with the question;
a move the AI makes for the human's team is marked **AUTO** in the feed; "Ask bench coach" shows what the AI would
do next (a dry run on a copy of the game, nothing is changed). Pinch runners are position players only (the bench
has no pitchers). Fatigue is shown as the pitch count and the outing's line next to the Stamina rating; the AI's
pull probability is not displayed.

What the engine does with each answer is stated on each button (`catalogue.py`). With PR B merged (2026-10-08) the
calls before a pitch are live: the human's controller is asked before every pitch (`per_pitch`), so an order queued at
the pause before a pitch applies to that pitch. Batting: steal or hit-and-run (a runner on first with second open, or
on second with third open; resolved on a ball or strike, the runner goes back on a foul, he was running on a ball in
play), bunt, swing away, a pinch runner. Fielding: pitchout, intentional ball, intentional walk (awarded without
pitches, NCAA 8-2-b), mound visit (NCAA 9-4: a second trip to the same pitcher in an inning removes him, three free
trips a game; a second trip with the same batter at bat is refused by the engine and reported in the turn), a
pitching change or a defensive sub mid at-bat. Before the plate appearance: a called bunt (every pitch until two
strikes) and the intentional walk. The PR A engine's per-plate-appearance steal (`steal_attempt`) is not asked while
the per-pitch steal model is on. The owner's example, a steal on a 2-0 count, is `tests/test_app_connector.py`
(`test_steal_on_2_0_through_the_connector`) and `tests/test_app_api.py` (through HTTP).

## Sim targets and stops

`pitch` plays one pitch; when it ends the plate appearance the turn stops at the boundary with the result and
the buttons for the next one, and the next `pitch` plays through the asks to the first pitch. `pa` plays to the
next boundary. `half`, `inning`, `three_innings` and `game` run to the target with the AI handling anything not
queued; an "ask me" kind still stops with its question, and the same target continues after the answer.

## Saves

`GET /api/games/{id}/save` returns the game at its resumable point as a signed blob (HMAC-SHA256 under
`CBS_SAVE_SECRET`; unpickling untrusted bytes runs code, so an unsigned or foreign blob is refused). The browser
mirrors the latest blob to `localStorage` after every turn and keeps named saves there too; a save can also be
downloaded as a file and loaded back. When the server has forgotten a game (a restart, the free host's nap) the
page reloads the mirror and continues. A game resumes identically on the same machine (CLAUDE.md: determinism is
per machine).

## Engine notes for the owner

- `engine/tables.py` keeps module-level caches keyed by `id()` of its table objects (`_err_split`, `_ok_split`).
  Building more than one engine in a process lets a freed table's address be reused by the next engine's, and a
  stale entry changes a draw. The app therefore builds one engine per process (as a season run does); the engine
  change (key the caches by the table's identity for its lifetime, or hang them on the table) is for the engine
  workstream.
- The engine's accumulators (`bstats`, `pstats`) run across games; the app's lines are differences against the
  rows copied at the game's creation, and a snapshot carries this game's rows only. Two games of the same team in
  one process share rows: their lines interleave (play is unaffected).

## Hosting

`render.yaml` deploys one free Render web service that serves both the API and the frontend. The frontend is
static files and could move to Vercel (or any static host) later with the API's URL configured in `app.js`;
for the prototype one service is simpler. Latency on Render's Free plan (0.1 CPU share): `reports/app_latency.md`.

## Main screen

The site root: Continue (the newest of the server's dynasty saves, this browser's mirrors and the latest quick
game; team, record and date shown), New Dynasty (the D1 world of a seed is built first, then any of the 307 teams
can be picked by its real school name, conference, tier or location with its offense and run prevention on the
20–80 scale and its report card: all 13 grades, one column each (2026-11-26; every column sorts from its header, grades A+ down to F, the school and Take over columns pinned), Omaha Contender regraded
from this dynasty's draw, the rest from `data/schools/report_cards.csv`; school names only, the engine's own team
names stay on the field and players stay fictional), Quick Game (the
exhibition flow), saved dynasties (load, download as a `.cbsd` file, delete), Settings (default sim step, the
decisions to be asked about, which moments pause a dynasty sim, the rating color legend) and locked tiles for
Coaching Career, Recruiting and Program Building.

## Dynasty mode (Year 1 = one full season)

Built on the engine's Phase 7 world without engine changes (`dynasty.py`, module docstring): the schedule, the
games each team drops and the cancellations are the season's own; every game is played with the engine's per-game
seed, the user's games through `GameRunner` on the dynasty's engine and Decider (the manager screen), the rest with
`PlayerGameEngine.play`; the conference tournaments, selection, bracket and NCAA tournament run through
`engine.world.World` with a `play_game` that answers recorded results and pauses at the user's games (the pipeline
is re-run from the start after each, so its committee draws repeat). `tests/test_app_dynasty.py` holds a dynasty
to `engine.season.simulate_season` for the same seed, and a dynasty played through the API with decisions to the
engine's loop with the same scripted controller.

Screens (left nav on a desktop, bottom tabs on a phone): the hub (header with mark, year, record, conference
record, RPI rank, the real school and campus, date with its weekday and week; the report card (the 13 grades with
confidence, Omaha Contender from this dynasty's draw); the next game with probable starters, Play and Sim game; the advance loop:
"Advance to next game", "Advance day", "Advance week", end of the regular season, conference tournament,
Selection Monday or end of season, as a background job with progress, stopping at the auto-pause moments set
in Settings (before my games, at each week's end, before the postseason, on Selection Monday), the pause it
stopped on shown in the Advance panel; recent results with box scores; conference standings; RPI top 25; news from the engine's results
only), Schedule, Standings (every conference, RPI top 25 and 64), Stats (dense sortable tables with the season
columns, national leaders at the NCAA qualifying floors), Roster (badges, position, season line, pitchers' last
outings), Postseason (conference tournaments in their published formats, Selection Monday, regionals, supers,
Omaha) and, when the season is over, Year in review with the offseason placeholder (transfer portal, MLB draft,
recruiting, roster cuts, Year 2 plug in there).

While the user plays a game, the rest of that week's other games sim in the background (owner decision
2026-10-08, option 2 of `reports/dynasty_latency.md`): games of disjoint teams do not depend on each other (per-game
seeds; the engine's accumulators and the Decider's state are per player or per team), so the result is still the
engine's; the hub and the manager screen's sim bar show the progress; postseason games are never simmed ahead
(a bracket's later games depend on its earlier ones).

Saves: the server autosaves after every sim job and game (`CBS_SAVE_DIR`, default `saves/`; the free host's disk
is ephemeral) and the browser mirrors the signed blob in IndexedDB; Continue restores from the mirror when the
server has forgotten the dynasty. Sim cost on the free tier: `reports/dynasty_latency.md`.

Exposed by the engine and shown (2026-10-09): bats and throws on every player (Phase 3) and the platoon matchup on the
banner (the batter's side today against the pitcher's hand, marked as an edge when they differ); per-batter runs, runs
batted in, stolen bases and caught stealing and the pitchers' wins, losses, saves and holds for every game, simmed or
played (`engine/boxscore.py`, in the season accumulators), in the box scores, the Stats and Roster screens and the
national leaders.

Still not exposed by the engine (shown as dashes or left out, never faked): class or year (Phase 8: the field is
empty until the roster rules draw it), platoon splits per player (the accumulators hold season totals only; the app
counts splits from the game logs it plays, see the player page), fatigue state (the pitcher's bar is a pitch count),
per-player fielding (putouts, assists and errors are team totals in the line score), a pitcher-availability verdict
(the AI's rest rule is internal; the roster shows the last outing's date and pitches), fielder positioning (no shift),
the committee's at-large scores beyond the field (no "first four out").

## Team names: real schools everywhere

Owner rule 2026-10-09: every place that shows a team shows the real school from the identity file (standings and
conference standings, RPI and rankings, schedule and results, the live game's scoreboard, banner and line score,
box scores, league leaders, team pages, dropdowns, tooltips, the play-by-play and news). One lookup maps the engine
team id to display fields (`schools.display`: full "Central Michigan", short "Central Mich.", abbreviation "CMU",
conference, tier, location); every producer of JSON calls it (`Dynasty.tname` / `tabbr`, `schools.team_fields` for
the game state, the narrator's team names), so no screen reads an engine name for display. The engine's own name
appears only under `engine_name` (the team mark's tooltip, "engine id"). Engine ids stay the keys, saves and
replays keep using them, and the dynasty equality tests hold unchanged. Standings group by the identity file's
conference; `/api/schools` carries the conference check (each engine conference's members against the identity
file's conferences, mismatches reported, never hidden) and the abbreviations chosen here rather than taken from
common use (`reports/school_names.md`). `tests/test_app_names.py` renders every screen's data through the API and
fails on any engine team name in user-facing text. Players stay fictional by design.

## The hub's Next game card

Owner feedback 2026-10-11. The card always shows the user's next scheduled game, even days ahead
(`dynasty.next_game_json`, in the hub JSON as `next_game`): both teams side by side with chip, school, overall and
conference record, RPI rank and the 20-80 offense and run-prevention ratings; the date with weekday, H/A/N, the
ballpark, the conference marker, the series context ("Game 1 of 3", "Midweek game") and this season's head-to-head.
Probable starters for both teams with throws, W-L, ERA, IP, K/BB and their key ratings: on game day the engine's own
picks (the bench coach's dry run, `Dynasty.probables`, the same as before), before game day the next starter in the
team's rotation order (weekend game k takes weekend starter k, a midweek game the first midweek starter), labeled
"Projected"; nothing consumes a draw, and the dynasty equality tests hold. Play and Sim game are active on game day;
before it the primary action is "Advance to <weekday date>" (or "Sim to …" when the user's games are played by the
AI), with an "Advance to…" menu beside it: next day, end of week, end of regular season, conference tournament,
Selection Monday, end of season. The PAUSED badge with its one-line reason sits in the card header; the auto-pause
explanation is the button's tooltip and a line in Settings. The old seven-button Advance panel is gone, the season
strip no longer shows the games counter (Settings carries it under Debug), and the report card shows grades only.

The record the owner saw (0-1 on Tue Feb 11 with the first listed game on Fri Feb 14) was real: the user's own
Tuesday midweek game (engine date 1) played that day. The hub's date stays on game day until the next advance, the
played game is in recent results and the schedule, and the Next 10 widget lists upcoming games only. In some
dynasties that Tuesday game is a cancellation the engine drew, and the first game is Friday. No date is mislabeled:
the engine dates a game 7 * week + weekday and the calendar maps date 0 to the Monday of the opening week
(`tests/test_app_hub_card.py`).

## The hub's "Next 10 games" widget

Owner request 2026-10-10. Under the next-game panel: one row per upcoming game of the user's team, exactly as
scheduled (`dynasty.next_games_json`, `GET /api/dynasties/{id}/next_games`): the date with its weekday, home or away
and the ballpark, the opponent (color chip, abbreviation, full name on hover, conference), the conference-game
marker, the opponent's overall and conference record and RPI rank as the standings screen has them, its runs scored
and allowed per game, team batting average, OPS and ERA from the season accumulators, its last ten and streak, its
offense and run-prevention ratings on the 20-80 scale with the rating colors (the picker's scale, `ratings_2080`),
and this season's head-to-head once they have met. Weekend games of one series share a band. Clicking a row opens
the opponent's team page; column headers sort. Probable starters show only on the pending game, where the engine
names them; every other row shows a dash. A team that has not played shows dashes for its stats, the ratings carry
the row. Fewer than ten games left in the regular season: what is there, then "Conference tournament: bracket set
after the regular season"; in the postseason, one row pointing to the postseason screen. Nothing on a row hints at
an outcome: a cancellation the engine drew ahead for a future game is shown as scheduled, and no result field is
sent for an unplayed game (`tests/test_app_next_games.py` checks the rows against the schedule and the standings).
Narrow screens keep date, opponent, record and RPI. Skeleton rows while it loads.

## The Draft tab

Owner request 2026-10-10. Display only, no engine change; the banner says so: "Preview: draft eligibility (class year
and age) arrives with roster rules; until then every D1 player is shown." Data from `app/prospects.py`
(`GET /api/dynasties/{id}/draft`), constants in `app/prospects_config.py`. The app never writes `config/` or
GUESSES.md (those belong to the engine session), so the Draft tab's guesses are listed here instead:

| Where | Constant | Value | Why a guess | Replace with |
|---|---|---|---|---|
| `app/prospects_config.py` | `LINEAR_WEIGHTS` | MLB linear weights (BB .69, HBP .72, 1B .89, 2B 1.27, 3B 1.62, HR 2.10, ROE .89) | Runs per event for the prospect value; D1 weights are not derived yet. | D1 linear weights from the engine's own base-out run expectancy (Phase 1 tables) |
| `app/prospects_config.py` | `K_OBS_BAT`, `K_OBS_PIT` | 400 PA, 300 BF | The weight of the observed season line in the projection, PA / (PA + K). A stabilization constant, not fitted. | The Phase 9 empirical-Bayes estimator |
| `app/prospects_config.py` | `MERGE_BY_SIDE_PERCENTILE` | on | Hitters and pitchers merge on one board by percentile within their side; a raw merge of the two units put zero pitchers in the top 100. | The exchange rate below, set by the Overall rating |
| `app/prospects_config.py` | `MOCK_TAU`, `MOCK_TOP` | 1.2, 5 | The mock draft's small seeded randomness: the k-th best available with weight exp(-k / 1.2) among the top 5. | A fitted pick-order model, if one is ever wanted |
| `app/prospects_config.py` | `KEY_RATINGS`, `PICKS_PER_ROUND` | by position; 30 | Display choices: which ratings the board shows per position, and how a board rank maps to a round. | — |

The hitter/pitcher exchange rate: hitters are valued per 600 PA and pitchers per 100 IP, which is about 430
batters faced, so the two units are not one season of playing time, and that difference likely explains the
zero-pitcher raw merge. The rate should later be set by putting both sides on expected season playing time (a
hitter's PA and a pitcher's BF over a season), which is the Overall rating's decision (owner, OVR on hold).

- **Top 100 prospects.** Projected value from each player's true rates through the engine's own maps: the
  outcome probabilities of `engine.matchup.matchup_probs` against a league-average opponent, valued with linear
  weights. Hitters: expected runs above average per 600 PA; pitchers: runs prevented per 100 IP. The projection
  blends the rating value with the season line as it accumulates (weight PA / (PA + 400) for hitters, BF /
  (BF + 300) for pitchers), so the board moves weekly; the change column compares with the previous week's stored
  snapshot (`Dynasty.board_history`, saved). Hitters and pitchers merge on one list by percentile within their side,
  because the two units have no exchange rate yet; the value shown is in each player's own unit. The Overall rating
  reuses `hitter_value` and `pitcher_value` later; no OVR number is shown (owner: on hold). Columns: rank and change,
  name, position, B/T, school chip, the three or four ratings that matter most for the position in the rating
  colors (`KEY_RATINGS`), the season line (AVG/OBP/SLG/HR or ERA/IP/K-BB; a dash before a game). Filters: position
  group, conference, tier. Names open player pages; the user's players are highlighted.
- **Mock draft (Round 1).** The real 2025 MLB draft order through Competitive Balance Round A (43 slots: the first
  round, the Prospect Promotion Incentive pick, the compensatory picks, Competitive Balance Round A), from
  Wikipedia's "2025 Major League Baseball draft", recorded in `app/mlb_draft_order_2025.csv` with the source URL and
  fetch date (`scripts/build_mlb_draft_order.py`); real MLB team names only. Each slot takes one of the best
  available: the k-th best with weight exp(-k / 1.2) among the top 5, from a stream seeded by the dynasty seed and
  the week, so the mock refreshes weekly and is labeled "Mock draft: projection, not results". Every slot is used
  once and no player is picked twice (`tests/test_app_draft.py`).
- **Your program.** The user's players in the Top 100 with a projected round range from the board rank (the real
  first-round slots, then 30 picks a round, one round wide), and an empty Draft history panel that fills in once
  seasons carry over.
- **Draft day.** A disabled tile: "Live draft: arrives with recruiting and signability (Phase 9)".

## Loading feedback

Owner play-test feedback 2026-10-10 ("it was hard to tell whether a button press was doing anything"), one module
for the design system: `app/static/v2/loading.js`.

- Every click responds within the frame: the button takes a pressed, working state with a small spinner, its label
  says what is happening ("Simming…", "Loading…", "Starting…"), and it is disabled until the request finishes
  (`act`). A keyboard shortcut lights up the button it maps to and goes through the same path (`runSim`).
- No double runs: while any sim or advance request is in flight, every other sim and advance control is disabled
  (`simLock`, `body.sim-lock`) and a second click or key press is ignored, never queued. The server refuses one as
  well: a per-game lock on `/api/games/{gid}/sim` and the dynasty's one job at a time on `/api/dynasties/{id}/sim`
  both answer 409. `tests/test_app_loading.py` checks the server guards (always) and the page (Playwright, when a
  Chromium is on the machine: two presses of E send one sim).
- A thin accent progress bar (#F2A900) runs across the top of the page for any request over 200 ms: page and tab
  changes, player and team pages, the bracket, box scores (`request`, which every `raw()` call goes through).
- A loading panel, a centered modal over a dimmed page, for anything over 2 s: the game sims (at-bat, half inning,
  inning, three innings, end of game), the dynasty's Sim game, Advance day, week and the longer targets, and a
  dynasty's start, load and restore. It shows what is running ("Simming to end of game", "Advancing to Tue Mar 4"),
  the real progress the background job reports (games done of total, the current date) and the elapsed time. A step
  with no measurable progress (a game sim, the world build) shows a working indicator and the elapsed time instead:
  progress is never faked. "Stop at next pause" (`POST /api/dynasties/{id}/stop`) stops a dynasty sim at its next
  clean point: the end of the current day in the regular season, between two games in the postseason; the hub then
  shows the "stopped" pause and the next advance continues from there. The week's background sim while the user
  plays is cancelled the same way; a game sim cannot stop cleanly, so it has no Stop.
- Server waking up: when a request gets no answer within 4 s after a quiet spell, "Waking up the server — this can
  take up to a minute on the free plan" shows with a working indicator; a request that fails while the server is
  unreachable (`/api/ping`) is retried every 3 s until it answers, then what was clicked continues.
- Page loads show skeleton rows (gray bars at the real 38px row height) in tables and cards while data loads: the
  dynasty screens, the hub's standings and RPI, the player and team pages, the box score, the picker, the saves.
- Errors: a request that fails or times out replaces the loading state with a short message and a Retry button
  (`errorPanel`, the panel's failed state); no spinner runs forever.

## School colors and ballparks

Owner request 2026-10-10. One app-side table, `app/school_identity.csv` (built by `scripts/build_school_identity.py`,
report in `reports/school_identity.md`), keyed by engine team id: primary and secondary color as hex (plus `alt`, the
first non-white, non-black official color after the primary), the ballpark's full current name including the field
name ("Alex Box Stadium, Skip Bertman Field"), capacity and city where listed, a source URL, fetch date and
confidence per row (A from the school's own site, B from Wikipedia, D guessed or missing; every row is B today:
colors from Wikipedia's college color table, which cites each school's brand guide, and ballparks from the program's
Wikipedia article). `app/conference_tournaments.csv` holds the 2025 conference tournament sites the tournament
articles confirm. www.ncaa.com is never fetched. Display only: the engine never reads either file, and its park
factors are still the engine's own draw, not tied to these real ballparks (matching real parks is a future engine
change). `tests/test_app_identity.py` checks every school has both colors and a ballpark or an explicit D flag, every
color pair passes the contrast rule, and no engine or config module reads the table.

Colors (`app/identity.py`): school colors are accents, never backgrounds for large areas. They color the chip beside
a school name (standings, schedule, picker, bracket, box score line score), the stripe on the live scoreboard, the
header band of team and player pages and the user's own-team highlight; the app's accent (#F2A900) stays on buttons
and actions. Text on a school color is white or near-black, whichever reaches 4.5:1 (`identity.text_on`). A color too
dark to see on the #12151C background (navy, black, dark maroon: contrast under 1.45) gets a thin light border, and
where a visible color is needed as ink (the own-team stripe and tint, the header band) the first visible one of
primary, alt, secondary is used. When two teams with similar primaries meet on the scoreboard (CIE76 distance under
22), the away team's chip uses its secondary (its alt when the secondary is white or black).

Ballparks: the schedule, the game header ("at Alex Box Stadium, Skip Bertman Field · Baton Rouge, LA"), the box
score and the team page show the venue. Regionals and supers show the host school's park; Omaha games show Charles
Schwab Field Omaha; a conference tournament at a neutral site shows the confirmed 2025 site, one on campus shows the
dynasty's own host's park (the engine draws the predetermined hosts), and an unconfirmed site shows "Conference
tournament" with no venue. Nothing is guessed: a regular-season neutral-site game shows "neutral site".

## Conference names

Headers spell the conference out (`schools.CONFERENCE_FULL`: Conference USA, Missouri Valley Conference, Southern
Conference, Northeast Conference, Coastal Athletic Association, Ohio Valley Conference, Independent, Atlantic Sun
Conference, Metro Atlantic Athletic Conference, Western Athletic Conference, American Athletic Conference, and the
rest the same way); the identity file's short labels stay in tight spots (the top bar, the RPI lists' conference
column, the picker, tags).

## The calendar

One function maps engine dates to the real calendar (`calendar.py`): the engine counts days from the opening
week, a game's date being 7 × week + weekday with weekday 0 Monday, so date 0 is the Monday of the opening week.
The anchor is the engine's own season start (`config.phase6.SEASON_START`, the 2025 opening day, a Friday); the
opening day is read from the schedule (its first game's date, 4), never hard-coded. Every displayed date and
weekday goes through it: the page gets date 0's calendar date from `/api/league` (exhibitions, the main screen)
and from the hub (a dynasty's year; later years keep date 0 on a Monday), and every planned world step's calendar
gate is computed through it, so August 1, September 1, the second Wednesday of November and the portal windows
land on their real days (`tests/test_app_calendar.py`). The engine's own month lookup (`engine/world.py`) counts
from opening day itself and is not changed by the app.

## The advance loop: world steps

`Dynasty.advance` runs the regular season as a loop over calendar days (date 0 is the opening week's Monday).
Each day runs the registered world steps (`app/world_steps.py`) in order. A step has a name, a cadence (daily, or
weekly on one weekday), an order position and a run function that reads and writes the dynasty's state and
returns the auto-pause events it raised (type, message, link). The loop stops after the step that raised an event
whose type is enabled for the call: the Settings' auto-pauses on a longer sim (week end, postseason, Selection
Monday), "before my games" (`my_game`), and the call's own target (`my_game_done` for "Advance to next game" with
the AI playing it, `week_end` for "Advance week"). A step that paused is not marked done and runs again on the
next call, so a step must be resumable within its day. "Advance day" runs through the next day on which a step
did work. The world's date, the steps done today and the last pause are saved with the dynasty.

Registered now: `d1_games` (daily: every D1 game scheduled today in schedule order, the user's game pausing the
loop and deferring the games that depend on it, the background sim playing the rest of the week's independent
games). Planned slots, documented placeholders that later phases register without changing the loop, each gated
on its calendar dates from `design/phase9_recruiting.md` (Sections 10 and 12.1): `recruiting_week` (weekly,
Monday), `d2_games` and `juco_games` (daily), `portal_window`, `mlb_draft`, `signing_period`, `roster_cuts`,
`coaching_carousel`, each with its gate as engine-date windows of the dynasty year through `calendar.py`. The hub
lists them (`world_steps` in the hub state). The postseason is the engine's World
pipeline replayed over the recorded results (`Dynasty._run_post`); it follows the day loop once the regular
season's last game is played. The equality tests (`tests/test_app_dynasty.py`) hold: a dynasty run through the
loop equals `engine.season.simulate_season` for the same seed.

## Risk of leaving and the Players Leaving stage (2026-11-26)

- Roster tab, Risk column: each player's chance to return next year (`Dynasty.risk`, the offseason's own rates from
  `config.phase8.retention` on his class, role and playing time; the pace over the schedule once the league averages
  ten games a team, role rank before). Levels are display cuts: Low from 75%, Medium from 55%, else High.
- Year in review, Players Leaving: `GET /api/dynasties/{id}/leaving` lists who intends to leave (the plan the
  turnover applies; the same after a load), `POST /persuade {pid}` is one attempt (one per player,
  `config.phase8.PERSUADE_ATTEMPTS` per offseason), drawn from the player's own stream. `next_year` applies the plan
  less the persuaded players.

## Development on the screens (2026-11-27)

`_dev_json` in `app/dynasty.py`: `pot` (each developed rating's projected range, `engine.roster.potential` +-
`config.phase8.POTENTIAL_BAND`), `upside` (mean projected gain; display levels High from 3 points, Medium from 1.5)
and `last` (the last offseason's changes). Roster: Chg and Upside columns. Player page: the Development table.

## Roster cuts (2026-11-28)

"Run the offseason" on Year in review calls `POST /offseason` (`Dynasty.begin_offseason`: the turnover, development
and camp for every program, the user's camp held open). The Roster cuts panel (`GET /camp`) lists the roster and the
camp invitees by uid with status (Returning, New, Camp), ratings, Upside and last season's line; Keep/Cut toggles,
"Use the staff's picks" (the AI's cuts), then `POST /cuts {uids}` (`finish_offseason`) starts the next season.
`POST /next_year` still does the whole offseason with the AI's cuts.

## Recruiting and the portal (2026-12-24)
`app/recruiting.py`, `static/v2/recruiting.js`. The Recruiting tab is the high-school class: a week runs every Monday of the regular season (`world_steps.recruiting_week`), signing day is the last game. The Portal tab opens after Omaha from the Year in review screen. `GET /api/dynasties/{id}/recruiting` pages a board, `GET .../recruiting/{kind}/{i}` is one recruit's card, `POST .../recruiting` gives an order (work, offer, withdraw, drop), `POST .../portal/open` and `.../portal/week` run the portal, and `POST .../offseason` brings everyone in. Ratings are ranges around the truth that narrow as he is scouted. The boards are saved with the dynasty.
