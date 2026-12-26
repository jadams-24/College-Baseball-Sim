"""Phase 9 constants, first playable version (Install 9A, 2026-12-24): the high-school class, the transfer portal, the weekly
board, offers. Spec: design/phase9_recruiting.md. Used by program/recruiting.py and engine/roster.py's recruited offseason.
Sources where there is one; everything else is marked GUESS and listed in GUESSES.md.
"""
from __future__ import annotations

FEATURES = {"recruiting": True}


def on(feature: str) -> bool:
    return bool(FEATURES.get(feature))


# ---- the calendar of the first playable version -------------------------------------------------------------------------
# The high-school class is recruited week by week during the season and signs when the regular season ends; the portal opens
# after Omaha. A game simplification (real seniors sign in November): the weekly board runs beside the games.
HS_WEEKS = 14                # one recruiting week per week of the regular season (config.phase2.WEEKS)
PORTAL_ROUNDS = 4            # the June window, one round per week (30 days: spec Section 12.1, item 7)

# ---- who is in the pool -------------------------------------------------------------------------------------------------
HS_SURPLUS = 1.25            # recruits per freshman roster spot in D1; the rest go to JUCO, D2 or pro ball.  GUESS
PORTAL_SURPLUS = 1.20        # portal players (entrants and junior college) per opening left after Omaha.  GUESS
# The best arms and bats leave for pro ball and the weakest recruits never sign, so rosters end up more alike than the pools:
# the pools are drawn this much wider than the calibrated league, which keeps the league's own spread of talent (fitted, scripts/check_recruiting.py)
POOL_SPREAD = {"bat": 1.05, "pit": 1.23}
JUCO_POOL = 1050             # junior college players in the pool a year (JUCO to D1 about 900-1,100 a year, yardstick 7b, C)
JUCO_CLASS = {"So": 0.35, "Jr": 0.65}    # class a junior college player arrives in ("enter mostly as juniors", PHASE8 yardstick 2; the split a GUESS)
# Position groups a program recruits by
BUCKETS = ("C", "1B", "2B", "3B", "SS", "OF", "P")
BUCKET_OF = {"c": "C", "1b": "1B", "2b": "2B", "3b": "3B", "ss": "SS", "dh": "1B", "lf": "OF", "cf": "OF", "rf": "OF"}
ROSTER_PLAN = {"C": 3, "1B": 2, "2B": 2, "3B": 2, "SS": 2, "OF": 6}      # the 17 position players a staff wants: the engine's own mix of positions, rounded

# ---- what a recruit wants ------------------------------------------------------------------------------------------------
# Base weights: NCAA GOALS 2025, D1 men (all sports): share naming each factor in his choice (spec Section 12.2): chance to
# play .90, academics .72, facilities .56, proximity .55, exposure .50, pro development .40, NIL .23. The other five are GUESS.
CATEGORIES = ("playing_time", "proximity", "academic_prestige", "facilities", "brand_exposure", "omaha_contender", "draft_development",
              "conference_prestige", "campus_life", "program_tradition", "ballpark_atmosphere", "climate", "money")
WEIGHT = {"playing_time": .90, "proximity": 2.0, "academic_prestige": .40, "facilities": .56, "brand_exposure": .50, "omaha_contender": .50,
          "draft_development": .40, "conference_prestige": .40, "campus_life": .40, "program_tradition": .40, "ballpark_atmosphere": .30,
          "climate": .25, "money": .23}      # proximity raised and academics lowered from the survey: the 2025 rosters are 39-45% in-state.  GUESS (both moves)
TOP_WEIGHT = (2.6, 1.8, 1.2)     # added to his first, second and third priorities.  GUESS
# Draft-level recruits (the top TOP_CLASS of the class) weigh Money and Draft Development this much more (owner decision 2026-10-08).  GUESS (size)
DRAFT_LEVEL, DRAFT_LEVEL_X = 0.93, 2.5
PROXIMITY_MILES = 350.0          # a school this far from home is worth 1/e of one next door.  GUESS, fitted to the 2025 in-state and 300-mile shares
IN_STATE_BONUS = 0.45            # GUESS, same fit

