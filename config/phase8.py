"""Phase 8 constants: roster rules (the container). Plan: plans/phase8_plan_2026-11-26.md (on ui-prototype);
yardstick: benchmarks_phase8_11.json, PHASE8_NOTES.md. Anything not traced there is marked # GUESS and listed in
GUESSES.md.
"""
from __future__ import annotations

FEATURES = {"classes": True,
            "individual_bench": True,     # bench batters draw their own Contact, Gap and Power (below)
            "development": True,
            "camp": True,
            "draft": True,
            "programs": True,
            "money": True}              # program.money: the money pools (bookkeeping only); classes: every player carries a class year on the five-year clock (engine.roster)


def on(feature: str) -> bool:
    return bool(FEATURES.get(feature))


# ---- class years and year-to-year turnover (engine.roster) ----------------------------------------------------
# NCAA Division I from 8/1/26 (benchmarks_phase8_11.json rules_2026_27; owner note 2026-11-26): five years to play
# five seasons, no redshirts. A player's class is his year on that clock.
CLASSES = ("Fr", "So", "Jr", "Sr", "5th")
YARDSTICK = __import__("pathlib").Path(__file__).resolve().parents[1] / "benchmarks_phase8_11.json"
_ROSTER = None


def roster() -> dict:
    """Class shares by tier and the share of each class that returns to the same program, from the Phase 8-11 yardstick (2025 rosters, 232 schools; WMT player seasons 2022-2026).

    shares[tier][class]   listed class shares (the yardstick's Gr is the fifth year), unknowns dropped
    stay[class]           P(back with the same program next season); 0 after the fifth year (the clock)
    (The newcomers' class mix is solved each offseason from these shares: engine.roster apply_offseason.)
    The class shares and the return rates predate the five-year clock (2025 rosters; 2022-2026 pairs), so the
    fifth-year share and the seniors' return rate are the old rules' (graduate students, .12): to be replaced
    by the 2027 rosters."""
    global _ROSTER
    if _ROSTER is None:
        import json
        y = json.loads(YARDSTICK.read_text())
        cls, ret = y["roster_composition_2025"]["class_by_tier"], y["development_2022_2026_wmt"]["retention_by_class"]
        src = {"Fr": "Fr", "So": "So", "Jr": "Jr", "Sr": "Sr", "5th": "Gr"}
        stay = {c: (float(ret[src[c]]["same_team"]) if c != "5th" else 0.0) for c in CLASSES}
        shares = {}
        for tier in ("p4", "mid", "low"):
            raw = [float(cls[tier][src[c]]["share"]) for c in CLASSES]
            shares[tier] = dict(zip(CLASSES, [x / sum(raw) for x in raw]))
        _ROSTER = {"shares": shares, "stay": stay}
    return _ROSTER


# ---- who leaves: by class, role and playing time (engine.roster plan_offseason) -----------------------------------
# data/wmt_player_seasons/retention_by_class.csv, scope class_role_tercile (tools/fetch_wmt_player_seasons.py):
# each player-season's status the next season, seasons pooled. Playing time is the season's PA (batters) or BF
# (pitchers): under USAGE_FLOOR the bucket is "unknown" (the source's own floor, MIN_PA = MIN_BF = 50, a GUESS
# there and listed in GUESSES.md); over it, thirds of playing time among the players of the role over the floor
# that season (t1 the least used, t3 the most).
USAGE_FLOOR = 50
BUCKETS = ("unknown", "t1", "t2", "t3")
RETENTION_CSV = YARDSTICK.parent / "data" / "wmt_player_seasons" / "retention_by_class.csv"
_RETENTION = None


