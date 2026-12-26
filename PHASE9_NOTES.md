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
- Junior college and D2 have players but no teams or games (`program/lower.py`).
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

## Install 9B, recruiting depth (2026-12-25)
`program/scouting.py`, `program/lower.py`, `program/draft.py`, and additions to `program/recruiting.py` `Board`.
- **Four scouting services** rank every recruit, each with its own strengths, and share some of their errors. The board's rank and stars are their consensus. AI staffs believe half of the shared error, so the players everyone misses really do slip: about 10 of the true top 300 are ranked below 1,000.
- **Your coaches** file the reports. Each has an accuracy, a region he knows and a hidden blind spot that pushes one rating up or down as he watches. Once players he scouted arrive, the Showcases & Coaches screen shows how far his reports were off.
- **Showcases**: the assistant can cover one for 24 hours of the week's budget. Open tryouts draw the recruits who skip the circuit.
- **Pipelines** start from the real 2025 rosters by home state and follow the players on the roster. New dynasties' players have home states.
- **Official visits** are worth more on a home weekend and more again when the series is won, for every program; at most five visitors a weekend for the user.
- **Second thoughts**: a commitment is verbal until signing day. A recruit who wavers gives his school a week. Anyone can work on another school's commitment.
- **Next year's class**: juniors can be watched, messaged and called from the same weekly hours. Next season they are the seniors, with talent that has moved.
- **Draft day**: 600 picks. The Division I ones are the offseason plan's. About 100 high-school signees are drafted and about 65 turn pro. NIL can answer a bonus.
- **Junior college and D2**: the best unsigned recruits and the best players the portal left out play on, develop, and come back into the portal; about 185 a year land in Division I.

**Checks** (`scripts/check_recruiting.py`, 12 years, 2 seeds): SD of team strength .49 (fresh leagues .492), P4 mean .56 (.566), spread of talent .13 and .80 (.132 and .793). In-state shares .42 / .51 / .40 by tier against real .43 / .45 / .39; within 300 miles .60 / .70 / .65 against .59 / .64 / .65.

**Left for later**: NCAA contact, quiet and dead periods, home visits, hiring and firing coaches (Phase 11), dealbreakers, NIL that falls through, full D2 and junior college seasons (career mode).

**Long run** (`reports/programs.md`, 2 dynasties of 12 years): win pct correlation .62 one year apart and .36 eight years apart (real .59 and .37); 10 and 9 different champions in 12 years. Runs per game sit a little high in years 3 and 4 (6.90 against 6.69 to 6.83 later). The lead: year 1's drawn players have no class gradient (freshmen as good as seniors), so the first returners gain on top of it, mostly in home runs. It washes out by year 6.
