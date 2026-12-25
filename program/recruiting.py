"""Recruiting, first playable version (Phase 9, Install 9A, 2026-12-24): the high-school class and the transfer portal as one
market in which all 307 programs, the user's included, compete for the same players under the same rules.

A board (class Board) holds one pool of players. Every recruit has his own priorities (config.phase9 WEIGHT, his top three on
top), a home, a level of talent and a list of schools; a school's interest points with him start from its grades on what he
cares about, its distance, the playing time it can offer and how its level compares with his, and grow with the work its staff
puts in each week. A program has a weekly budget of staff hours; the same actions give the same points whoever takes them. A
recruit commits to a school that has offered once its lead is big enough for him, and the lead he asks for falls to nothing by
signing day.

The talent in the pools is the calibrated league's: a high-school recruit or junior college player is a player of a fresh draw
of the engine's league (engine.league.build_league), moved by the shift that keeps the league's average talent where it was
calibrated (League.pool_shift, engine.roster apply_recruited). Which program gets whom is decided here and nowhere else.

Outside engine/ because it reads the report cards; it draws from its own keyed streams, so games do not change with it.
"""
from __future__ import annotations

import copy
import csv
import functools
import math
from pathlib import Path

import numpy as np

from config import phase8, phase9 as c9
from config.phase2 import N_BENCH, N_MIDWEEK_SP, N_REGULARS, N_RELIEVERS, N_WEEKEND_SP

ROOT = Path(__file__).resolve().parents[1]
STREAM = 11                       # spawn-key tag of the recruiting streams, apart from every other stream
CAT = c9.CATEGORIES
PT, PROX, OMAHA, TRAD, MONEY, DRAFT = (CAT.index(k) for k in ("playing_time", "proximity", "omaha_contender", "program_tradition", "money", "draft_development"))
NAME = tuple(CAT.index(k) for k in ("brand_exposure", "facilities", "ballpark_atmosphere", "draft_development"))
BUCKETS = c9.BUCKETS
N_BATS, N_ARMS = N_REGULARS + N_BENCH, N_WEEKEND_SP + N_MIDWEEK_SP + N_RELIEVERS
FIELD = ("c", "1b", "2b", "3b", "ss", "lf", "cf", "rf")
MINE = 0                          # the user's school is column 0 of every recruit's list


def bucket(p) -> int:
    return BUCKETS.index("P" if p.side == "pit" else c9.BUCKET_OF[p.pos])


def stream(seed: int, *key) -> np.random.Generator:
    return np.random.Generator(np.random.PCG64(np.random.SeedSequence(entropy=int(seed), spawn_key=(STREAM, *[int(k) for k in key]))))