def retention() -> dict:
    """stay[role][class][bucket] = P(back with the same program next season), role "batter" or "pitcher"; n the
    player-seasons behind each cell. The fifth year is 0 (the clock). Seniors' rates are the old rules' (see
    roster()): a senior now has a fifth season, so they will rise once the 2027 rosters are in."""
    global _RETENTION
    if _RETENTION is None:
        import csv
        cnt = {}
        with open(RETENTION_CSV) as f:
            for r in csv.DictReader(f):
                if r["scope"] != "class_role_tercile" or r["class"] not in CLASSES:
                    continue
                c = cnt.setdefault((r["group"], r["class"], r["group2"]), [0, 0])
                c[0] += int(r["same_team"]); c[1] += int(r["same_team"]) + int(r["other_client_team"]) + int(r["absent"])
        stay, n = {}, {}
        for role in ("batter", "pitcher"):
            stay[role] = {c: {b: (cnt[(role, c, b)][0] / cnt[(role, c, b)][1] if c != "5th" else 0.0) for b in BUCKETS} for c in CLASSES}
            n[role] = {c: {b: (cnt[(role, c, b)][1] if c != "5th" else 0) for b in BUCKETS} for c in CLASSES}
        _RETENTION = {"stay": stay, "n": n}
    return _RETENTION


# Playing-time bucket when no season has been played (a league straight from the draw: tests and reports). The dynasty
# always passes the season's real PA and BF. By role group and rank within it (Player.order).
# GUESS: the top six regulars, weekend starters and the first reliever play like the most-used third, and so on down.
N_BENCH_PLAY = 12            # GUESS: bench batters ranked 9-11 by starts get 50+ PA (Player.order counts the regulars)


def role_bucket(group: str, order: int) -> str:
    if group == "regular":
        return "t3" if order < 6 else "t2"
    if group == "sp_weekend":
        return "t3"
    if group == "sp_midweek":
        return "t2"
    if group == "rp":
        return "t2" if order < 2 else "t1" if order < 7 else "unknown"
    return "t1" if order < N_BENCH_PLAY else "unknown"          # bench


# The label shown for why a player is leaving. Display only: the departure itself is the stay rate above. The draft
# and the portal get their own mechanisms in the next steps (plans/phase8_retention_2026-11-26.md).
# GUESS: a most-used junior leaving is a draft departure; a little-used underclassman leaves for playing time.
ONE_HALF = 0.5              # the midpoint of a rank, for a percentile


def reason(year: str, bucket: str, drafted=None) -> str:
    """`drafted` False: the draft has run and did not take him, so he is not a draft departure."""
    if year == "5th":
        return "Eligibility"
    if year == "Jr" and bucket == "t3" and drafted is None:
        return "MLB Draft"
    if year == "Sr":
        return "Graduation"
    if bucket in ("unknown", "t1"):
        return "Playing time"
    return "Transfer"


# Persuasion (owner decision 2026-11-26): at the Players Leaving stage a coach may ask a leaving player to stay, one
# attempt per player. The number of attempts per offseason will come from coaching attributes, 3 to 8 (the skill
# tree, later); every coach has the base number until then. A fifth-year cannot be asked (the clock).
PERSUADE_ATTEMPTS = 3          # owner: 3-8 by coaching attributes; the base
PERSUADE_ATTEMPTS_MAX = 8
# GUESS: an attempt succeeds with the player's own stay rate (a senior is hard to keep, a freshman easy).


# ---- individual bench batters (owner decision 2026-11-26, "every player is an individual") --------------------
# The Phase 2 talent fit (scripts/build_phase2_benchmarks.py: method of moments on player-season rates) leaves the
# individual spread of bench batters unidentified for three rates: with their few plate appearances the observed
# variance is no larger than the binomial noise, so the estimate is 0 for BABIP and the extra-base share and .089 for
# HR, against .098, .225 and .456 for regulars. The engine then drew eight bench batters per team with the same Contact
# and Gap and nearly the same Power. From Phase 8 on a bench batter is a future regular and a pinch-hitting choice, so
# he needs his own talent: for those rates a bench batter's individual SD is the regulars' (the mean stays the bench
# group's own fitted mean). The fitted values are kept beside the ones used (`sd_ind_logit_fitted`).
BENCH_SD_FROM_REGULARS = ("HR", "BABIP", "XBH")     # GUESS (the bench spread is not identified by the data; grade C)