# ---- interest points ----------------------------------------------------------------------------------------------------
APPEAL = 5.0                     # points from the grade card at a perfect fit.  GUESS
LEVEL_UP, LEVEL_FREE = 15.0, 0.08    # points lost per squared step when the program is below his level by more than LEVEL_FREE
LEVEL_DOWN = 15.0                # the same for a program well above his level: it is not looking at him
LEVEL_MIX = 0.20                 # a program's level: this much its present team, the rest its lasting name (tradition, conference, brand, facilities).  GUESS
STAFF_LEVEL, STAFF_CARRY = 0.70, 0.20       # an AI staff's selling: SDs of level it is worth, and its carry-over a year.  GUESS, fitted to the spread within tiers
LEVEL_RANGE = 0.7                # how far apart the levels of the best and worst programs' usual recruits are, as a share of the whole class
GRADE_RANGE = 0.25                # how far a grade card's extremes move a recruit, against distance and playing time.  GUESS (both fitted to the spread of team strength)
REP_CARRY = 0.85                 # a program's tradition: this much of last year's, the rest its latest season.  GUESS
NAME_FOLLOWS = 0.8               # how much of a move in tradition its brand, facilities, atmosphere and draft development make with it.  GUESS (Phase 11 replaces it)
CANDIDATES = 8                   # schools on a recruit's list (the user's school can always join it).  GUESS
LIST_NOISE = 0.45                # SD of taste no grade explains, points.  GUESS

# ---- the recruiting week (the same for every program) -----------------------------------------------------------------------
HOURS = (90, 60)                 # weekly staff hours: base + this x the program's budget percentile in D1.  GUESS
RECRUIT_CAP = 40                 # most hours on one recruit in a week.  GUESS
MAX_TARGETS = 35
# action -> hours, points of interest at a perfect fit, share of the rating fog it clears, chance it reveals a priority.  GUESS, all
ACTIONS = {
    "message": {"label": "Message", "hours": 4, "points": 0.13, "fog": 0.00, "reveal": 0.25, "tip": "Texts and DMs. Cheap, small, and you may learn what he wants."},
    "call": {"label": "Phone call", "hours": 8, "points": 0.27, "fog": 0.00, "reveal": 0.60, "tip": "A steady push that usually reveals one of his priorities."},
    "scout": {"label": "Watch him play", "hours": 10, "points": 0.07, "fog": 0.45, "reveal": 0.10, "tip": "Send a coach. Narrows his rating ranges a lot."},
    "pitch": {"label": "Pitch your program", "hours": 16, "points": 0.80, "fog": 0.05, "reveal": 0.30, "tip": "Sell one strength. Big if it is something he cares about and you are good at it, wasted if not."},
    "visit": {"label": "Official visit", "hours": 30, "points": 2.00, "fog": 0.15, "reveal": 1.00, "tip": "Once per recruit, from week 4. Your biggest move. How good it is depends on how well you fit him."},
}
VISIT_WEEK = 4                   # visits open in this week of the high-school board (any round of the portal)
STALE = 0.85                     # each further week of the same action on the same recruit is worth this much of the last.  GUESS
PITCH_FLOOR = 0.15               # a pitch he does not care about still counts this much.  GUESS
OFFER_POINTS = 0.8               # interest from a market offer.  GUESS
OFFER_SLOPE = 1.6                # points per unit the scholarship offer is over or under his ask, before his own weight on money.  GUESS
NIL_SLOPE = 0.9                  # points for paying a recruit's NIL ask in full.  GUESS
PORTAL_PACE = 2.5                # a portal round is worth this many high-school weeks of hours.  GUESS

# ---- committing -----------------------------------------------------------------------------------------------------------
READY = (0.8, 2.6)               # the lead a recruit wants before he commits in week 1 (uniform across recruits), falling to 0 at signing.  GUESS
FIRST_COMMIT = 3                 # no commitments before this week.  GUESS

