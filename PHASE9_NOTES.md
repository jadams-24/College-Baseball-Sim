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
- AI offers are always at the recruit's ask, and AI programs are not held to their money pools.
- Revenue share is still paid by the staff.

**A dynasty saved before this version** opens a board in the week it is in, with the weeks that are left.

**Found on the way.** The user's staff first worked any recruit in the country while AI staffs work only recruits who list them: left alone, a bottom program climbed into the top 40. It now follows the AI staffs' rule (`Board.on_list`).

## Not in this version, still in the 9A plan
Position-shaped players, and bigger, less certain development. Both change the engine's calibrated draws and need the full gates.