def individual_bench(talent: dict) -> dict:
    """The talent table with the bench batters' individual SDs of BENCH_SD_FROM_REGULARS replaced by the regulars'
    (a copy; the input is untouched). With the feature off, the table as fitted."""
    if not on("individual_bench"):
        return talent
    import copy
    out = copy.deepcopy(talent)
    for r in BENCH_SD_FROM_REGULARS:
        g = out["batter"][r]["groups"]
        g["bench"]["sd_ind_logit_fitted"] = g["bench"]["sd_ind_logit"]
        g["bench"]["sd_ind_logit"] = g["regular"]["sd_ind_logit"]
    return out
# ---- development: how a returning player changes from one season to the next (engine.roster develop) ------------
# Mean change by class and rate, logit scale: benchmarks_phase8_11.json development_2022_2026_wmt aging_by_class
# (the same players in consecutive seasons, both over the floor) less the regression-to-the-mean part that
# survivor selection puts into the measured change (survivor_bias rtm_bias_logit; PHASE8_NOTES section 8). The
# yardstick's curves stay uncorrected (owner request); the engine needs the change in true talent, so it subtracts.
# The class is the season just played: "Fr" is the change from the freshman to the sophomore season. The senior
# rows (83 batters, 71 pitchers) are the fifth-year change and are noisy.
DEV_RATES = {"batter": {"K": "k_pct", "BB": "bb_pct", "HR": "hr_pct", "BABIP": "babip"},
             "pitcher": {"K": "k_pct", "BB": "bb_pct", "HR": "hr_pct"}}
# Not developed, no data by player: the extra-base share (Gap), HBP, pitchers' BABIP and XBH components, Hold.
# GUESS: zero change.
# Glove, Arm, Stamina and Speed (owner decision 2026-11-27: glove improves, speed slightly, stamina and arm improve).
# No player-level data: mean gain in rating points after a season in each class.  GUESS, every number.
DEV_TOOLS = {"glove":   {"Fr": 2.0, "So": 1.5, "Jr": 1.0, "Sr": 0.5},
             "arm":     {"Fr": 1.5, "So": 1.0, "Jr": 0.5, "Sr": 0.0},
             "stamina": {"Fr": 2.0, "So": 1.5, "Jr": 1.0, "Sr": 0.5},
             "speed":   {"Fr": 0.5, "So": 0.5, "Jr": 0.0, "Sr": 0.0}}
DEV_TOOL_SPREAD = {"glove": 0.5, "arm": 0.5, "stamina": 0.5, "speed": 0.1}     # GUESS: each tool's individual part, as a share of DEV_SD_POINTS
# How far a player strays from his class's mean gain in a year: about 5 rating points by the year-to-year correlations of the
# same data, 9 by the raw spread of the changes, which also holds his role and schedule (scripts/fit_development_spread.py, C;
# raised from a guessed 1.8 on 2026-12-24). The lower one is used.
DEV_SD_POINTS = {"potential": 2.0,    # SD across players of a player's own yearly gain, fixed for his career (his potential).  GUESS: how the 5 points split between the two
                 "year": 4.5}         # SD of one offseason's luck around it
# A league without recruiting (engine.roster apply_offseason: tests and reports; no dynasty since 2026-12-24) keeps the smaller spread
# its newcomers were balanced for: this share of DEV_SD_POINTS.
DRAWN_DEV = 0.35
POTENTIAL_BAND = 4                    # display: a potential rating is shown as a range of +- this many points x the square root of his seasons left: booms and busts
_DEV = None


def development() -> dict:
    """mean[role][class][rate] = mean change in true talent (logit) after a season in that class, role "batter" or
    "pitcher", rates of config.phase2.RATES (0 where DEV_RATES has none)."""
    global _DEV
    if _DEV is None:
        import json
        d = json.loads(YARDSTICK.read_text())["development_2022_2026_wmt"]
        from config.phase2 import RATES
        mean = {}
        for role, m in DEV_RATES.items():
            mean[role] = {}
            for c in CLASSES[:-1]:
                mean[role][c] = {r: (float(d["aging_by_class"][role][c][m[r]]["delta_mean"]) - float(d["survivor_bias"][role][c][m[r]]["rtm_bias_logit"])) if r in m else 0.0 for r in RATES}
        _DEV = {"mean": mean}
    return _DEV