# ---- the AI programs' boards -------------------------------------------------------------------------------------------------
AI_TARGETS = (1.5, 3)            # targets: this many per open spot + this many.  GUESS
STAFF_EYE = 0.6                  # SD of a staff's own error on a recruit's talent, in SDs of talent.  GUESS, fitted with the levels above
AI_CHANCE = 0.45                 # how much a point of lead counts against a point (SD) of talent when a staff ranks its board.  GUESS

# ---- fog of war ----------------------------------------------------------------------------------------------------------------
FOG = {"hs": 14.0, "portal": 6.0}    # half-width of an unscouted rating range, 20-80 points.  GUESS
FOG_MIN = 2.5                    # half-width when fully scouted
FOG_POTENTIAL = 1.5              # potential is this much foggier
FOG_ERROR = 0.45                 # SD of a range's center around the truth, in half-widths (inside the range about 97% of the time)
STARS = ((5, 0.012), (4, 0.09), (3, 0.42), (2, 1.0))      # share of the class at or above each star rating.  GUESS
SERVICE_NOISE = 0.45             # SD of the recruiting service's error, in SDs of talent.  GUESS
RELIEVER_DISCOUNT = 0.5          # SDs of talent a reliever is marked down on every board: he pitches a third of a starter's innings.  GUESS
VALUE_POTENTIAL = 0.35           # how much a recruit's upside counts in his ranking against his present ability.  GUESS

# ---- offers ------------------------------------------------------------------------------------------------------------------
OFFER_STEPS = (0.0, 0.25, 0.5, 0.75, 1.0)
ASK = {"p4": (0.35, 0.65), "mid": (0.15, 0.50), "low": (0.10, 0.40)}      # his scholarship ask at a program of this tier: base + slope x his standing in the class.  GUESS
NIL_ASK_FROM = 0.80              # recruits above this standing ask for NIL money too.  GUESS
NIL_ASK_SHARE = 0.18             # the best recruit in the country asks for this share of a tier's typical collective.  GUESS
KEEP_UNSIGNED = 400              # unsigned recruits kept after signing day, for walk-ons
CLASS_MAX = 14                   # most high-school commitments a program can take (cuts follow if the roster is full)

# ---- Install 9B: recruiting depth (2026-12-25) -----------------------------------------------------------------------------
# Scouting services (fictional). Each opinion is his true standing (SDs) plus noise; `tools` is what it adds for loud velocity or
# power, `skips` what it takes off a recruit who stays away from showcases, `home` where it sees best.  GUESS, all
SERVICES = (
    {"key": "index", "name": "Diamond Index", "about": "National. Loves velocity and power, and rarely sees kids who skip showcases.", "noise": 0.40, "tools": 0.35, "skips": 0.6, "home": None},
    {"key": "roots", "name": "Grassroots Report", "about": "Goes everywhere, but is less precise.", "noise": 0.60, "tools": 0.0, "skips": 0.1, "home": None},
    {"key": "sun", "name": "Sun Belt Prospects", "about": "Knows the warm states cold. A guess anywhere else.", "noise": 0.90, "tools": 0.10, "skips": 0.4, "home": "warm", "at_home": 0.30},
    {"key": "north", "name": "Cold Front Scouting", "about": "Finds players in the North that others miss. A guess elsewhere.", "noise": 0.90, "tools": 0.0, "skips": 0.0, "home": "cold", "at_home": 0.30},
)
HERD = 0.45                      # SDs of error all the services share: they read each other.  GUESS
WARM_BELOW, COLD_ABOVE = 36.0, 39.5     # latitude of a state's center of population
SHOWCASE_P = {"warm": 0.85, "mid": 0.70, "cold": 0.50}      # share of recruits who go to showcases.  GUESS
STAFFS_READ = 0.5                # share of the services' shared error that AI staffs believe: the players everyone misses are the hidden gems.  GUESS

