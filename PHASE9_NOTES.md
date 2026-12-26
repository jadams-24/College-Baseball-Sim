# Phase 9 notes: recruiting

## Install 9A, first playable version (2026-12-24)

**What it does.** The players who fill Division I rosters now choose their schools. All 307 programs recruit one national high-school
class during the season and one transfer portal after Omaha. The user has the same hours, actions and rules as the AI staffs.

**Where it lives.**
- `program/recruiting.py`: the pools, what recruits want, the weekly market. Reads the report cards, so it is outside `engine/`.
- `engine/roster.py` `apply_recruited`: the offseason with recruited newcomers (development, arrivals, cuts, depth chart).
- `app/recruiting.py`: the boards in a dynasty, the budget, the fog of war, what the screens read.
- `config/phase9.py`: every constant. `data/phase9/recruited_fit.json`: fitted inputs (`scripts/build_phase9_recruiting.py`).

**How talent stays calibrated.**
- A high-school recruit or junior college player is a player of a fresh draw of the engine's league, so the pools keep the engine's shapes and correlations.
- Returners improve and the draft takes the best, so the pools are drawn lower by a shift the league learns each year (`League.pool_shift`), and wider (`POOL_SPREAD`). Nobody who has signed is adjusted.
- A program's strength (o, d) is read from its roster by the regression of drawn strength on roster worth in fresh leagues (r = .97 and .96).
- `scripts/check_recruiting.py` runs offseasons without games and compares with fresh leagues; `scripts/check_programs.py` runs whole dynasties.

**Programs move** because their rosters do. Tradition moves with each season's results, and part of brand, facilities, atmosphere and draft development moves with it. The Install 8B mechanism (`move_programs`) is used only by leagues without recruiting.

**Simplifications of this version.**
- The class is recruited beside the games and signs when the regular season ends. Real seniors sign in November.
- One class at a time; no decommitments, services, showcases, pipelines, JUCO or D2 seasons (9B).
- Revenue share is still paid by the staff.

**A dynasty saved before this version** opens a board in the week it is in, with the weeks that are left.

**Found on the way.** The user's staff first worked any recruit in the country while AI staffs work only recruits who list them: left alone, a bottom program climbed into the top 40. It now follows the AI staffs' rule (`Board.on_list`).

## Players shaped like their positions (2026-12-24)
- `scripts/build_position_profiles.py` measures how each position's hitters and base stealers differ from their own teammates in the 2025 play-by-play (190,000 plate appearances; `data/phase10/position_profiles.json`, B). Center fielders and shortstops run, right fielders and first basemen hit, catchers do neither, second basemen make contact without power.
- `engine/positions.py` `shape` hands out the positions of each team's regulars and bench again by fit. Every player keeps his bat, legs and glove, so no league total can move. `scripts/solve_positions.py` solves the weights that reproduce the profiles (worst miss .08 SD).
- The Glove rating is absolute now: errors read it against the average glove at the position. A first baseman moved to shortstop makes errors.
- Used by dynasties (new ones at the start, everyone's recruits after that) and not by the reports' leagues, so no gate moves.  A dynasty still equals the engine's own season game for game: `simulate_season(prepare=...)` gives the engine the same shaped players. A bat is judged against his position's average when recruits are ranked, players are cut and the draft picks.

## Wider development (2026-12-24)
- `scripts/fit_development_spread.py`: true talent strays from the class's mean change by about 5 rating points a year (year-to-year correlations; 9 by the raw spread, which holds role and schedule too). The game had 1.8. `DEV_SD_POINTS` is now 2.0 lasting and 4.5 luck.
- Potential is shown as a wider range the more seasons a player has left. The recruit pools are drawn a little narrower, because careers now spread talent by themselves.
- After the offseason the news names the user's biggest breakouts and steps back.
- Glove, arm and stamina keep about the size of change they had (no data).

**Long run (2 dynasties x 12 years, `reports/programs.md`).** Win pct correlation .61 one year apart and .35 eight years apart (real .59 and .37); 11 different champions in 12 years in each; runs per game 6.65 to 6.92, settled from year 5. `POOL_CORRECTION` is .15: at .7 the pools overshot and homers and runs cycled.

## Every program keeps to its budget (2026-12-25)
- An AI program's staff, and the user's own staff, can promise only what its pools have free: scholarships and NIL less the deals of the players it expects back (`funds`). The high-school class gets the share its spots are of all spots expected to open; the portal gets the rest once the returners are known.
- Staffs price their targets in the order they want them: the ask while the money lasts, then what is left, then a roster spot with no aid. With money to spare they go one step (25%) over. Open offers count against the money, as the user's always have, and a staff that moves on takes its offer back.
- An offer under or over the ask moves interest by the formula the user's offers use. The race shows what each rival has offered.
- What a recruit signs for is his deal on the roster (`write_deals`); his revenue share still comes from the staff.
- `scripts/check_recruiting.py`: no program over budget in any year, scholarships 84 to 91% used in every tier, talent spread and tier gaps where they were. Mid and low collectives keep most of their NIL: only the top fifth of a class asks for any.