# ---- camp and cuts: more players than roster spots (engine.roster cut_roster) ----------------------------------
# Owner decision 2026-11-26: rosters deeper than the players who appear, so cuts bind (keep the raw freshman or the
# polished senior). Each offseason a program brings in more players than it has openings; the extras compete in camp
# and the roster is cut back to the size the engine plays with before the season.
# GUESS, both: real fall rosters run about 40 to 45 against the 34-man limit, with no count by side in the repository.
CAMP_EXTRA = {"bat": 3, "pit": 3}
# AI programs cut the lowest current value among bench batters, relievers and the camp extras (never a regular or a
# starter), value as engine.league ranks them.  GUESS: they ignore potential.


# ---- the MLB draft (engine.roster run_draft) --------------------------------------------------------------------
# benchmarks_phase8_11.json mlb_draft_2021_2026 (MLB's feed, tools/fetch_mlb_draft.py). Each June the D1 picks are
# taken class by class: the number of each class is the feed's mean (2021-2026, fifth-years and graduates together),
# and within a class the picks are the best players by pro value with scouting noise. The tier split, the picks per
# program and the programs with a pick are then outcomes to check, not inputs.
DRAFT_CLASS = {"So": "SO", "Jr": "JR", "Sr": "SR", "5th": ("5S", "GR")}
DRAFT_BANDS = (("R1+", (1, 1)), ("R2-5", (2, 5)), ("R6-10", (6, 10)), ("R11-20", (11, 20)))
# Pro value: the hitting value engine.league ranks lineups by (batters) or K - BB - HR talent (pitchers), each as a
# percentile within its side so the two sides are drafted in proportion to their numbers.  GUESS: no positional or
# tools premium, and equal standing of hitters and pitchers (the feed's position field is not in the repository).
DRAFT_NOISE_SD = 0.35       # GUESS: scouting noise on the pro value, in SDs of the value's normal score
# Signing (the sign-or-return decision). College seniors and fifth-years have no leverage and sign. Unsigned picks
# are 39 to 53 a year in the feed's proxy, most of them high-school picks in rounds 11-20 (137 of 295 there, 5 of 511
# in rounds 1-10); what is left for college players is on the order of 15 to 25 a year, nearly all underclassmen
# taken late.  GUESS (grade D): the split below reproduces that order of magnitude.
DRAFT_SIGN = {"Sr": {"R1+": 1.0, "R2-5": 1.0, "R6-10": 1.0, "R11-20": 1.0},
              "5th": {"R1+": 1.0, "R2-5": 1.0, "R6-10": 1.0, "R11-20": 1.0},
              "Jr": {"R1+": 1.0, "R2-5": 0.99, "R6-10": 0.98, "R11-20": 0.85},
              "So": {"R1+": 1.0, "R2-5": 0.97, "R6-10": 0.95, "R11-20": 0.70}}
_DRAFT = None


def draft() -> dict:
    """by_class[class] = D1 picks a year of that class; bands = [(band, (first round, last round), share of the D1
    picks)] from the pooled 2021-2025 picks by band."""
    global _DRAFT
    if _DRAFT is None:
        import json
        d = json.loads(YARDSTICK.read_text())["mlb_draft_2021_2026"]
        by = d["college_drafted"]["d1_by_class"]
        years = [y for y in by if y.isdigit()]
        tags = lambda c: DRAFT_CLASS[c] if isinstance(DRAFT_CLASS[c], tuple) else (DRAFT_CLASS[c],)
        by_class = {c: sum(by[y][t] for y in years for t in tags(c)) / len(years) for c in DRAFT_CLASS}
        pooled = d["pooled_2021_2025_by_band"]
        tot = sum(pooled[b]["d1"] for b, _ in DRAFT_BANDS)
        _DRAFT = {"by_class": by_class, "bands": [(b, r, pooled[b]["d1"] / tot) for b, r in DRAFT_BANDS]}
    return _DRAFT