# Showcases: week, name, census regions, who is there, whether kids who skip the circuit come.  Fictional names.  GUESS, all
SHOWCASES = (
    (2, "Gulf Coast Arms Showcase", ("South",), "pit", False), (3, "Desert Classic", ("West",), "all", False), (4, "Northeast Open Tryout", ("Northeast",), "all", True),
    (5, "Peach State Bats Showcase", ("South",), "bat", False), (6, "Great Lakes Open Tryout", ("Midwest",), "all", True), (7, "Pacific Arms Showcase", ("West",), "pit", False),
    (8, "Plains Open Tryout", ("Midwest", "West"), "all", True), (9, "National Showcase", ("South", "West", "Midwest", "Northeast"), "all", False), (10, "Atlantic Seaboard Open Tryout", ("Northeast", "South"), "all", True),
)
SHOWCASE_HOURS, SHOWCASE_SIZE, SHOWCASE_FOG = 24, 110, 0.40       # GUESS

# The user's coaches: who watches whom, how good his eye is and what he gets wrong.  GUESS, all
COACHES = (("pitching", "Pitching coach"), ("hitting", "Hitting coach"), ("assistant", "Graduate assistant"))
COACH_EYE = {"pitching": (0.6, 1.2), "hitting": (0.6, 1.2), "assistant": (1.0, 1.6)}      # multiplies the error of his reports
BLIND = {"pit": (("stuff", 5.0, "overrates velocity"), ("control", -4.0, "is hard on wild arms"), ("movement", 4.0, "falls for a big breaking ball")),
         "bat": (("power", 5.0, "falls for raw power"), ("speed", 5.0, "overrates runners"), ("contact", -4.0, "is hard on swing-and-miss"), ("eye", -4.0, "misses patient hitters"))}
COACH_REGION_FOG = 1.4           # watching a recruit in a region he knows clears this much more of the fog
COACH_LEAVES = 0.15              # chance an assistant moves on in an offseason

# Pipelines: the states a program's players come from. Start: the real 2025 rosters by home state (B). Points for the size a GUESS
PIPE_FULL = 0.12                 # this share of a roster from one other state is a full pipeline
PIPE_POINTS = 0.45               # interest a full pipeline is worth with every recruit from that state
PIPE_CARRY = 0.75                # how much of a pipeline carries over a year; the rest is the roster's present share

# Official visits happen on weekends: what the weekend is worth to the visit (averages about 1 over a season).  GUESS, all
VISIT_ROAD, VISIT_HOME, VISIT_WON = 0.85, 1.0, 0.25          # away or idle; at home; more when the home series is won
VISITORS_MAX = 5                 # official visitors a weekend

# Second thoughts: a verbal commitment binds nobody until signing day. Target: about one in eight reopens (12.5% of early D1 commitments, PBR, C)
WAVER = 0.100                    # a week: a committed recruit has second thoughts for no reason.  Fitted to the target
WAVER_BEHIND = 0.30              # more when another school now interests him more than his own.  GUESS
DOUBT = (1.0, 4.5)               # points his school loses when it happens (uniform)
FLIP_MARGIN = 0.1                # a rival must lead by this much a week later, or he stays.  GUESS

# Next year's class: the juniors. Work on them carries over
EARLY_ACTIONS = ("message", "call", "scout")
EARLY_CARRY = 0.6                # share of the interest built early that is still there a year later.  GUESS
BLOOM = 0.92                     # correlation of a recruit's talent as a junior and as a senior: late bloomers and early peaks.  GUESS

# ---- the MLB draft and high-school signees ("current" ruleset: 20 rounds; spec Section 8) -----------------------------------
DRAFT_ROUNDS, DRAFT_TEAMS = 20, 30
HS_PICKS = 110                   # high-school players drafted a year.  GUESS (the 2025 draft less the yardstick's college picks; junior college and other picks fill the rest)
HS_DRAFT_NOISE = 0.45            # SD of the scouts' error on a high-school player, in SDs of talent.  GUESS
HS_SIGN = ((10, 0.97), (14, 0.80), (18, 0.55), (20, 0.20))      # up to this round, the share who sign (fan-compiled 2021-24 summary, spec 12.2, C)
SLOT = (4.5e6, 1.6e6, 0.9e6, 0.62e6, 0.45e6, 0.35e6, 0.27e6, 0.22e6, 0.19e6, 0.18e6, 0.15e6)      # a typical bonus by round, the last for rounds 11-20 (2025 slots, rounded, C)
DRAFT_NIL = 1.3                  # NIL worth his whole bonus cuts the chance that he signs to exp(-this).  GUESS
DRAFT_GRADE = 0.20               # a program with an A+ for Draft Development cuts it by this share, an F raises it by it.  GUESS