# ---- the places and the schools ----------------------------------------------------------------------------------------
@functools.lru_cache(maxsize=1)
def places() -> dict:
    """states (abbreviation), their centers of population, and the share of D1 players each one produces (2025 rosters)."""
    from program.states import ABBR
    pos = {}
    with open(ROOT / "data" / "census" / "CenPop2020_Mean_ST.txt", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if r["STNAME"] in ABBR:
                pos[ABBR[r["STNAME"]]] = (float(r["LATITUDE"]), float(r["LONGITUDE"]))
    n = {}
    with open(ROOT / "data" / "phase8_11" / "players_by_home_state_2025.csv") as f:
        for r in csv.DictReader(f):
            if r["home_state"] in pos:
                n[r["home_state"]] = int(r["total"])
    st = sorted(n)
    w = np.array([n[s] for s in st], float)
    return {"states": st, "pos": np.array([pos[s] for s in st]), "share": w / w.sum()}


@functools.lru_cache(maxsize=1)
def fixed() -> dict:
    """The schools' fixed inputs, by tid: state, place, the grade card's values (A+ 1.0 to F 0.0) and the budget percentile."""
    from config.report_cards import GRADES
    from program import money
    info = money.schools()
    rows = {int(r["tid"]): r for r in csv.DictReader((ROOT / "data" / "schools" / "schools.csv").open())}
    cards = {int(r["tid"]): r for r in csv.DictReader((ROOT / "data" / "schools" / "report_cards.csv").open())}
    n = len(rows)
    val = {g: 1.0 - i / (len(GRADES) - 1) for i, g in enumerate(GRADES)}
    g = np.zeros((n, len(CAT)), np.float32)
    for t in range(n):
        for k, name in enumerate(CAT):
            if name not in ("playing_time", "proximity"):
                g[t, k] = val.get(cards[t].get(f"{name}_grade", "C"), val["C"])
    exp = np.array([info[t]["budget_eada"] for t in range(n)])
    return {"state": [rows[t]["state"] for t in range(n)], "pos": np.array([[float(rows[t]["latitude"]), float(rows[t]["longitude"])] for t in range(n)]),
            "grades": g, "budget": np.argsort(np.argsort(exp, kind="stable"), kind="stable") / max(n - 1, 1)}


def miles(a, b) -> np.ndarray:
    """Great-circle miles between two arrays of (latitude, longitude): (n, 2) and (m, 2) -> (n, m)."""
    a, b = np.radians(np.asarray(a, float)), np.radians(np.asarray(b, float))
    s = np.sin((a[:, None, 0] - b[None, :, 0]) / 2) ** 2 + np.cos(a[:, None, 0]) * np.cos(b[None, :, 0]) * np.sin((a[:, None, 1] - b[None, :, 1]) / 2) ** 2
    return 3958.8 * 2 * np.arcsin(np.sqrt(np.clip(s, 0, 1)))


def _pct(x) -> np.ndarray:
    x = np.asarray(x, float)
    return (np.argsort(np.argsort(x, kind="stable"), kind="stable") + 0.5) / max(len(x), 1)


def reputation(league) -> np.ndarray:
    """Each program's tradition (0 to 1): its real grade to start with, moved by what it does in this dynasty."""
    if getattr(league, "reputation", None) is None:
        league.reputation = fixed()["grades"][:, TRAD].astype(float).copy()
    return league.reputation


REACH = {None: 0.0, "regional": 0.25, "super": 0.45, "omaha": 0.7}       # GUESS: what a postseason run adds to a season's standing


def season_over(league, records: dict) -> None:
    """A finished season moves every program's tradition: its win pct among all programs and how far it went."""
    rep = reputation(league)
    wp = np.array([records[t.tid]["w"] / max(records[t.tid]["w"] + records[t.tid]["l"], 1) for t in league.teams])
    year = np.clip(0.6 * _pct(wp) + np.array([REACH.get(records[t.tid].get("reach"), 0.0) for t in league.teams]), 0, 1)
    league.reputation = c9.REP_CARRY * rep + (1 - c9.REP_CARRY) * year


def school_values(league) -> tuple:
    """(grades, level): every program's grade values today (tradition and Omaha Contender move with the dynasty) and its level,
    a percentile: its present team and its lasting name."""
    g = fixed()["grades"].copy()
    rep = reputation(league)
    now = _pct([t.o + t.d for t in league.teams])
    moved = c9.NAME_FOLLOWS * (rep - g[:, TRAD])
    for k in NAME:                                                       # winning builds the rest of the name too
        g[:, k] = np.clip(g[:, k] + moved, 0, 1)
    g[:, TRAD], g[:, OMAHA] = rep, now
    name = (g[:, TRAD] + g[:, CAT.index("conference_prestige")] + g[:, CAT.index("brand_exposure")] + g[:, CAT.index("facilities")]) / 4
    z = lambda x: (x - x.mean()) / (x.std() or 1.0)
    s = z(np.array([t.o + t.d for t in league.teams], float))
    return g, _pct(c9.LEVEL_MIX * s + (1 - c9.LEVEL_MIX) * z(name) + c9.STAFF_LEVEL * staffs(league))


def staffs(league) -> np.ndarray:
    """How well each AI staff sells its program this year, a standard-normal score that carries over STAFF_CARRY a year (coaches
    come and go). The user's own is 0: his recruiting is what he does himself."""
    x = getattr(league, "staffs", None)
    return np.zeros(len(league.teams)) if x is None else x


def new_staffs(league, seed: int, year: int, me: int) -> None:
    e = stream(seed, year, 4).standard_normal(len(league.teams))
    old = getattr(league, "staffs", None)
    x = e if old is None else c9.STAFF_CARRY * old + math.sqrt(1 - c9.STAFF_CARRY ** 2) * e
    x[me] = 0.0
    league.staffs = x


# ---- a player's value -----------------------------------------------------------------------------------------------------
@functools.lru_cache(maxsize=1)
def _bat_weights() -> np.ndarray:
    """The hitting value engine.league ranks lineups by, linearized at the average batter: its slope per logit of each rate."""
    from config import phase2
    from engine.roster import _bat_value
    cfg = phase2.load()

    class P:
        pass
    out = []
    for k in range(6):
        v = []
        for s in (-0.1, 0.1):
            p = P(); p.z = np.zeros(6); p.z[k] = s
            v.append(_bat_value(cfg, p))
        out.append((v[1] - v[0]) / 0.2)
    return np.array(out)


ARM_WEIGHTS = np.array([1.0, -1.0, 0.0, -1.0, 0.0, 0.0])       # engine.league's staff rank: K - BB - HR


def raw_value(side: str, z) -> np.ndarray:
    return np.asarray(z, float) @ (_bat_weights() if side == "bat" else ARM_WEIGHTS)


def upside_z(p) -> np.ndarray:
    """His talent after his remaining seasons at his class's mean gain plus his own rate (engine.roster potential)."""
    from engine.roster import CLASSES, _class_mean
    z = np.asarray(p.z, float).copy()
    if p.year in CLASSES[:-1]:
        m = _class_mean(p.side)
        for c in CLASSES[CLASSES.index(p.year):-1]:
            z = z + m[c] + (p.dev if p.dev is not None else 0.0)
    return z


# ---- the pools ------------------------------------------------------------------------------------------------------------
def pool_shift(league) -> dict:
    """side -> the shift (logit, per rate) this league's newcomers get so its average talent holds: engine.roster learns it."""
    if getattr(league, "pool_shift", None) is None:
        from engine.roster import first_pool_shift
        league.pool_shift = first_pool_shift()
    return league.pool_shift


def _home(rng, state=None) -> tuple:
    pl = places()
    i = pl["states"].index(state) if state in pl["states"] else int(rng.choice(len(pl["states"]), p=pl["share"]))
    la, lo = pl["pos"][i] + rng.normal(0, (0.9, 1.1))
    return pl["states"][i], round(float(la), 2), round(float(lo), 2)


def new_name(rng) -> str:
    return f"{c9.FIRST[int(rng.integers(len(c9.FIRST)))]} {c9.LAST[int(rng.integers(len(c9.LAST)))]}"


def _drawn(cfg, league, rng, year_of, n_by_side) -> list:
    """Players of a fresh league as recruits: `n_by_side` of each side, at the pool's talent level, with a home and a name."""
    from engine import positions
    from engine.league import build_league
    from engine.ratings import RatingScale
    from engine.roster import _set_z, _Tools
    scale = RatingScale()
    tools = _Tools(scale)
    out, sh = [], pool_shift(league)
    left = dict(n_by_side)
    while any(v > 0 for v in left.values()):
        donor = build_league(cfg, np.random.Generator(np.random.PCG64(np.random.SeedSequence(int(rng.integers(2 ** 62))))))
        positions.shape(cfg, donor, rng)
        for side in ("bat", "pit"):
            ps = [p for p in donor.players if p.side == side]
            mid = np.mean([p.z for p in ps], axis=0)
            take = rng.permutation(len(ps))[:left[side]]
            left[side] -= len(take)
            for i in take:
                p = copy.copy(ps[int(i)])
                p.year = year_of(rng)
                p.starter = side == "pit" and p.group != "rp"
                if p.pos == "dh":
                    positions.move_to(p, "1b" if rng.random() < 0.6 else "lf")
                p.team, p.pid, p.uid, p.last_dev = -1, -1, -1, None
                p.home = _home(rng)
                p.name = new_name(rng)
                z = mid + c9.POOL_SPREAD[side] * (np.asarray(p.z, float) - mid) + sh[side]
                if p.year != "Fr":                                      # his seasons elsewhere: he arrives at his class's level
                    from engine.roster import CLASSES, _class_mean
                    m = _class_mean(side)
                    for c in CLASSES[:CLASSES.index(p.year)]:
                        z = z + m[c]
                _set_z(scale, p, z)
                for k in sorted(sh["tools"]):
                    tools.add(p, k, sh["tools"][k])
                p.ratings, p.hidden = {k: round(float(v), 3) for k, v in p.ratings.items()}, {k: float(v) for k, v in p.hidden.items()}      # plain numbers: small saves
                p.run = tuple(float(x) for x in p.run)
                p.z = np.asarray(p.z, float)
                out.append(p)
    return out


def freshman_spots(league, seed: int, year: int) -> np.ndarray:
    """Each program's high-school class size: the freshman share of the 2025 rosters by tier times the roster, the fraction by chance."""
    shares = phase8.roster()["shares"]
    rng = stream(seed, year, 1)
    x = np.array([shares[t.tier]["Fr"] * (N_BATS + N_ARMS) for t in league.teams])
    return (np.floor(x) + (rng.random(len(x)) < x - np.floor(x))).astype(int)


def _split_need(rng, spots, pool_share) -> np.ndarray:
    """Spots per position group for every program, in the pool's proportions (the fractions by chance), summing to its class."""
    need = np.zeros((len(spots), len(BUCKETS)), int)
    for s, n in enumerate(spots):
        x = n * pool_share
        need[s] = np.floor(x)
        frac = np.maximum(x - np.floor(x), 1e-6)
        for b in np.argsort(-(rng.random(len(BUCKETS)) ** (1 / frac)), kind="stable"):
            if need[s].sum() >= n:
                break
            need[s, b] += 1
    return need


def hs_board(cfg, league, seed: int, year: int, me: int, weeks: int = c9.HS_WEEKS) -> "Board":
    rng = stream(seed, year, 2)
    new_staffs(league, seed, year, me)
    spots = freshman_spots(league, seed, year)
    n = int(round(spots.sum() * c9.HS_SURPLUS))
    arms = int(round(n * N_ARMS / (N_BATS + N_ARMS)))
    ps = _drawn(cfg, league, rng, lambda r: "Fr", {"bat": n - arms, "pit": arms})
    share = np.bincount([bucket(p) for p in ps], minlength=len(BUCKETS)) / len(ps)
    return Board(cfg, league, "hs", ps, _split_need(rng, spots, share), rng, me, weeks)


def portal_board(cfg, league, seed: int, year: int, me: int, entrants: list, need: np.ndarray) -> "Board":
    """`entrants`: players leaving their programs who can still play (engine objects, untouched: the board holds copies);
    `need`: openings by program and position group after the signed class."""
    rng = stream(seed, year, 3)
    es = []
    for p in entrants:
        q = copy.copy(p)
        if getattr(q, "home", None) is None:
            t = league.teams[p.team]
            from program import money
            i = money.schools()[t.tid]
            q.home = _home(rng, i["state"] if rng.random() < i["in_state_p"] else None)
        q.starter = q.side == "pit" and (q.group != "rp" or getattr(q, "starter", False))
        if q.pos == "dh":
            from engine.positions import move_to
            move_to(q, getattr(q, "fpos", "") or "1b")
        es.append(q)
    opens = np.maximum(need, 0).sum(axis=0)
    want = np.maximum(opens * c9.PORTAL_SURPLUS, np.bincount([bucket(p) for p in es], minlength=len(BUCKETS)) + c9.JUCO_POOL * opens / max(opens.sum(), 1))
    have = np.bincount([bucket(p) for p in es], minlength=len(BUCKETS)) if es else np.zeros(len(BUCKETS))
    more = np.maximum(want - have, 0)
    drawn = _drawn(cfg, league, rng, lambda r: "So" if r.random() < c9.JUCO_CLASS["So"] else "Jr",
                   {"bat": int(math.ceil(more[:-1].sum() * 1.6)), "pit": int(math.ceil(more[-1]))}) if more.sum() else []
    got = np.zeros(len(BUCKETS))
    for p in drawn:
        b = bucket(p)
        if got[b] < more[b]:
            got[b] += 1; p.juco = True; es.append(p)
    return Board(cfg, league, "portal", es, np.maximum(need, 0).astype(int), rng, me, c9.PORTAL_ROUNDS)


# ---- the board ------------------------------------------------------------------------------------------------------------
class Board:
    """One recruiting pool and everything that has happened in it."""

    def __init__(self, cfg, league, kind: str, players: list, need: np.ndarray, rng, me: int, weeks: int):
        self.kind, self.players, self.need, self.me, self.weeks, self.week = kind, players, need.copy(), int(me), int(weeks), 0
        self.start_need = need.copy()
        n, S = len(players), len(league.teams)
        self.bucket = np.array([bucket(p) for p in players], np.int8)
        side = np.array([p.side == "pit" for p in players])
        z = np.array([p.z for p in players], float)
        up = np.array([upside_z(p) for p in players], float)
        now, later = np.zeros(n), np.zeros(n)
        self.sd = {}
        from engine.positions import mean_value
        self._at = {q: mean_value(cfg, q) for q in FIELD}
        spot = np.array([self._at.get(p.pos, 0.0) for p in players])                   # a bat is judged against his position's
        for pit, name in ((False, "bat"), (True, "pit")):
            m = side == pit
            w = _bat_weights() if name == "bat" else ARM_WEIGHTS
            a, b = z[m] @ w - spot[m], up[m] @ w - spot[m]
            self.sd[name] = (float(a.mean()), float(a.std() or 1.0))
            now[m] = (a - a.mean()) / (a.std() or 1.0)
            later[m] = (b - b.mean()) / (b.std() or 1.0)
        mix = (1 - c9.VALUE_POTENTIAL) * now + c9.VALUE_POTENTIAL * later
        mix = mix - np.array([c9.RELIEVER_DISCOUNT if p.side == "pit" and not p.starter else 0.0 for p in players])
        self.v = np.zeros(n, np.float32)
        for pit in (False, True):
            m = side == pit
            self.v[m] = (mix[m] - mix[m].mean()) / (mix[m].std() or 1.0)
        self.q = _pct(self.v).astype(np.float32)                        # his standing in the class
        seen = _pct(self.v + c9.SERVICE_NOISE * rng.standard_normal(n))  # the recruiting service's opinion
        self.rank = np.argsort(np.argsort(-seen, kind="stable"), kind="stable") + 1
        self.stars = np.array([next(s for s, share in c9.STARS if 1 - x < share + 1e-9) for x in seen], np.int8)

        # what he wants
        base = np.array([c9.WEIGHT[k] for k in CAT])
        w = np.tile(base, (n, 1))
        top = np.argsort(-(rng.random((n, len(CAT))) ** (1 / base ** 1.5)), axis=1, kind="stable")[:, :3]
        dl = self.q > c9.DRAFT_LEVEL
        for k in (MONEY, DRAFT):
            w[dl, k] *= c9.DRAFT_LEVEL_X
        for j, x in enumerate(c9.TOP_WEIGHT):
            w[np.arange(n), top[:, j]] += x
        self.top = top.astype(np.int8)
        self.w = (w / w.sum(axis=1, keepdims=True)).astype(np.float32)

        # his schools
        g, level = school_values(league)
        self.g, self.level = g.astype(np.float32), level.astype(np.float32)
        fx = fixed()
        home = np.array([p.home[1:] for p in players], float)
        dist = miles(home, fx["pos"])
        st = np.array(fx["state"])
        near = np.exp(-dist / c9.PROXIMITY_MILES)
        near = np.clip(near * (1 - c9.IN_STATE_BONUS) + c9.IN_STATE_BONUS * (np.array([p.home[0] for p in players])[:, None] == st[None, :]), 0, 1)
        pt = self._playing_time(league, now)
        u = self.w @ (0.5 + c9.GRADE_RANGE * (self.g - 0.5)).T + self.w[:, [PROX]] * near + self.w[:, [PT]] * pt
        gap = self.q[:, None] - (0.5 + c9.LEVEL_RANGE * (self.level[None, :] - 0.5))
        pen = c9.LEVEL_UP * np.maximum(gap - c9.LEVEL_FREE, 0) ** 2 + c9.LEVEL_DOWN * np.maximum(-gap - c9.LEVEL_FREE, 0) ** 2
        t0 = c9.APPEAL * u - pen + c9.LIST_NOISE * rng.standard_normal((n, S))
        if kind == "portal":                                           # nobody goes back where he left
            for i, p in enumerate(players):
                if p.team >= 0:
                    t0[i, p.team] = -99.0
        self.taste_me = (c9.APPEAL * u - c9.LEVEL_UP * np.maximum(gap - c9.LEVEL_FREE, 0) ** 2)[:, me]
        mine = t0[:, me].copy()
        t1 = t0.copy(); t1[:, me] = -np.inf
        K = c9.CANDIDATES
        idx = np.argpartition(-t1, K, axis=1)[:, :K]
        o = np.argsort(-np.take_along_axis(t1, idx, axis=1), axis=1, kind="stable")
        idx = np.take_along_axis(idx, o, axis=1)
        self.cand = np.hstack([np.full((n, 1), me), idx]).astype(np.int16)
        self.base = np.take_along_axis(t0, self.cand.astype(int), axis=1).astype(np.float32)
        # a program above his level can still take him if it wants to; he does not mind (the penalty is the AI staffs' lack of interest)
        self.base[:, MINE] = (mine + c9.LEVEL_DOWN * np.maximum(-gap[:, me] - c9.LEVEL_FREE, 0) ** 2)
        self.on_list = mine >= self.base[:, K]                           # the user's school is on his list before anyone calls
        self.u = np.take_along_axis(u, self.cand.astype(int), axis=1).astype(np.float32)
        wm = self.w / self.w.max(axis=1, keepdims=True)
        self.best = np.stack([np.maximum(np.max(wm * self.g[self.cand[:, j]], axis=1), np.maximum(
            wm[:, PROX] * near[np.arange(n), self.cand[:, j].astype(int)], wm[:, PT] * pt[np.arange(n), self.cand[:, j].astype(int)])) for j in range(K + 1)], axis=1).astype(np.float32)
        self.near_me, self.pt_me, self.miles_me = near[:, me].astype(np.float32), pt[:, me].astype(np.float32), dist[:, me].astype(np.float32)
        self.points = np.zeros((n, K + 1), np.float32)
        self.bank = np.zeros((n, K + 1), np.float32)                    # AI hours saved toward the next pitch or visit
        self.pitches = np.zeros((n, K + 1), np.int8)
        self.visited = np.zeros((n, K + 1), bool)
        self.offered = np.zeros((n, K + 1), bool)
        self.eye = (c9.STAFF_EYE * rng.standard_normal((n, K + 1))).astype(np.float32)       # each staff's own error on his talent
        self.ready = rng.uniform(*c9.READY, n).astype(np.float32)
        self.to = np.full(n, -1, np.int16)                               # committed to this program
        self.when = np.zeros(n, np.int8)
        self.closed = False

        # money: his asks, fixed for the class (config.phase9 ASK)
        tiers = [t.tier for t in league.teams]
        self.ask_of = {t: np.clip(np.round((c9.ASK[t][0] + c9.ASK[t][1] * self.q) / 0.25) * 0.25, 0, 1) for t in ("p4", "mid", "low")}
        tier_me = tiers[me]
        self.ask = self.ask_of[tier_me].astype(np.float32)
        typical = phase8.NIL_BASE
        x = np.maximum(self.q - c9.NIL_ASK_FROM, 0) / (1 - c9.NIL_ASK_FROM)
        self.nil_ask = (np.round(c9.NIL_ASK_SHARE * x ** 2 * typical["p4" if tier_me == "p4" else tier_me] / 1000) * 1000).astype(np.float32)

        # the user's side: what he has learned and what he has ordered
        self.known = np.zeros((n, 3), bool)
        self.clear = np.zeros(n, np.float32)                              # share of the fog cleared
        self.err_now, self.err_pot = rng.standard_normal((n, 8)).astype(np.float32), rng.standard_normal((n, 8)).astype(np.float32)
        self.plan: dict = {}                                              # recruit -> {"acts": [...], "pitch": category}
        self.offers: dict = {}                                            # recruit -> {"sch", "nil"}
        self.passed: set = set()                                          # recruits the user told his staff to leave alone
        self.done_acts: dict = {}                                         # (recruit, action) -> times
        self.log: list = []
        self.assist = True                                                # the staff works the user's unspent hours the way every AI staff works its own
        self.budget = None                                                # {"sch", "nil"} for his offers; None: no limit
        self.visit_week = 1 if kind == "portal" else min(c9.VISIT_WEEK, max(1, int(weeks) // 3))
        self.seed = int(rng.integers(2 ** 62))

    def _playing_time(self, league, now) -> np.ndarray:
        """(recruit, school) -> 0 to 1: how he compares with the best player who should be back at his position."""
        S = len(league.teams)
        inc = np.full((S, len(FIELD) + 1), -np.inf)
        for t in league.teams:
            for p in t.batters:
                if p.year in ("Fr", "So") and p.pos in FIELD:
                    j = FIELD.index(p.pos)
                    inc[t.tid, j] = max(inc[t.tid, j], (raw_value("bat", p.z) - self._at[p.pos] - self.sd["bat"][0]) / self.sd["bat"][1])
            arms = sorted(((raw_value("pit", p.z) - self.sd["pit"][0]) / self.sd["pit"][1] for p in t.weekend_sp + t.midweek_sp + t.relievers if p.year in ("Fr", "So")), reverse=True)
            inc[t.tid, -1] = np.mean(arms[:5]) if arms else -1.0
        j = np.array([len(FIELD) if p.side == "pit" else FIELD.index(p.pos) for p in self.players])
        d = now[:, None] - np.maximum(inc[:, j].T, -2.0)
        return 1 / (1 + np.exp(-1.2 * d))

    # ---- interest ----------------------------------------------------------------------------------------------------------
    def total(self) -> np.ndarray:
        return self.base + self.points + c9.OFFER_POINTS * self.offered

    def _open(self) -> np.ndarray:
        """(recruit, column): that program still has room for him."""
        o = self.need[self.cand.astype(int), self.bucket[:, None].astype(int)] > 0
        o[:, MINE] = self.signed_mine() < c9.CLASS_MAX
        return o

    def mine(self) -> list:
        return [int(i) for i in np.nonzero(self.to == self.me)[0]]

    def signed_mine(self) -> int:
        return int((self.to == self.me).sum())

    def in_it(self) -> np.ndarray:
        """The user's school is in the running: he has offered, or worked him."""
        return self.offered[:, MINE] | (self.points[:, MINE] > 0)

    # ---- one week ------------------------------------------------------------------------------------------------------------
    def step(self) -> list:
        """One week: every staff works its board, then recruits decide. Returns the week's events for the user."""
        if self.closed:
            return []
        self.week += 1
        rng = np.random.Generator(np.random.PCG64(np.random.SeedSequence(entropy=self.seed, spawn_key=(self.week,))))
        free = self.to < 0
        t, open_ = self.total(), self._open()
        events = []
        self._ai_week(rng, free, t, open_)                                 # before the user's own week: his leftover hours are his staff's
        events += self._my_week(rng)
        events += self._decide(rng)
        self.log += events
        if self.week >= self.weeks:
            self.close(rng)
        return events

    def _hours(self) -> np.ndarray:
        h = c9.HOURS[0] + c9.HOURS[1] * fixed()["budget"]
        return h * (c9.PORTAL_PACE if self.kind == "portal" else 1.0)

    def my_hours(self) -> int:
        return int(round(self._hours()[self.me]))

    def _ai_week(self, rng, free, t, open_) -> None:
        n, K = t.shape
        ok = open_ & free[:, None]
        # his staff has what an AI staff has: the recruits who list his school, at the positions with room
        ok[:, MINE] &= self.assist & self.on_list & (self.need[self.me, self.bucket.astype(int)] > 0)
        ok[[i for i in self.plan], MINE] = False                           # the user's own targets are his
        ok[[i for i in self.passed], MINE] = False
        rest = np.where(self._counts(), t, -np.inf)
        s = np.sort(rest, axis=1)
        best, second = s[:, -1][:, None], s[:, -2][:, None]
        other = np.where(rest >= best, second, best)
        lead = np.clip(t - np.where(np.isfinite(other), other, t), -4, 2)
        score = self.v[:, None] + self.eye + c9.AI_CHANCE * lead
        r, j = np.nonzero(ok)
        if not len(r):
            return
        sch, b = self.cand[r, j].astype(int), self.bucket[r].astype(int)
        key = sch * len(BUCKETS) + b
        o = np.lexsort((-score[r, j], key))
        k = key[o]
        first = np.r_[True, k[1:] != k[:-1]]
        pos = np.arange(len(o)) - np.maximum.accumulate(np.where(first, np.arange(len(o)), 0))
        m = np.ceil(c9.AI_TARGETS[0] * self.need[sch[o], b[o]]) + c9.AI_TARGETS[1] / 2
        take = o[pos < m]
        r, j, sch = r[take], j[take], sch[take]
        self.offered[r, j] = True
        count = np.bincount(sch, minlength=len(self.level))
        hrs = self._hours()
        hrs[self.me] = max(hrs[self.me] - self.used_hours(), 0)
        h = np.minimum(hrs[sch] / count[sch], c9.RECRUIT_CAP * (c9.PORTAL_PACE if self.kind == "portal" else 1.0))
        self.bank[r, j] += h
        self._spend(r, j)

    def _spend(self, r, j) -> None:
        """The hours a staff has put into a recruit buy the same visits and pitches the user's do."""
        A = c9.ACTIONS
        if self.week >= self.visit_week:
            v = ~self.visited[r, j] & (self.bank[r, j] >= A["visit"]["hours"])
            rr, jj = r[v], j[v]
            self.points[rr, jj] += A["visit"]["points"] * self.u[rr, jj]
            self.visited[rr, jj] = True
            self.bank[rr, jj] -= A["visit"]["hours"]
            wait = ~self.visited[r, j]                                    # saving for the visit
        else:
            wait = np.zeros(len(r), bool)
        for _ in range(4):
            p = ~wait & (self.bank[r, j] >= A["pitch"]["hours"])
            if not p.any():
                break
            rr, jj = r[p], j[p]
            self.points[rr, jj] += A["pitch"]["points"] * np.maximum(self.best[rr, jj], c9.PITCH_FLOOR) * c9.STALE ** self.pitches[rr, jj]
            self.pitches[rr, jj] += 1
            self.bank[rr, jj] -= A["pitch"]["hours"]

    def _counts(self) -> np.ndarray:
        """The schools a recruit is really weighing: his list, and the user's once it is in the running."""
        c = np.ones(self.base.shape, bool)
        c[:, MINE] = self.in_it()
        return c

    # ---- the user's week ---------------------------------------------------------------------------------------------------------
    def fit(self, i: int, cat: str) -> float:
        """0 to 1: how well a pitch of this category lands with him from the user's school."""
        k = CAT.index(cat)
        g = float(self.near_me[i]) if k == PROX else float(self.pt_me[i]) if k == PT else float(self.g[self.me, k])
        return float(self.w[i, k] / self.w[i].max()) * g

    def act_points(self, i: int, act: str, pitch: str | None = None) -> float:
        a = c9.ACTIONS[act]
        done = self.done_acts.get((i, act), 0)
        if act == "visit":
            return a["points"] * float(self.u[i, MINE])
        if act == "pitch":
            return a["points"] * max(self.fit(i, pitch or CAT[0]), c9.PITCH_FLOOR) * c9.STALE ** done
        return a["points"] * c9.STALE ** done

    def _my_week(self, rng) -> list:
        ev = []
        for i in sorted(self.plan):
            pl = self.plan[i]
            if self.to[i] >= 0:
                continue
            for act in list(pl["acts"]):
                got = self.act_points(i, act, pl.get("pitch"))
                self.points[i, MINE] += got
                self.clear[i] = 1 - (1 - self.clear[i]) * (1 - c9.ACTIONS[act]["fog"])
                self.done_acts[(i, act)] = self.done_acts.get((i, act), 0) + 1
                hid = [k for k in range(3) if not self.known[i, k]]
                if hid and rng.random() < c9.ACTIONS[act]["reveal"]:
                    for k in (hid if act == "visit" else hid[:1]):
                        self.known[i, k] = True
                        ev.append({"type": "learned", "i": i, "cat": CAT[self.top[i, k]]})
                if act == "visit":
                    self.visited[i, MINE] = True
                    pl["acts"].remove("visit")
                    ev.append({"type": "visit", "i": i, "points": round(got, 2)})
        self.plan = {i: p for i, p in self.plan.items() if p["acts"]}
        return ev

    def used_hours(self) -> int:
        return sum(c9.ACTIONS[a]["hours"] for i, p in self.plan.items() if self.to[i] < 0 for a in p["acts"])

    def order(self, i: int, acts, pitch: str | None = None) -> None:
        """Set the user's weekly work on a recruit. Raises ValueError when it is not allowed or over the hours."""
        self._check(i)
        acts = list(dict.fromkeys(acts))
        if any(a not in c9.ACTIONS for a in acts):
            raise ValueError("no such action")
        if self.to[i] >= 0:
            raise ValueError("he has committed")
        if "visit" in acts:
            if self.visited[i, MINE]:
                raise ValueError("he has already visited")
            if self.week + 1 < self.visit_week:
                raise ValueError(f"visits open in week {self.visit_week}")
        if "pitch" in acts and pitch not in CAT:
            raise ValueError("choose what to pitch")
        cap = c9.RECRUIT_CAP * (c9.PORTAL_PACE if self.kind == "portal" else 1.0)
        if sum(c9.ACTIONS[a]["hours"] for a in acts) > cap:
            raise ValueError(f"at most {cap:.0f} hours a week on one recruit")
        old = self.plan.get(i)
        if not acts:
            self.plan.pop(i, None)
            return
        if old is None and len(self.plan) >= c9.MAX_TARGETS:
            raise ValueError(f"at most {c9.MAX_TARGETS} recruits at a time")
        self.plan[i] = {"acts": acts, "pitch": pitch}
        if self.used_hours() > self.my_hours():
            if old is None:
                del self.plan[i]
            else:
                self.plan[i] = old
            raise ValueError(f"over your {self.my_hours()} hours for the week")

    def _check(self, i: int) -> None:
        if not 0 <= int(i) < len(self.players):
            raise ValueError("no such recruit")
        if self.closed:
            raise ValueError("this class has signed")

    def offer_points(self, i: int, sch: float, nil: float) -> float:
        """Interest from an offer beyond the standard one: above or below his asks, more for a recruit who cares about money."""
        care = 0.6 + 3.0 * float(self.w[i, MONEY])
        x = c9.OFFER_SLOPE * care * (sch - float(self.ask[i]))
        if self.nil_ask[i] > 0:
            x += c9.NIL_SLOPE * care * (min(nil / float(self.nil_ask[i]), 1.5) - 1.0)
        elif nil > 0:
            x += 0.15
        return float(np.clip(x, -2.5, 1.5))

    def offer(self, i: int, sch: float, nil: float = 0.0) -> None:
        self._check(i)
        if self.to[i] >= 0:
            raise ValueError("he has committed")
        if sch not in c9.OFFER_STEPS or nil < 0:
            raise ValueError("offer 0, 25, 50, 75 or 100% of a scholarship")
        old = self.offers.get(i, {"sch": 0.0, "nil": 0.0})
        if self.budget is not None:
            sch0, nil0 = self.promised()
            if sch > old["sch"] and sch0 - old["sch"] + sch > self.budget["sch"] + 1e-6:
                raise ValueError(f"that is over your scholarship budget ({max(self.budget['sch'] - sch0 + old['sch'], 0):.2f} left)")
            if nil > old["nil"] and nil0 - old["nil"] + nil > self.budget["nil"] + 1:
                raise ValueError(f"that is over the collective's budget (${max(self.budget['nil'] - nil0 + old['nil'], 0):,.0f} left)")
        self.withdraw(i)
        self.passed.discard(i)
        self.offers[i] = {"sch": float(sch), "nil": float(nil), "pts": self.offer_points(i, sch, nil)}
        self.points[i, MINE] += self.offers[i]["pts"]
        self.offered[i, MINE] = True

    def promised(self) -> tuple:
        """(scholarships, NIL) in the user's offers, open and accepted."""
        return sum(o["sch"] for o in self.offers.values()), sum(o["nil"] for o in self.offers.values())

    def drop(self, i: int) -> None:
        """Stop recruiting him: no work, no offer, and the staff leaves him alone."""
        self._check(i)
        if self.to[i] >= 0:
            raise ValueError("he has committed")
        self.plan.pop(i, None)
        self.withdraw(i)
        self.offered[i, MINE] = False
        self.passed.add(int(i))

    def withdraw(self, i: int) -> None:
        old = self.offers.pop(int(i), None)
        if old:
            self.points[i, MINE] -= old["pts"]
            self.offered[i, MINE] = False

    # ---- decisions --------------------------------------------------------------------------------------------------------------
    def _decide(self, rng) -> list:
        n, K = self.base.shape
        t = np.where(self._counts() & self._open(), self.total(), -np.inf)
        s = np.sort(t, axis=1)
        lead = np.where(np.isfinite(s[:, -2]), s[:, -1] - np.where(np.isfinite(s[:, -2]), s[:, -2], 0), 9.0)
        j = np.argmax(t, axis=1)
        ask = self.ready * (1 - self.week / self.weeks)
        start = c9.FIRST_COMMIT if self.kind == "hs" else 1
        go = (self.to < 0) & np.isfinite(s[:, -1]) & self.offered[np.arange(n), j] & (lead >= ask) & (self.week >= start)
        ev = []
        for i in sorted(np.nonzero(go)[0], key=lambda i: (-self.v[i], i)):       # the best first, while there is room
            s_ = int(self.cand[i, j[i]])
            if s_ == self.me and i in self.offers:
                if self.signed_mine() >= c9.CLASS_MAX:
                    continue
            elif self.need[s_, self.bucket[i]] <= 0:
                continue
            self._commit(int(i), s_)
            if s_ == self.me:
                ev.append({"type": "commit", "i": int(i)})
            elif i in self.plan or i in self.offers:
                ev.append({"type": "lost", "i": int(i), "to": s_})
        return ev

    def _commit(self, i: int, tid: int) -> None:
        self.to[i], self.when[i] = tid, self.week
        self.need[tid, self.bucket[i]] -= 1
        if tid != self.me:
            self.withdraw(i)
            self.passed.discard(i)
        self.plan.pop(i, None)

    def close(self, rng=None) -> None:
        """Signing day: the programs with room left take the best players still available who would come."""
        if self.closed:
            return
        t = self.total()
        for i in np.argsort(-self.v, kind="stable"):
            if self.to[i] >= 0:
                continue
            b = self.bucket[i]
            for j in np.argsort(-t[i], kind="stable"):
                s_ = int(self.cand[i, j])
                if s_ == self.me and (i in self.offers or not self.assist or int(i) in self.passed):
                    if i in self.offers and self.signed_mine() < c9.CLASS_MAX:
                        self._commit(int(i), s_)
                        break
                    continue
                if self.need[s_, b] > 0:
                    self._commit(int(i), s_)
                    break
        by_level = np.argsort(-self.level, kind="stable")
        for b in range(len(BUCKETS)):
            left = [int(i) for i in np.argsort(-self.v, kind="stable") if self.to[i] < 0 and self.bucket[i] == b]
            for s_ in by_level:
                if s_ == self.me and not self.assist:
                    continue
                while self.need[s_, b] > 0 and left:
                    self._commit(left.pop(0), int(s_))
        self.closed = True
        self.plan = {}
        spare = [int(i) for i in np.nonzero(self.to < 0)[0] if self.players[i].uid < 0]
        for i in spare[c9.KEEP_UNSIGNED:]:                                # the unsigned players nobody will need again (saves stay small)
            self.players[i] = None

    def signees(self) -> dict:
        """tid -> the players who signed (copies kept by the board), in uid-free pool order."""
        out = {}
        for i, s_ in enumerate(self.to):
            if s_ >= 0:
                out.setdefault(int(s_), []).append(self.players[i])
        return out


# ---- the offseason --------------------------------------------------------------------------------------------------------
PORTAL_REASONS = ("Playing time", "Transfer")


def entrants(league, plan: dict, kept=()) -> list:
    """The players who leave their programs with seasons left and without a pro contract: the transfer portal."""
    return [p for p in league.players if not plan[p.pid]["stays"] and p.pid not in kept and p.year not in ("Sr", "5th") and plan[p.pid]["reason"] in PORTAL_REASONS]


def openings(league, plan: dict, signed: dict, kept=()) -> np.ndarray:
    """(program, position group): roster spots left after the leavers go and the signed class arrives."""
    P = BUCKETS.index("P")
    have = np.zeros((len(league.teams), len(BUCKETS)), int)
    for p in league.players:
        if p.year != "5th" and (plan[p.pid]["stays"] or p.pid in kept):
            b = BUCKETS.index(c9.BUCKET_OF[getattr(p, "fpos", "") or "dh"]) if p.pos == "dh" else bucket(p)
            have[p.team, b] += 1
    for tid, ps in signed.items():
        for p in ps:
            have[tid, bucket(p)] += 1
    want = np.array([c9.ROSTER_PLAN.get(b, N_ARMS) for b in BUCKETS])
    need = np.maximum(want - have, 0)
    for row, got in zip(need, have):                                     # a surplus at one position leaves less room at another
        room = max(N_BATS - int(got[:P].sum()), 0)
        while row[:P].sum() > room:
            full = np.where(row[:P] > 0, (got + row)[:P] / want[:P], -1.0)
            row[int(np.argmax(full))] -= 1
    return need


def run_offseason(cfg, league, plan: dict, hs: Board, portal: Board, rng, kept=(), hold=()) -> dict:
    """Both boards are closed: everyone arrives (engine.roster apply_recruited)."""
    from engine import roster
    came = {}
    for b in (hs, portal):
        for tid, ps in b.signees().items():
            came.setdefault(tid, []).extend(ps)
    walk = sorted((p for b in (hs, portal) for i, p in enumerate(b.players) if p is not None and b.to[i] < 0 and p.uid < 0), key=lambda p: -float(raw_value(p.side, p.z)))
    return roster.apply_recruited(cfg, league, plan, came, walk, rng, kept=kept, hold=hold, c9=c9)