# ---- money pools (program.money): bookkeeping only, owner decision 2026-11-26 (plan decision 4) -----------------
# Three pools per program, the spec's Section 6: scholarship aid, a revenue-share allocation, the NIL collective.
# Nothing in the engine or any gated row reads them; no offers until Phase 9. Sources: data/phase8_11/manual_entries.json
# program_money_public_2025_26 (PHASE8_NOTES sections 9-10, Money pools), EADA baseball expenses in
# data/schools/report_cards.csv, IPEDS HD2024 CONTROL (public or private).
# Cost of attendance, 2025-26, national averages (College Board, Trends in College Pricing and Student Aid 2025, Figure
# CP-1: public four-year in-state 30,990, out-of-state 50,920, private nonprofit four-year 65,470). Grade B: national
# averages, not each school's (IPEDS IC_AY per school is the replacement; not fetchable from this sandbox).
COA = {"public_in": 30990, "public_out": 50920, "private": 65470}
IN_STATE_DEFAULT = 0.4       # GUESS: in-state share for a state with no 2025 roster row (the tiers run 39 to 45%)
COA_GROWTH = 0.03            # GUESS: a year's rise in the published budget (2025 report: just under 3% nominal at publics)
OLD_LIMIT = 11.7             # the pre-House scholarship limit: opt-outs stay at it; aid above it counts against the cap (16.13.1.5)
AID_OVER_LIMIT_CAP = 2500000 # ... up to this much (16.13.1.5; manual_entries scholarships_after_11_7, A)
REV_CAP = {1: 21580000}      # the athletics-wide revenue-share cap, 2026-27 (collegesportscommission.org, A): context only
REV_CAP_GROWTH = 0.04        # +4% expected in 2027-28 (B), then recalculated every three years; held at 4% (GUESS)
# Opt-outs: 54 D1 baseball programs not opted in to revenue sharing (Sportico via baseballcollegian.com, 2026-03-18, B),
# counted by conference. Which members: the conference's lowest EADA baseball budgets.  GUESS (who); counts B.
# Big Sky has no baseball here; the source's 5 "others" are not identified and are left opted in.
OPT_OUTS = {"Ivy League": 8, "Patriot": 10, "NEC": 8, "ASUN": 5, "Big South": 4, "MAAC": 3, "Southland": 2,
            "SoCon": 2, "America East": 2}
# Scholarship equivalents by the school's EADA baseball budget percentile within its tier, p: lo + slope x p, capped at
# the 34-man ceiling. Shape from the source (D): full funding at a minority of P4 programs, 20-30 at most of the rest
# of P4, 11.7 or less at most mid and low programs.  GUESS: the lines, every number.
SCHOLARSHIP_EQ = {"p4": (20.0, 18.7), "mid": (8.0, 7.4), "low": (5.0, 6.7)}
ROSTER_CEILING = 34
# Revenue share, dollars a year, by the same percentile: P4 max x p^1.5 (median about 390K: Texas Tech's 389,500 in
# 2025-26 and LSU's 1.08M plan for 2026-27 bracket it; "P4 median under $500K"); mid only above its median, up to
# MID_MAX; low zero ("mostly zero").  GUESS (grade D), every number.
REV_SHARE = {"p4": 1100000, "mid": 150000, "low": 0}
REV_SHARE_POWER = 1.5
# The NIL collective's yearly capacity (not the school's money; outside the cap): a tier base times
# NIL_SPREAD[0] + NIL_SPREAD[1] x q, q the mean of the school's Brand Exposure and Facilities scores as percentiles
# within its tier. No baseball payroll is public (manual_entries nil_baseball: anecdotes only, a mid-major ace's
# $400K transfer offer; SportsGrid valuations $125K-$850K).  GUESS (grade D), every number.
NIL_BASE = {"p4": 1000000, "mid": 200000, "low": 40000}
NIL_SPREAD = (0.4, 1.2)
# Winning moves both school-side pools from year to year: target x (1 + WIN_SLOPE x (win pct - .5)) x the postseason
# bonus, and each year's pool moves SMOOTH of the way to its target.  GUESS, every number.
WIN_SLOPE = {"nil": 0.8, "rev": 0.3}
POST_BONUS = {"nil": {"omaha": 1.25, "super": 1.10, "regional": 1.05}, "rev": {"omaha": 1.08, "super": 1.04, "regional": 1.02}}
SMOOTH = 0.3
# Allocation to players (the AI's and, until Phase 9 offers, the user's): players are ordered by pro value (engine.roster
# run_draft's percentile within his side) and weighted by z, the normal score of his rank on his own roster (the best
# of 35 about +2.2).  GUESS: the weights and counts (the best player takes about 30% of the NIL commitments).
SCH_WEIGHT = 0.8             # scholarship % proportional to exp(SCH_WEIGHT x z), at most 100%, in steps of SCH_STEP
SCH_STEP = 0.05
REV_TOP, REV_WEIGHT = 8, 1.0 # revenue share to the best REV_TOP players, proportional to exp(REV_WEIGHT x z)
NIL_TOP, NIL_WEIGHT = 10, 1.2  # NIL commitments to the best NIL_TOP players, proportional to exp(NIL_WEIGHT x z)
NIL_COMMIT = 0.8             # share of the collective's capacity committed to players; the rest is its reserve