# ---- junior college and D2: the players Division I left behind ------------------------------------------------------------------
LOWER_JUCO, LOWER_D2 = 260, 160      # unsigned recruits who go to junior college, and players the portal left who go to D2, a year.  GUESS
LOWER_BACK = {"juco": 130, "d2": 70}     # most of them who come back into the portal a year, the best first.  GUESS
LOWER_EARNED = 0.87              # earned share of the runs in a stat line there: Division I's
LOWER_OPP = {"K": 0.12, "BB": 0.15, "HR": 0.12, "BABIP": 0.03}      # how much weaker the opposition is there, logit per rate (shown in stat lines only).  GUESS

# ---- arrivals and the roster --------------------------------------------------------------------------------------------------
WALK_ON = 0.6                    # a walk-on (an unfilled spot) is drawn this many SDs of talent below an average newcomer.  GUESS
CAMP_WALKONS = 3                 # extra walk-ons a side in the user's camp, the size of the old camp (config.phase8 CAMP_EXTRA): cuts always bind
CONVERT_COST = 5.0               # rating points of glove lost by a player moved to a position nobody is left to play.  GUESS
# Recruited rosters give their best arms and bats more of the work than drawn ones, which moved the league's strikeouts, walks and
# homers a little in whole seasons (12-year runs, reports/programs.md): the talent target is lowered by this much, logit per rate, each side
TALENT_OFFSET = {"K": -0.025, "BB": -0.028, "HR": -0.055}
POOL_CORRECTION = 0.15           # share of the league's miss of its calibrated talent level taken into the next pool. Higher values overshoot: at .7 homers and runs rose and fell in a nine-year cycle

# ---- names -------------------------------------------------------------------------------------------------------------------
FIRST = ("Aaron Adam Aidan Alex Andre Andrew Anthony Asher Austin Ben Blake Braden Brady Brandon Braxton Brayden Brett Brock Brody Bryce Caden Caleb Cam Cameron "
         "Carlos Carson Carter Chase Christian Clay Cody Cole Colin Colton Connor Cooper Corey Cruz Dalton Damian Daniel David Dawson Derek Diego Dominic Drew Dylan Easton Eli "
         "Elijah Emilio Eric Ethan Evan Felix Finn Gabe Gage Garrett Gavin George Grant Grayson Griffin Hayden Henry Hudson Hunter Ian Isaac Isaiah Ivan Jack Jackson Jacob "
         "Jaden Jake Jalen James Jared Jason Javier Jaxon Jayden Jeremiah Jesse Joaquin Joe Joel John Jonah Jordan Jose Joseph Josh Josiah Juan Julian Justin Kaden Kai Keegan "
         "Kellen Kevin Kyle Landon Leo Levi Liam Logan Lucas Luis Luke Malik Marcus Mario Mark Mason Mateo Matt Max Michael Miguel Miles Mitch Nate Nathan Nico Nick Noah Nolan "
         "Oliver Omar Oscar Owen Parker Patrick Paul Peyton Phillip Preston Quinn Rafael Reed Reid Ricardo Riley Robert Roman Rowan Ryan Ryder Sam Santiago Sawyer Scott Sean "
         "Sebastian Seth Shane Spencer Tanner Taylor Theo Thomas Timothy Trent Trevor Tristan Troy Tucker Ty Tyler Victor Vincent Walker Wes Weston Will Wyatt Xavier Zach Zane").split()