# ---- programs that move (engine.roster move_programs): owner go-ahead 2026-12-22 (Install 8B) -------------------------
# A team's own part of (o, d), beyond its tier and conference, is split into a lasting part (PROGRAM_LASTING of its
# variance: tradition, place, money) and a form that carries over PROGRAM_CARRY a year. Each year's new form is drawn
# from the tier's fitted team covariance (config.phase2 team_draw), so the league mean and the spread by tier stay the
# calibrated ones and only who sits where changes.
# Fitted to the year-to-year correlation of D1 win pct on the scoreboards 2017-2019 and 2022-2025 (282 schools in all
# seven seasons; bootstrap SE over schools): .59, .52, .46, .40, .42, .41, .41, .37 at 1 to 8 years apart (SE .026,
# .031, .035, .041, .037, .037, .040, .054), through a win-pct model of the engine's own seasons. Before: about .73 at
# every distance. scripts/check_programs.py measures it on the full sim.
PROGRAM_LASTING = 0.35
PROGRAM_CARRY = 0.25
# Last season's results against what the team's strength predicts (a z-score within the tier) are this share (a
# correlation) of the new form's draw toward a better team; the rest is chance.  GUESS: recruiting replaces most of it (Phase 9).
PROGRAM_RESULTS = 0.35
# How much each role group weighs in a team's level: mean PA per regular and bench batter, mean BF per weekend starter,
# midweek starter and reliever, in the engine's own seasons (seed 101, year 5), as shares of the side's most-used group.
GROUP_WEIGHT = {"regular": 1.0, "bench": 0.24, "sp_weekend": 1.0, "sp_midweek": 0.55, "rp": 0.32}
# The share of the gap between a returner's level and the program's new one that he makes up in the offseason (a program
# on the rise develops its players).  GUESS.
PROGRAM_RETURNERS = 0.5
# Newcomers carry the rest of the team's change of level, so they arrive beyond it by the
# returners' weight over theirs, at most this ratio.  GUESS (a team with few openings turns more slowly).
PROGRAM_CATCH_UP_MAX = 2.0
# After an offseason a returning reliever takes the last weekend starter's job when he is better by this many logits of
# K - BB - HR talent (one move a team a year; about 85 of the 307 teams make one). A lower bar widens the starters' spread past the drawn league's.  GUESS.
ARM_MARGIN = 0.75
# The cuts keep better, so older, players than the class mix is solved for: sophomores and seniors ran 2 points short and
# juniors 3 over the 2025 rosters' shares. Each year's newcomer mix takes back this part of the running error.  GUESS (the
# speed; the target is the rosters' shares).
CLASS_CORRECTION = 0.5