LAST = ("Abbott Acosta Adams Aguilar Alexander Allen Alvarez Anderson Andrews Armstrong Arnold Avila Bailey Baker Baldwin Banks Barnes Barrett Barton Bates Becker Bell Bennett "
        "Benson Berry Bishop Black Blair Blake Bowen Boyd Bradley Brady Brooks Brown Bryant Burke Burns Burton Butler Byrd Caldwell Campbell Cannon Cardenas Carlson Carpenter Carr "
        "Carroll Carter Castillo Castro Chandler Chapman Chavez Christensen Clark Clayton Cobb Cohen Cole Coleman Collins Contreras Cook Cooper Cortez Cox Craig Crawford Cross "
        "Cruz Cunningham Curtis Dalton Daniels Davidson Davis Dawson Day Dean Decker Delgado Diaz Dixon Dominguez Donovan Douglas Doyle Duncan Dunn Edwards Elliott Ellis Erickson "
        "Espinoza Estrada Evans Farrell Ferguson Fernandez Fields Figueroa Fisher Fitzgerald Fleming Fletcher Flores Ford Foster Fowler Fox Francis Franklin Freeman Fuller Gallagher "
        "Garcia Gardner Garrett Garza George Gibbs Gibson Gilbert Gomez Gonzalez Goodman Gordon Graham Grant Graves Gray Green Greene Griffin Gross Guerrero Gutierrez Guzman Hale Hall "
        "Hamilton Hammond Hansen Hanson Hardy Harmon Harper Harris Harrison Hart Harvey Hawkins Hayes Henderson Henry Hernandez Herrera Hicks Higgins Hill Hines Hodges Hoffman Holland "
        "Holloway Holmes Holt Hood Hopkins Horton Houston Howard Howell Hubbard Hudson Hughes Hunt Hunter Ingram Jackson Jacobs James Jenkins Jennings Jensen Jimenez Johnson Johnston "
        "Jones Jordan Joseph Juarez Keller Kelley Kelly Kennedy Kim King Klein Knight Lambert Landry Lane Larson Lawrence Lawson Lee Leonard Lewis Lindsey Little Lloyd Logan Long Lopez "
        "Lowe Lucas Luna Lynch Lyons Mack Maldonado Malone Mann Manning Marsh Marshall Martin Martinez Mason Matthews Maxwell May McBride McCarthy McCormick McCoy McDaniel McDonald "
        "McGee McKenzie McKinney McLaughlin Medina Mejia Mendez Mendoza Mercer Meyer Miles Miller Mills Mitchell Molina Montgomery Moore Morales Moran Moreno Morgan Morris Morrison "
        "Morton Moss Mueller Mullins Munoz Murphy Murray Myers Nash Navarro Neal Nelson Newman Newton Nguyen Nichols Nolan Norman Norris Norton Nunez Obrien Oliver Olson Ortega Ortiz "
        "Osborne Owens Pacheco Padilla Page Palmer Park Parker Parks Parsons Patterson Payne Pearson Pena Perez Perkins Perry Peters Peterson Phelps Phillips Pierce Pope Porter Potter "
        "Powell Powers Pratt Price Quinn Ramirez Ramos Ramsey Reed Reese Reeves Reid Reyes Reynolds Rhodes Rice Richards Richardson Riley Rios Rivera Robbins Roberts Robertson Robinson "
        "Rodgers Rodriguez Rogers Romero Rose Ross Rowe Ruiz Russell Ryan Salazar Sanchez Sanders Sandoval Santiago Santos Saunders Schmidt Schneider Schroeder Schultz Schwartz Scott "
        "Shaw Shelton Sherman Silva Simmons Simon Simpson Sims Singleton Smith Snyder Soto Sparks Spencer Stanley Steele Stephens Stevens Stevenson Stewart Stokes Stone Strickland "
        "Sullivan Sutton Swanson Tate Taylor Terry Thomas Thompson Thornton Torres Townsend Tran Trevino Tucker Turner Tyler Underwood Valdez Vargas Vasquez Vaughn Vega Velasquez Wade "
        "Wagner Walker Wallace Walsh Walters Walton Ward Warner Warren Washington Waters Watkins Watson Watts Weaver Webb Weber Webster Welch Wells West Wheeler White Whitaker Wilkins "
        "Williams Williamson Willis Wilson Wise Wolfe Wong Wood Woods Wright Yates Young Zimmerman").split()
