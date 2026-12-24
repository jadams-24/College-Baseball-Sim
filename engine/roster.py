"""Phase 8: class years on the five-year clock and the year-to-year turnover of rosters (the container).

Plan: plans/phase8_plan_2026-11-26.md. Numbers: config.phase8.roster() (the Phase 8-11 yardstick).

Class years. Every player has a year on the NCAA's five-year clock (Fr, So, Jr, Sr, 5th: five years to play five
seasons, no redshirts, from 8/1/26). The first season's classes are drawn per player from the 2025 class shares of
his team's tier, from their own stream: a label, read by no game.

Turnover (advance_year = plan_offseason + apply_offseason). After a season each player returns to his program
with the real rate of his class, role and playing time (config.phase8.retention: a freshman who played returns far
more often than one who did not, the most-used juniors leave most, the fifth year never returns: the clock) and
moves up a class; the others leave. The plan (who leaves, each player's stay rate, a display reason) is drawn first
and applied second, so a coach can see the Players Leaving list and persuade some to stay in between (`kept`).
Each leaver is replaced by a newcomer in the same roster slot (the leaver's pid, his role group and, for the nine
regulars, his position), whose class is drawn from the mix that brings the tier's class shares back to the rosters'
(freshmen, and transfers in the later classes).

A newcomer is the player a fresh draw of the league (the same talent model, another seed: the "donor" league) put in
that slot, moved from the donor team's level to this team's: z = donor z - donor team offsets + this team's offsets,
his ratings read again from z. So each season's league is a draw from the calibrated talent model around the same
tiers: the talent and team-strength distributions cannot drift, which is the Phase 8 gate (every Phase 1-7 row
over 20+ years of turnover).

Development (2026-11-27): a returner's talent changes by his class's mean gain, his own rate and noise; newcomers
arrive lower so each group's league mean holds; a bench batter can take a regular's job (PHASE8_NOTES).

Programs that move (2026-12-22, move_programs): each offseason every team's own part of its strength keeps a lasting
part and redraws most of its form, last season's results counting; returners make up part of the gap to the new level and the newcomers the rest. The spread of team
strength stays the calibrated one; who sits where changes.

Not here yet (plans/phase8_retention_2026-11-26.md): the draft's
own sign-or-return decision and the portal's destinations (a leaver is gone), money, dealbreakers, rosters deeper than
the players who appear, cuts, and where newcomers come from (Phase 9).
"""
from __future__ import annotations

import copy

import numpy as np

from config import phase8
from config.phase2 import N_REGULARS, RATES
from engine.matchup import matchup_probs
from config.phase4 import DISPLAY_MAX, DISPLAY_MIN, POINTS_PER_SD
from config.phase8 import ONE_HALF
from engine.ratings import RatingScale

CLASSES = phase8.CLASSES
_KEEP_RATINGS = ("speed", "glove", "arm", "stamina", "hold")      # ratings that are not read from z


def _pick(rng, dist: dict) -> str:
    keys = list(dist)
    return keys[int(rng.choice(len(keys), p=np.array([dist[k] for k in keys])))]


def draw_classes(league, rng) -> None:
    """The first season's class years: per player, from his tier's class shares; uid = pid."""
    shares = phase8.roster()["shares"]
    for p in league.players:
        p.year = _pick(rng, shares[league.teams[p.team].tier])
        p.uid = p.pid
    league.next_uid = len(league.players)


def _dev_sd(scale, side: str, kind: str) -> np.ndarray:
    """SD per rate (logit) of the individual part of development: DEV_SD_POINTS rating points, on the developed rates."""
    role = "batter" if side == "bat" else "pitcher"
    return np.array([phase8.DEV_SD_POINTS[kind] / POINTS_PER_SD * scale.ms(side, r)[1] if r in phase8.DEV_RATES[role] else 0.0 for r in RATES])


def draw_potential(league, rng) -> None:
    """Each player's own yearly gain beyond his class's (Player.dev), fixed for his career."""
    scale = RatingScale()
    sd = {side: _dev_sd(scale, side, "potential") for side in ("bat", "pit")}
    for p in league.players:
        p.dev = sd[p.side] * rng.standard_normal(len(RATES))
    for p in league.players:                    # after every rate draw: adding a tool moves no rate potential
        p.dev_tools = {k: phase8.DEV_SD_POINTS["potential"] * phase8.DEV_TOOL_SPREAD[k] * float(rng.standard_normal()) for k in sorted(phase8.DEV_TOOLS) if k in p.ratings}


class _Tools:
    """Speed, Glove, Arm and Stamina as the engine reads them: a change of rating points moves the rating and the
    value behind it by engine.league's own linear maps (Speed: the shared part of the three base-running
    components; Glove: error log-odds at his position; Arm: the outfield or catcher arm; Stamina: the leash)."""
    def __init__(self, scale):
        from config import phase6
        from engine.league import speed_loadings
        self.scale = scale
        self.fl6 = phase6.load().get("fielding6") if phase6.on("fielding") else None
        if self.fl6:
            sp, lam = self.fl6["speed"], speed_loadings(self.fl6)
            self.run = tuple(sp[k].get("sd_logit_within_tier", sp[k]["sd_logit"]) * lam[k] for k in ("attempt", "success", "extra_base"))

    def add(self, p, tool: str, pts: float) -> float:
        """Move one tool by pts rating points (inside 20 to 80); returns the points applied."""
        if tool not in p.ratings or (tool != "stamina" and not self.fl6):
            return 0.0
        new = float(min(float(DISPLAY_MAX), max(float(DISPLAY_MIN), p.ratings[tool] + pts)))
        d = new - float(p.ratings[tool])
        p.ratings[tool] = new
        if tool == "stamina":
            p.log_theta = self.scale.log_theta(p.group, new)
        elif tool == "speed":
            p.run = tuple(r + s * d / POINTS_PER_SD for r, s in zip(p.run, self.run))
        elif tool == "glove":
            sd = self.fl6["error"]["by_position"].get(p.pos, {}).get("sd_logit", 0.0)
            p.err = p.err - (sd if sd == sd else 0.0) * d / POINTS_PER_SD
        elif tool == "arm":
            p.arm = p.arm + (self.fl6["arm_c"] if p.pos == "c" else self.fl6["arm_of"])["sd_logit"] * d / POINTS_PER_SD
        return d


def _class_mean(side: str) -> dict:
    m = phase8.development()["mean"]["batter" if side == "bat" else "pitcher"]
    return {c: np.array([m[c][r] for r in RATES]) for c in CLASSES[:-1]}


def _set_z(scale, p, z) -> None:
    ratings, hidden = scale.split(p.side, np.asarray(z, float))
    p.ratings = dict({k: v for k, v in p.ratings.items() if k in _KEEP_RATINGS}, **ratings)
    p.hidden = hidden
    p.z = scale.compose(p.side, ratings, hidden)


def potential(p, scale=None) -> dict:
    """His ratings after his remaining seasons at his class's mean gains plus his own rate (no noise): the
    developed ratings (the rates' and the tools'). A fifth-year's potential is his current ratings."""
    scale = scale or RatingScale()
    z = np.asarray(p.z, float).copy()
    if p.year in CLASSES[:-1]:
        mean = _class_mean(p.side)
        own = p.dev if getattr(p, "dev", None) is not None else 0.0
        for c in CLASSES[CLASSES.index(p.year):-1]:
            z = z + mean[c] + own
    out = scale.split(p.side, z)[0]
    own_t = getattr(p, "dev_tools", None) or {}
    for k in sorted(phase8.DEV_TOOLS):
        if k in p.ratings:
            left = CLASSES[CLASSES.index(p.year):-1] if p.year in CLASSES[:-1] else ()
            out[k] = float(min(float(DISPLAY_MAX), max(float(DISPLAY_MIN), p.ratings[k] + sum(phase8.DEV_TOOLS[k][c] + own_t.get(k, 0.0) for c in left))))
    return out


def class_shares(league) -> dict:
    """Class shares by tier (the gate row against the 2025 rosters)."""
    out = {}
    for tier in ("p4", "mid", "low"):
        ys = [p.year for p in league.players if league.teams[p.team].tier == tier]
        out[tier] = {c: ys.count(c) / max(len(ys), 1) for c in CLASSES}
    return out


def _bat_value(cfg, p) -> float:
    """Expected on-base plus slugging against a league-average pitcher (engine.league's lineup rank)."""
    pr = matchup_probs(cfg, p.z, np.zeros(6), {r: 0.0 for r in RATES})
    ob = pr["BB"] + pr["HBP"] + pr["1B"] + pr["2B"] + pr["3B"] + pr["HR"]
    return ob + (pr["1B"] + 2 * pr["2B"] + 3 * pr["3B"] + 4 * pr["HR"])


def _rank_team(cfg, t, rng) -> None:
    """A team's orders after its roster changed, by engine.league's rules: batters' batting order by hitting value
    within regulars and bench, their start rank by rho x standardized hitting value + noise (Phase 6), and each
    pitching group by K - BB - HR."""
    from config import phase6
    pt_rho = phase6.load().get("subs6", {}).get("bench_pick_weight", {}).get("playing_time_rho", {}).get("value") if phase6.on("subs") else None
    regs = [p for p in t.batters if p.group == "regular"]
    bench = [p for p in t.batters if p.group == "bench"]
    for grp, base in ((regs, 0), (bench, N_REGULARS)):
        v = np.array([_bat_value(cfg, p) for p in grp])
        for k, i in enumerate(np.argsort(-v)):
            grp[i].bat_order = base + k
        key = v
        if pt_rho is not None:
            z = (v - v.mean()) / (v.std() if v.std() > 0 else 1.0)
            key = pt_rho * z + np.sqrt(1 - pt_rho ** 2) * rng.standard_normal(len(v))
        for k, i in enumerate(np.argsort(-key)):
            grp[i].order = base + k
    t.batters = sorted(regs + bench, key=lambda p: p.order)
    quality = lambda p: p.z[0] - p.z[1] - p.z[3]
    for name in ("weekend_sp", "midweek_sp", "relievers"):
        lst = sorted(getattr(t, name), key=quality, reverse=True)
        for k, p in enumerate(lst):
            p.order = k
        setattr(t, name, lst)


def _team_effect(cfg, league) -> None:
    """Every team's own part of (o, d) and its split into a lasting part and a form, once per league. A league saved
    before teams kept their effect (Team.fx) gets it back as its totals less its tier's mean and its conference's mean."""
    for t in league.teams:
        if t.fx is None:
            mean = lambda q: np.array([q.o_total, q.d_total]) - np.array(cfg.team_draw[q.tier]["mean"])
            _, tids, _, independents = league.conferences[t.conference]
            t.fx = mean(t) - (np.zeros(2) if independents else np.mean([mean(league.teams[i]) for i in tids], axis=0))


def _sqrt_cov(cov) -> np.ndarray:
    v, q = np.linalg.eigh(np.array(cov))
    return q @ np.diag(np.sqrt(np.clip(v, 0.0, None))) @ q.T


def _results_z(league, records) -> np.ndarray:
    """Each team's win pct against what its strength o + d predicts, a z-score within its tier (0 with no records)."""
    z = np.zeros(len(league.teams))
    if not records:
        return z
    for tier in sorted({t.tier for t in league.teams}):
        ts = [t for t in league.teams if t.tier == tier and sum(records.get(t.tid, {}).get(k, 0) for k in ("w", "l"))]
        if len(ts) <= 2:
            continue
        x = np.array([t.o + t.d for t in ts], float)
        y = np.array([records[t.tid]["w"] / (records[t.tid]["w"] + records[t.tid]["l"]) for t in ts], float)
        slope, icpt = np.polyfit(x, y, 1)
        e = y - (slope * x + icpt)
        if e.std() > 0:
            for t, v in zip(ts, e / e.std()):
                z[t.tid] = v
    return z


def move_programs(cfg, league, rng, records=None) -> dict:
    """Move every program's level by one year, in place (config.phase8, programs that move): new effect = lasting part +
    PROGRAM_CARRY x form + a fresh draw, the draw leaning toward a better team by last season's results (`records`: tid ->
    {"w", "l"}). The change goes into (o, d), the batters' and pitchers' offsets and the team's error rate as
    engine.league builds them; each tier keeps its mean. Returns tid -> the change of o + d."""
    from config import phase6
    first = any(t.prog is None for t in league.teams)
    _team_effect(cfg, league)
    v_bat, v_pit = np.array(cfg.v_bat), np.array(cfg.v_pit)
    fl6 = phase6.load().get("fielding6") if phase6.on("fielding") else None
    phi = phase6.load().get("fielding_scale", {}).get("phi_engine") if fl6 else None
    last, carry, res = phase8.PROGRAM_LASTING, phase8.PROGRAM_CARRY, phase8.PROGRAM_RESULTS
    root = {tier: _sqrt_cov(d["team_cov"]) for tier, d in cfg.team_draw.items()}
    won = _results_z(league, records)
    form = {}
    for t in league.teams:
        split, draw = rng.standard_normal(2), rng.standard_normal(2)
        r = root[t.tier]
        if first:                                            # the conditional split of a drawn effect: both parts keep their variances
            base = last * t.fx + np.sqrt(last * (1 - last)) * (r @ split)
            t.prog = {"base": base, "form": t.fx - base}
        q = r @ np.ones(2)
        q = q / np.linalg.norm(q)                            # the direction of a better team (o + d) in the draw's own units
        if records:
            along = float(q @ draw)
            draw = draw + (res * won[t.tid] + np.sqrt(1 - res * res) * along - along) * q
        form[t.tid] = carry * t.prog["form"] + np.sqrt((1 - carry * carry) * (1 - last)) * (r @ draw)
    out = {}
    for tier in sorted(root):                                # who sits where changes, not the tier's level
        ts = [t for t in league.teams if t.tier == tier]
        shift = np.mean([t.prog["form"] - form[t.tid] for t in ts], axis=0)
        for t in ts:
            f = form[t.tid] + shift
            do, dd = (float(x) for x in f - t.prog["form"])
            g = lambda m, x: m[0] * x + m[1] * x ** 2        # engine.league's strength map
            t.tb = t.tb + (g(cfg.map_o, t.o + do) - g(cfg.map_o, t.o)) * v_bat
            tp = t.tp - (g(cfg.map_d, t.d + dd) - g(cfg.map_d, t.d)) * v_pit
            if fl6:                                          # a better run prevention also makes fewer errors: the staff gets the rest
                de = fl6["team_error"]["slope_d"] * dd
                t.err_team += de
                if phi:
                    tp = tp - phi * de * v_pit
            t.tp = tp
            t.o, t.d = t.o + do, t.d + dd
            t.o_total, t.d_total, t.s_total = t.o_total + do, t.d_total + dd, t.s_total + do + dd
            t.prog = {"base": t.prog["base"], "form": f}
            t.fx = t.prog["base"] + f
            out[t.tid] = do + dd
    return out


def _arrival_level(t, going) -> dict:
    """side -> the team offset this offseason's newcomers arrive on: beyond the team's new level by what the returners,
    who carry part of the levels they came on, leave to make up (weights config.phase8.GROUP_WEIGHT)."""
    out = {}
    for side, ps, level in (("bat", t.batters, t.tb), ("pit", t.weekend_sp + t.midweek_sp + t.relievers, t.tp)):
        w = lambda p: phase8.GROUP_WEIGHT[p.group]
        back = [p for p in ps if p.pid not in going]
        w_new, w_back = sum(w(p) for p in ps if p.pid in going), sum(w(p) for p in back)
        if not back or not w_new:
            out[side] = level
            continue
        mean = sum(w(p) * np.asarray(p.lvl, float) for p in back) / w_back
        out[side] = level + min(w_back / w_new, phase8.PROGRAM_CATCH_UP_MAX) * (level - mean)
    return out


def _promote_arm(t, scale) -> None:
    """A returning reliever clearly better than the team's last returning weekend starter takes his job (one move a year,
    the AI staff's; config.phase8.ARM_MARGIN). Both keep their Stamina ratings in their new roles."""
    sp = [p for p in t.weekend_sp if p.last_dev is not None]
    rp = [p for p in t.relievers if p.last_dev is not None]
    if not sp or not rp:
        return
    out, up = min(sp, key=lambda p: (_PIT_QUALITY(p), p.uid)), max(rp, key=lambda p: (_PIT_QUALITY(p), -p.uid))
    if _PIT_QUALITY(up) > _PIT_QUALITY(out) + phase8.ARM_MARGIN:
        _swap_roles(scale, t, out, up)


def _swap_roles(scale, t, a, b) -> None:
    """Two pitchers of a team trade roles and places on the staff."""
    lists = [t.weekend_sp, t.midweek_sp, t.relievers]
    la, lb = (next(x for x in lists if any(q is p for q in x)) for p in (a, b))
    ia, ib = (next(i for i, q in enumerate(x) if q is p) for x, p in ((la, a), (lb, b)))
    la[ia], lb[ib] = b, a
    a.group, b.group, a.order, b.order = b.group, a.group, b.order, a.order
    for p in (a, b):
        p.log_theta = scale.log_theta(p.group, p.ratings["stamina"])


def set_rotation(league, tid: int, weekend, midweek) -> None:
    """A coach's own rotation: the weekend starters in order (Friday first) and the midweek starters in order, any of
    his pitchers; whoever they push out takes the role they leave. Raises ValueError on an illegal rotation."""
    t, scale = league.teams[tid], RatingScale()
    want = [int(x) for x in list(weekend) + list(midweek)]
    staff = {p.pid: p for p in t.weekend_sp + t.midweek_sp + t.relievers}
    if len(list(weekend)) != len(t.weekend_sp) or len(list(midweek)) != len(t.midweek_sp) or len(set(want)) != len(want) or not set(want) <= set(staff):
        raise ValueError(f"a rotation is {len(t.weekend_sp)} weekend and {len(t.midweek_sp)} midweek starters, all different, from your own staff")
    for lst, pids in ((t.weekend_sp, weekend), (t.midweek_sp, midweek)):
        for i, pid in enumerate(pids):
            if lst[i].pid != int(pid):
                _swap_roles(scale, t, lst[i], staff[int(pid)])


def _newcomer(scale, donor, d_team, leaver, t, year: str, uid: int, level=None):
    """The donor player in the leaver's slot on team t: the donor's own draw (his deviation from his team, his
    position, speed, glove, arm, hands, stamina, hold and name), on team t's level (`level`: side -> offset, else t's own)."""
    p = copy.copy(donor)
    off_d, off_t = (d_team.tb, t.tb) if p.side == "bat" else (d_team.tp, t.tp)
    if level is not None:                                    # programs that move: the level this year's newcomers arrive on
        off_t = level[p.side]
    p.lvl = np.array(off_t, float)
    z = np.asarray(donor.z, float) - off_d + off_t
    ratings, hidden = scale.split(p.side, z)
    p.ratings = dict({k: v for k, v in donor.ratings.items() if k in _KEEP_RATINGS}, **ratings)
    p.hidden = hidden
    p.z = scale.compose(p.side, ratings, hidden)
    p.pid, p.team, p.group, p.year, p.uid = leaver.pid, t.tid, leaver.group, year, uid
    return p


def _rel(league, p) -> np.ndarray:
    t = league.teams[p.team]
    return np.asarray(p.z, float) - (t.tb if p.side == "bat" else t.tp)


def _steady(scale, league, donor, newcomers, tools, also=()) -> None:
    """Hold the league's talent where it was calibrated: returners gained (and the ones who left were not a random
    draw), so the newcomers of each role group arrive lower by the shift that brings the group's mean talent,
    relative to its teams, back to a fresh league's (the donor's). Classes then differ (freshmen below, seniors
    above) while each group's league mean, rate by rate, stays the calibrated one."""
    for g in sorted({p.group for p in league.players}):
        new = [n for n in newcomers if n.group == g]
        if not new:
            continue
        target = np.mean([_rel(donor, p) for p in donor.players if p.group == g], axis=0)
        now = [_rel(league, p) for p in league.players if p.group == g]
        shift = (target - np.mean(now, axis=0)) * len(now) / len(new)
        for n in new + [e for e in also if e.group == g]:                # a held camp's extras arrive on the same level
            n.z = np.asarray(n.z, float) + shift
        for k in sorted(phase8.DEV_TOOLS):                       # the tools the same way, in rating points
            have = [n for n in new if k in n.ratings]
            if have:
                target_k = np.mean([p.ratings[k] for p in donor.players if p.group == g and k in p.ratings])
                now_k = [p.ratings[k] for p in league.players if p.group == g and k in p.ratings]
                for n in have + [e for e in also if e.group == g and k in e.ratings]:
                    tools.add(n, k, (target_k - np.mean(now_k)) * len(now_k) / len(have))
    for n in list(newcomers) + list(also):
        _set_z(scale, n, n.z)


def _promote(cfg, t) -> None:
    """A bench batter who now out-hits the regular at his own position takes the job (the roles swap; positions,
    gloves and arms stay each player's own). The DH keeps his; pitchers: _promote_arm."""
    for reg in [p for p in t.batters if p.group == "regular"]:
        cand = [p for p in t.batters if p.group == "bench" and p.pos == reg.pos]
        if cand:
            best = max(cand, key=lambda p: _bat_value(cfg, p))
            if _bat_value(cfg, best) > _bat_value(cfg, reg):
                best.group, reg.group = "regular", "bench"


def buckets(league, usage=None) -> dict:
    """pid -> playing-time bucket ("unknown", "t1", "t2", "t3": config.phase8). `usage` is pid -> the season's PA
    (batters) or BF (pitchers): under the floor "unknown", over it thirds of playing time within the role, as the
    source cuts them. Without usage (no season played) the role-rank GUESS of config.phase8.role_bucket."""
    if usage is None:
        return {p.pid: phase8.role_bucket(p.group, p.order) for p in league.players}
    out = {}
    for side in ("bat", "pit"):
        over = sorted((p.pid for p in league.players if p.side == side and usage.get(p.pid, 0) >= phase8.USAGE_FLOOR),
                      key=lambda pid: (usage[pid], pid))
        for k, pid in enumerate(over):
            out[pid] = ("t1", "t2", "t3")[min(3 * k // max(len(over), 1), 2)]
    return {p.pid: out.get(p.pid, "unknown") for p in league.players}


def stay_rate(p, bucket: str) -> float:
    return phase8.retention()["stay"]["batter" if p.side == "bat" else "pitcher"][p.year][bucket]


def run_draft(cfg, league, rng) -> dict:
    """The MLB draft's D1 picks (config.phase8.draft): pid -> {"pick" (rank among the D1 picks, 1 the first),
    "band", "round", "signed"}. Class by class, the feed's number of picks goes to the best players by pro value
    (a percentile within hitters or within pitchers) plus scouting noise; the picks are then ordered by that score
    into the round bands, and each pick signs with config.phase8.DRAFT_SIGN."""
    from statistics import NormalDist
    d = phase8.draft()
    nd = NormalDist()
    score = {}
    from engine.positions import mean_value
    shaped = {q: mean_value(cfg, q) if getattr(league, "shaped", False) else 0.0 for q in {p.pos for p in league.players}}       # a bat for his position
    for side, value in (("bat", lambda p: _bat_value(cfg, p) - shaped[p.pos]), ("pit", _PIT_QUALITY)):
        pool = sorted((p for p in league.players if p.side == side), key=lambda p: (value(p), p.pid))
        for k, p in enumerate(pool):
            score[p.pid] = nd.inv_cdf((k + ONE_HALF) / len(pool)) + phase8.DRAFT_NOISE_SD * float(rng.standard_normal())
    picks = []
    for c in sorted(d["by_class"], key=CLASSES.index):
        n = d["by_class"][c]
        n = int(n) + (1 if rng.random() < n - int(n) else 0)
        elig = sorted((p for p in league.players if p.year == c), key=lambda p: (-score[p.pid], p.pid))
        picks += elig[:n]
    picks.sort(key=lambda p: (-score[p.pid], p.pid))
    out, start = {}, 0
    for band, (r0, r1), share in d["bands"]:
        end = len(picks) if band == d["bands"][-1][0] else min(len(picks), start + int(round(share * len(picks))))
        for k, p in enumerate(picks[start:end]):
            rnd = r0 + (k * (r1 - r0 + 1)) // max(end - start, 1)
            out[p.pid] = {"pick": start + k + 1, "band": band, "round": int(rnd), "signed": bool(rng.random() < phase8.DRAFT_SIGN[p.year][band])}
        start = end
    return out


def plan_offseason(league, rng, usage=None, cfg=None) -> dict:
    """Who leaves, before anything moves: pid -> {"p": stay rate, "bucket", "stays", "reason" (leavers), "draft"
    (a drafted player's pick: run_draft)}. One draw per player in pid order.
    With the draft on (and cfg given): a drafted player who signs leaves, one who does not sign returns, and
    everyone else returns with his cell's rate raised by the share of the cell the draft took, so each cell of
    class, role and playing time keeps the source's return rate while the draft decides which of its players go."""
    b = buckets(league, usage)
    draft = {}
    if cfg is not None and phase8.on("draft"):
        draft = run_draft(cfg, league, np.random.Generator(np.random.PCG64(rng.bit_generator.seed_seq.spawn(1)[0])))
    cell = lambda p: (p.side, p.year, b[p.pid])
    n, gone = {}, {}
    for p in league.players:
        n[cell(p)] = n.get(cell(p), 0) + 1
        if draft.get(p.pid, {}).get("signed"):
            gone[cell(p)] = gone.get(cell(p), 0) + 1
    plan = {}
    for p in league.players:
        pr = stay_rate(p, b[p.pid])
        u = rng.random()
        dr = draft.get(p.pid)
        if dr is None:
            rest = 1.0 - gone.get(cell(p), 0) / n[cell(p)]
            pr = min(1.0, pr / rest) if rest > 0 else 0.0
            stays = bool(u < pr)
            why = None if stays else phase8.reason(p.year, b[p.pid], drafted=False) if draft else phase8.reason(p.year, b[p.pid])
        else:
            stays = not dr["signed"] and p.year != CLASSES[-1]
            pr = 0.0 if dr["signed"] else 1.0
            why = None if stays else "MLB Draft"
        plan[p.pid] = {"p": pr, "bucket": b[p.pid], "stays": stays, "reason": why, "draft": dr}
    return plan


def advance_year(cfg, league, rng, usage=None, records=None) -> dict:
    """One offseason, in place (module docstring): the plan, then its application with nobody persuaded."""
    s_plan, s_apply = rng.bit_generator.seed_seq.spawn(2)
    plan = plan_offseason(league, np.random.Generator(np.random.PCG64(s_plan)), usage, cfg)
    return apply_offseason(cfg, league, plan, np.random.Generator(np.random.PCG64(s_apply)), records=records)


def _develop(scale, p, cmean, ysd, tools, ynoise: float, devr, own: float = 1.0) -> None:
    """One offseason of a player who was in Division I last season: his class's mean gain, his own rate (times `own`) and noise."""
    noise = ysd[p.side] * devr.standard_normal(len(RATES))
    before = dict(p.ratings)
    _set_z(scale, p, np.asarray(p.z, float) + cmean[p.side][p.year] + (own * p.dev if getattr(p, "dev", None) is not None else 0.0) + noise)
    own_t = getattr(p, "dev_tools", None) or {}
    for k in sorted(phase8.DEV_TOOLS):
        if k in p.ratings:
            tools.add(p, k, phase8.DEV_TOOLS[k][p.year] + own * own_t.get(k, 0.0) + ynoise * phase8.DEV_TOOL_SPREAD[k] * float(devr.standard_normal()))
    p.last_dev = {k: float(p.ratings[k] - before[k]) for k in p.ratings if k != "hold"}


def apply_offseason(cfg, league, plan: dict, rng, kept=(), hold=(), records=None) -> dict:
    """Apply a plan in place: returns move up a class, leavers (less the pids in `kept`, persuaded to stay) are
    replaced by newcomers. `rng` gives the donor league's seed and the newcomers' draws. Returns the counts by
    class and each team's leavers (uid, name, class, group, pos, reason) and newcomers (uid, name, class, group, pos).
    Camp (config.phase8.CAMP_EXTRA): every team also brings in extra players; each team cuts back to its roster size
    at once (the AI's cuts), except the teams in `hold`, whose extras wait in league.camps[tid] for cut_roster.
    `records` (tid -> {"w", "l"}): the finished season, read by move_programs."""
    from engine.league import build_league
    shares = phase8.roster()["shares"]
    kept = set(kept)
    if any(t.tb is None for t in league.teams):
        raise ValueError("this league was built before Phase 8 (no team offsets kept): start a new one")
    seeds = rng.bit_generator.seed_seq.spawn(2)
    donor = build_league(cfg, np.random.Generator(np.random.PCG64(seeds[0])))
    turn = np.random.Generator(np.random.PCG64(seeds[1]))
    donor2 = build_league(cfg, np.random.Generator(np.random.PCG64(seeds[0].spawn(1)[0]))) if phase8.on("camp") else None
    scale = RatingScale()
    out = {"left": {c: 0 for c in CLASSES}, "arrived": {c: 0 for c in CLASSES}, "returned": 0, "teams": {}}
    going = {p.pid for p in league.players if p.year == CLASSES[-1] or not (plan[p.pid]["stays"] or p.pid in kept)}
    s_dev, s_prog = seeds[1].spawn(2)                                    # development's and the programs' own streams: the other draws stay put
    level = {}
    if phase8.on("programs"):                                            # before the returners develop
        for p in league.players:
            if p.lvl is None:
                p.lvl = np.array(league.teams[p.team].tb if p.side == "bat" else league.teams[p.team].tp, float)
        out["moved"] = move_programs(cfg, league, np.random.Generator(np.random.PCG64(s_prog)), records)
        for p in league.players:                                         # a rising program's returners rise with it, in part
            if p.pid not in going:
                t = league.teams[p.team]
                step = phase8.PROGRAM_RETURNERS * ((t.tb if p.side == "bat" else t.tp) - p.lvl)
                p.lvl = p.lvl + step
                p.z = np.asarray(p.z, float) + step
                if not phase8.on("development"):
                    _set_z(scale, p, p.z)
        level = {t.tid: _arrival_level(t, going) for t in league.teams}
    left_year = {}
    dev_on = phase8.on("development")
    devr = np.random.Generator(np.random.PCG64(s_dev))
    cmean = {side: _class_mean(side) for side in ("bat", "pit")}
    ysd = {side: phase8.DRAWN_DEV * _dev_sd(scale, side, "year") for side in ("bat", "pit")}
    tools, ynoise = _Tools(scale), phase8.DRAWN_DEV * phase8.DEV_SD_POINTS["year"]
    for p in league.players:
        if p.pid in going:
            left_year[p.pid] = p.year
        else:
            if dev_on:                                                   # a returner's season-to-season change
                _develop(scale, p, cmean, ysd, tools, ynoise, devr, phase8.DRAWN_DEV)
            p.year = CLASSES[CLASSES.index(p.year) + 1]
            out["returned"] += 1
    # the newcomers' class mix, by tier: in proportion to each class's shortfall against the rosters' shares once
    # the returners have moved up (all freshmen are new; the later classes' newcomers are transfers)
    # (less what the cuts and promotions have been adding to a class: class_bias, corrected a part each year)
    mix = {}
    if getattr(league, "class_bias", None) is None:
        league.class_bias = {}
    for tier in shares:
        ys = [p.year for p in league.players if league.teams[p.team].tier == tier]
        back = [p.year for p in league.players if league.teams[p.team].tier == tier and p.pid not in going]
        want = {c: max(shares[tier][c] - league.class_bias.get(tier, {}).get(c, 0.0), 0.0) for c in CLASSES}
        short = {c: max(want[c] * len(ys) - back.count(c), 0.0) for c in CLASSES}
        tot = sum(short.values())
        mix[tier] = {c: short[c] / tot for c in CLASSES} if tot > 0 else dict(shares[tier])
    newcomers, camps, first_uid = [], {}, league.next_uid
    for t, dt in zip(league.teams, donor.teams):
        roster = t.batters + t.weekend_sp + t.midweek_sp + t.relievers
        leavers = [p for p in sorted(roster, key=lambda p: p.pid) if p.pid in going]
        # donors: a regular's replacement plays his position; a bench batter's one a bench donor of his position when
        # there is one left, else any bench donor (with the donor's position); a pitcher's one the same roster slot
        d_reg = {p.pos: p for p in dt.batters if p.group == "regular"}
        d_bench = sorted((p for p in dt.batters if p.group == "bench"), key=lambda p: p.pid)
        by_pid = {p.pid: p for p in dt.weekend_sp + dt.midweek_sp + dt.relievers}
        new = {}
        for p in leavers:
            if p.side == "pit":
                d = by_pid[p.pid]
            elif p.group == "regular":
                d = d_reg[p.pos]
            else:
                same = [q for q in d_bench if q.pos == p.pos] or d_bench
                d = same[int(turn.integers(len(same)))]          # at random: the donor list is in start-rank order
                d_bench.remove(d)
            n = _newcomer(scale, d, dt, p, t, _pick(turn, mix[t.tier]), league.next_uid, level.get(t.tid))
            league.next_uid += 1
            n.last_dev = None
            _arrive(n, dev_on, cmean, tools)
            newcomers.append(n)
            new[p.pid] = n
            league.players[p.pid] = n
            out["left"][left_year[p.pid]] += 1; out["arrived"][n.year] += 1
        t.batters = [new.get(p.pid, p) for p in t.batters]
        for name in ("weekend_sp", "midweek_sp", "relievers"):
            setattr(t, name, [new.get(p.pid, p) for p in getattr(t, name)])
        out["teams"][t.tid] = {"left": [(p.uid, p.name, p.year, p.group, p.pos, plan[p.pid]["reason"] or phase8.reason(p.year, plan[p.pid]["bucket"])) for p in leavers],
                               "arrived": [(n.uid, n.name, n.year, n.group, n.pos) for n in new.values()], "cut": []}
        # camp: extra bench batters and relievers from the donor team's players not used above
        d2 = donor2.teams[t.tid] if donor2 else dt                                         # the extras' own donor league: never short, no name used twice
        free = {"bat": sorted((q for q in d2.batters if q.group == "bench"), key=lambda q: q.pid), "pit": sorted(d2.relievers, key=lambda q: q.pid)}
        extras = []
        for side in ("bat", "pit"):
            pool = list(free[side])
            for _ in range(min(phase8.CAMP_EXTRA[side], len(pool)) if phase8.on("camp") else 0):
                d = pool.pop(int(turn.integers(len(pool))))
                n = _newcomer(scale, d, d2, d, t, _pick(turn, mix[t.tier]), league.next_uid, level.get(t.tid))
                league.next_uid += 1
                n.pid, n.last_dev = -1, None
                _arrive(n, dev_on, cmean, tools)
                extras.append(n)
        camps[t.tid] = extras
    held = [n for tid in sorted(hold) for n in camps.get(tid, [])]
    for t in league.teams:                                              # the AI's cuts, before the league is levelled
        if t.tid not in hold and camps[t.tid]:
            out["teams"][t.tid]["cut"] = _cut(cfg, league, t, camps.pop(t.tid), None, scale)
    fresh = [p for p in league.players if p.uid >= first_uid]
    out["arrived"] = {c: sum(1 for p in fresh if p.year == c) for c in CLASSES}
    out["cut"] = sum(len(v["cut"]) for v in out["teams"].values())
    out["cut_returners"] = sum(1 for v in out["teams"].values() for c in v["cut"] if c[0] < first_uid)      # cut players who were on the roster last season
    for t in league.teams:
        out["teams"][t.tid]["arrived"] = [(n.uid, n.name, n.year, n.group, n.pos) for n in t.batters + t.weekend_sp + t.midweek_sp + t.relievers if n.uid >= first_uid]
    if dev_on and phase8.on("programs"):
        for t in league.teams:                                          # before the league is levelled, like the AI's cuts
            if t.tid not in hold:
                _promote_arm(t, scale)
    now = class_shares(league)
    for tier in shares:
        bias = league.class_bias.setdefault(tier, {c: 0.0 for c in CLASSES})
        for c in CLASSES:
            bias[c] += phase8.CLASS_CORRECTION * (now[tier][c] - shares[tier][c])
    if dev_on:
        _steady(scale, league, donor, fresh, tools, also=held)
    league.camps = {tid: camps[tid] for tid in sorted(hold) if camps.get(tid)}
    for t in league.teams:
        if t.tid in league.camps:
            continue                                                    # ranked when its coach has made his cuts (cut_roster)
        if dev_on:
            _promote(cfg, t)
        _rank_team(cfg, t, turn)
    return out


def _arrive(n, dev_on: bool, cmean: dict, tools) -> None:
    """A transfer arrives with his earlier seasons' gains."""
    if dev_on and n.year != CLASSES[0]:
        k = CLASSES.index(n.year)
        own = phase8.DRAWN_DEV * n.dev if getattr(n, "dev", None) is not None else 0.0
        n.z = np.asarray(n.z, float) + sum(cmean[n.side][c] + own for c in CLASSES[:k])
        own_t = getattr(n, "dev_tools", None) or {}
        for tk in sorted(phase8.DEV_TOOLS):
            tools.add(n, tk, sum(phase8.DEV_TOOLS[tk][c] + own_t.get(tk, 0.0) for c in CLASSES[:k]))


_PIT_QUALITY = lambda p: p.z[0] - p.z[1] - p.z[3]                       # engine.league's staff rank: K - BB - HR


def camp(league, tid: int) -> list:
    """Everyone in a held team's camp: its roster and its extras."""
    t = league.teams[tid]
    return t.batters + t.weekend_sp + t.midweek_sp + t.relievers + list(getattr(league, "camps", {}).get(tid, []))


def check_cuts(league, tid: int, cut_uids) -> str | None:
    """None when the cuts leave a legal roster, else what is wrong: the number to cut on each side is the number
    of extras on it, and every fielding position keeps a player."""
    from engine.league import FIELD_POSITIONS
    extras = getattr(league, "camps", {}).get(tid)
    if extras is None:
        return "this team has no camp to cut"
    everyone = camp(league, tid)
    by_uid = {p.uid: p for p in everyone}
    cut = set(cut_uids)
    if not cut <= set(by_uid) or len(cut) != len(list(cut_uids)):
        return "a cut is not in this camp"
    for side, word in (("bat", "position players"), ("pit", "pitchers")):
        need = sum(1 for n in extras if n.side == side)
        got = sum(1 for u in cut if by_uid[u].side == side)
        if got != need:
            return f"cut {need} {word} (you picked {got})"
    left = [p for p in everyone if p.side == "bat" and p.uid not in cut]
    for pos in FIELD_POSITIONS:
        if not any(p.pos == pos or (p.pos == "dh" and getattr(p, "fpos", "") == pos) for p in left):
            return f"no one left to play {pos.upper()}"
    return None


def auto_cuts(cfg, league, tid: int) -> list:
    """The AI's cuts: the lowest current value among bench batters, relievers and the extras (config.phase8)."""
    t = league.teams[tid]
    extras = getattr(league, "camps", {}).get(tid, [])
    if getattr(league, "recruited", False):
        return _auto_recruited(cfg, t, extras)
    return _auto(cfg, t, extras)


def _auto_recruited(cfg, t, extras) -> list:
    """The staff's cuts after a recruited offseason, the rule the AI programs cut by: the least valuable by present ability and
    part of the upside, never the last man at a position."""
    from config import phase9 as c9
    from engine.league import FIELD_POSITIONS
    out = []
    for side in ("bat", "pit"):
        n = sum(1 for p in extras if p.side == side)
        pool = sorted([p for p in (t.batters if side == "bat" else _staff(t)) + extras if p.side == side], key=lambda p: (keep_value(cfg, p, c9.VALUE_POTENTIAL), p.uid))
        cut = []
        for p in pool:
            if len(cut) == n:
                break
            if side == "bat" and p.pos in FIELD_POSITIONS and sum(1 for q in pool if q.pos == p.pos and q.uid not in cut) < 2:
                continue
            cut.append(p.uid)
        out += cut
    return out


def _auto(cfg, t, extras) -> list:
    out = []
    for side, pool, value in (("bat", [p for p in t.batters if p.group == "bench"], lambda p: _bat_value(cfg, p)),
                              ("pit", list(t.relievers), _PIT_QUALITY)):
        new = [n for n in extras if n.side == side]
        ranked = sorted(pool + new, key=lambda p: (value(p), p.uid))
        out += [p.uid for p in ranked[:len(new)]]
    return out


def cut_roster(cfg, league, tid: int, cut_uids, rng) -> list:
    """A held team's cuts: the players in cut_uids leave, the surviving extras take their roster slots, and the
    depth chart is set again. Returns the cut players as (uid, name, class, group, pos)."""
    if getattr(league, "recruited", False):
        return cut_recruited(cfg, league, tid, cut_uids, rng)
    bad = check_cuts(league, tid, cut_uids)
    if bad:
        raise ValueError(bad)
    t = league.teams[tid]
    gone = _cut(cfg, league, t, league.camps.pop(tid), list(cut_uids), RatingScale())
    if phase8.on("development"):
        _promote(cfg, t)
        if phase8.on("programs"):
            _promote_arm(t, RatingScale())
    _rank_team(cfg, t, rng)
    return gone


def _cut(cfg, league, t, extras, cut_uids, scale) -> list:
    """Remove the cut players (the AI's choice when cut_uids is None), seat the surviving extras in the freed
    slots as bench batters and relievers, and fill a regular's or a starter's vacancy from below."""
    from engine.league import FIELD_POSITIONS
    cut = set(_auto(cfg, t, extras) if cut_uids is None else cut_uids)
    roster = t.batters + t.weekend_sp + t.midweek_sp + t.relievers
    size = {name: len(getattr(t, name)) for name in ("weekend_sp", "midweek_sp", "relievers")}
    gone = [p for p in roster + extras if p.uid in cut]
    for side in ("bat", "pit"):
        slots = sorted(p.pid for p in roster if p.side == side and p.uid in cut)
        stay = sorted((n for n in extras if n.side == side and n.uid not in cut), key=lambda n: n.uid)
        for pid, n in zip(slots, stay):
            n.pid, n.group = pid, ("bench" if side == "bat" else "rp")
            league.players[pid] = n
    t.batters = [p for p in t.batters if p.uid not in cut] + [n for n in extras if n.side == "bat" and n.uid not in cut]
    t.relievers = [p for p in t.relievers if p.uid not in cut] + [n for n in extras if n.side == "pit" and n.uid not in cut]
    t.weekend_sp = [p for p in t.weekend_sp if p.uid not in cut]
    t.midweek_sp = [p for p in t.midweek_sp if p.uid not in cut]
    # a cut regular: the best hitter left at his position takes the job; a cut DH: the best hitter left on the bench
    for pos in FIELD_POSITIONS:
        if not any(p.group == "regular" and p.pos == pos for p in t.batters):
            max((p for p in t.batters if p.group == "bench" and p.pos == pos), key=lambda p: _bat_value(cfg, p)).group = "regular"
    if sum(1 for p in t.batters if p.group == "regular") < N_REGULARS:
        dh = max((p for p in t.batters if p.group == "bench"), key=lambda p: _bat_value(cfg, p))
        dh.group, dh.pos = "regular", "dh"
    # a cut starter: the best arm of the group below moves up and keeps his Stamina rating in the new role
    def move(p, group, to):
        p.group = group
        p.log_theta = scale.log_theta(group, p.ratings["stamina"])
        to.append(p)
    while len(t.weekend_sp) < size["weekend_sp"]:
        src = t.midweek_sp or t.relievers
        move(src.pop(src.index(max(src, key=_PIT_QUALITY))), "sp_weekend", t.weekend_sp)
    while len(t.midweek_sp) < size["midweek_sp"]:
        move(t.relievers.pop(t.relievers.index(max(t.relievers, key=_PIT_QUALITY))), "sp_midweek", t.midweek_sp)
    return [(p.uid, p.name, p.year, p.group, p.pos) for p in gone]


# ---- Phase 9: an offseason whose newcomers were recruited (program/recruiting.py) ------------------------------------------
# The old offseason above gives every leaver a newcomer drawn on his team's level. Here each program gets the players who chose
# it, so a program's strength is what its roster is worth, and the league's average talent is held by the talent level of the
# next pools (League.pool_shift) instead of by moving anybody who has already signed.
_FIT = None


def recruited_fit() -> dict:
    """data/phase9/recruited_fit.json (scripts/build_phase9_recruiting.py): the fresh league's usage-weighted mean talent by
    side, the regression of a team's (o, d) on its roster's worth, and the pools' first shift."""
    global _FIT
    if _FIT is None:
        import json
        f = json.loads((phase8.YARDSTICK.parent / "data" / "phase9" / "recruited_fit.json").read_text())
        _FIT = dict(f, mean={k: np.array(v) for k, v in f["mean"].items()}, value={k: np.array(v) for k, v in f["value"].items()},
                    first_shift={k: (np.array(v) if k != "tools" else dict(v)) for k, v in f["first_shift"].items()})
    return _FIT


def first_pool_shift() -> dict:
    f = recruited_fit()["first_shift"]
    return {"bat": f["bat"].copy(), "pit": f["pit"].copy(), "tools": dict(f["tools"])}


def _staff(t) -> list:
    return t.weekend_sp + t.midweek_sp + t.relievers


def talent_means(league) -> dict:
    """Usage-weighted mean talent by side (logit, per rate) and the mean of each developed tool."""
    out = {}
    for side in ("bat", "pit"):
        ps = [p for p in league.players if p.side == side]
        w = np.array([phase8.GROUP_WEIGHT[p.group] for p in ps])
        out[side] = w @ np.array([p.z for p in ps], float) / w.sum()
    out["tools"] = {k: float(np.mean([p.ratings[k] for p in league.players if k in p.ratings])) for k in sorted(phase8.DEV_TOOLS)}
    return out


def roster_worth(t, value: dict) -> tuple:
    """A roster's hitting and pitching worth: the usage-weighted mean of its players' linear value."""
    out = []
    for side, ps in (("bat", t.batters), ("pit", _staff(t))):
        w = np.array([phase8.GROUP_WEIGHT[p.group] for p in ps])
        out.append(float(w @ (np.array([p.z for p in ps], float) @ value[side]) / w.sum()))
    return tuple(out)


def _set_strength(cfg, league) -> None:
    """Every team's (o, d) from its roster (the fit on fresh leagues), its error rate moving with run prevention."""
    from config import phase6
    f = recruited_fit()
    fl6 = phase6.load().get("fielding6") if phase6.on("fielding") else None
    for t in league.teams:
        b, p = roster_worth(t, f["value"])
        o, d = f["o"][0] + f["o"][1] * b, f["d"][0] + f["d"][1] * p
        do, dd = o - t.o, d - t.d
        if fl6:
            t.err_team += fl6["team_error"]["slope_d"] * dd
        t.o, t.d = float(o), float(d)
        t.o_total, t.d_total, t.s_total = t.o_total + do, t.d_total + dd, t.s_total + do + dd


def _cover(t, tools, cost: float) -> None:
    """Every fielding position has a player: a DH goes back to his position, then the weakest surplus bat of the nearest
    position group moves over, at a cost in glove."""
    from engine.league import FIELD_POSITIONS
    from engine.positions import move_to
    near = {"c": ("3b", "1b", "lf", "rf", "2b", "ss", "cf"), "1b": ("3b", "lf", "rf", "2b", "ss", "cf", "c"), "2b": ("ss", "3b", "1b", "cf", "lf", "rf", "c"),
            "3b": ("ss", "2b", "1b", "lf", "rf", "cf", "c"), "ss": ("2b", "3b", "cf", "1b", "lf", "rf", "c"), "lf": ("rf", "cf", "1b", "3b", "2b", "ss", "c"),
            "cf": ("rf", "lf", "ss", "2b", "3b", "1b", "c"), "rf": ("lf", "cf", "1b", "3b", "2b", "ss", "c")}
    for p in t.batters:
        if p.pos == "dh":
            move_to(p, getattr(p, "fpos", "") or "1b")
    for pos in FIELD_POSITIONS:
        if any(p.pos == pos for p in t.batters):
            continue
        for q in near[pos]:
            have = [p for p in t.batters if p.pos == q]
            if len(have) > 1:
                p = min(have, key=lambda p: (float(p.z @ recruited_fit()["value"]["bat"]), p.uid))
                move_to(p, pos)
                tools.add(p, "glove", -cost)
                break


def _seat(cfg, t, scale) -> None:
    """The depth chart from scratch: the best hitter at each position starts, the best of the rest is the DH; the best
    starting pitchers take the weekend, the next the midweek, everyone else is in the bullpen."""
    from config.phase2 import N_MIDWEEK_SP, N_WEEKEND_SP
    from engine.league import FIELD_POSITIONS
    v = {p.uid: _bat_value(cfg, p) for p in t.batters}
    best = lambda ps: max(ps, key=lambda p: (v[p.uid], -p.uid))
    regs = [best([p for p in t.batters if p.pos == pos]) for pos in FIELD_POSITIONS]
    ids = {p.uid for p in regs}
    dh = best([p for p in t.batters if p.uid not in ids])
    dh.fpos, dh.pos = dh.pos, "dh"
    ids.add(dh.uid)
    for p in t.batters:
        p.group = "regular" if p.uid in ids else "bench"
    arms = sorted(_staff(t), key=lambda p: (-_PIT_QUALITY(p), p.uid))
    for p in arms:
        if getattr(p, "starter", None) is None:
            p.starter = p.group != "rp"
    n = N_WEEKEND_SP + N_MIDWEEK_SP
    sp = [p for p in arms if p.starter][:n]
    while len(sp) < n:                                                   # not enough starters: the best relievers move up
        sp.append(next(p for p in arms if all(p is not q for q in sp)))
    sp.sort(key=lambda p: (-_PIT_QUALITY(p), p.uid))
    rest = [p for p in arms if all(p is not q for q in sp)]
    t.weekend_sp, t.midweek_sp, t.relievers = sp[:N_WEEKEND_SP], sp[N_WEEKEND_SP:], rest
    for lst, g in ((t.weekend_sp, "sp_weekend"), (t.midweek_sp, "sp_midweek"), (t.relievers, "rp")):
        for p in lst:
            if p.group != g:
                p.group = g
                p.log_theta = scale.log_theta(g, p.ratings["stamina"])


def keep_value(cfg, p, upside: float) -> float:
    """What a staff keeps a player for: his present value for his position and part of his upside (an AI program's cuts)."""
    if p.side == "bat":
        from engine.positions import mean_value
        now = float(np.asarray(p.z, float) @ recruited_fit()["value"]["bat"]) - mean_value(cfg, getattr(p, "fpos", "") or p.pos if p.pos == "dh" else p.pos)
        w = recruited_fit()["value"]["bat"]
    else:
        now, w = float(_PIT_QUALITY(p)), recruited_fit()["value"]["pit"]
    if p.year not in CLASSES[:-1] or not upside:
        return now
    m = _class_mean(p.side)
    grow = sum(m[c] + (p.dev if p.dev is not None else 0.0) for c in CLASSES[CLASSES.index(p.year):-1])
    return now + upside * float(np.asarray(grow) @ w)


def apply_recruited(cfg, league, plan: dict, arrivals: dict, walk_ons: list, rng, kept=(), hold=(), c9=None) -> dict:
    """An offseason with recruited newcomers, in place. `arrivals`: tid -> the players who chose that program (a player with a
    uid of 0 or more played in Division I last season: he develops and moves up a class like anyone; the others arrive as they
    are); `walk_ons`: unsigned players who fill what is still open. A program with more players than spots cuts the least
    valuable, except the teams in `hold`, whose surplus waits in league.camps for cut_roster. Returns what apply_offseason does."""
    from config.phase2 import N_BENCH, N_MIDWEEK_SP, N_RELIEVERS, N_WEEKEND_SP
    from engine.league import FIELD_POSITIONS
    size = {"bat": N_REGULARS + N_BENCH, "pit": N_WEEKEND_SP + N_MIDWEEK_SP + N_RELIEVERS}
    kept, scale = set(kept), RatingScale()
    s_dev, s_turn = rng.bit_generator.seed_seq.spawn(2)
    devr, turn = (np.random.Generator(np.random.PCG64(s)) for s in (s_dev, s_turn))
    tools, ynoise = _Tools(scale), phase8.DEV_SD_POINTS["year"]
    cmean = {side: _class_mean(side) for side in ("bat", "pit")}
    ysd = {side: _dev_sd(scale, side, "year") for side in ("bat", "pit")}
    going = {p.pid for p in league.players if p.year == CLASSES[-1] or not (plan[p.pid]["stays"] or p.pid in kept)}
    out = {"left": {c: 0 for c in CLASSES}, "arrived": {c: 0 for c in CLASSES}, "returned": 0, "teams": {}, "cut": 0, "cut_returners": 0}
    left = {t.tid: [] for t in league.teams}
    for p in league.players:
        if p.pid in going:
            out["left"][p.year] += 1
            left[p.team].append((p.uid, p.name, p.year, p.group, p.pos, plan[p.pid]["reason"] or phase8.reason(p.year, plan[p.pid]["bucket"])))
        else:
            _develop(scale, p, cmean, ysd, tools, ynoise, devr)
            p.year = CLASSES[CLASSES.index(p.year) + 1]
            out["returned"] += 1
    first_uid = league.next_uid
    came = {}
    for tid in sorted(arrivals):
        for p in arrivals[tid]:
            if p.uid >= 0:
                _develop(scale, p, cmean, ysd, tools, ynoise, devr)
                p.year = CLASSES[CLASSES.index(p.year) + 1]
            else:
                p.uid = league.next_uid
                league.next_uid += 1
            p.team = tid
            came.setdefault(tid, []).append(p)
    spare = {"bat": [p for p in walk_ons if p.side == "bat"], "pit": [p for p in walk_ons if p.side == "pit"]}

    def walk_on(tid, side, pos=None):
        pool = spare[side]
        ks = [k for k, p in enumerate(pool) if pos is None or p.pos == pos] or list(range(len(pool)))
        p = pool.pop(ks[int(turn.integers(len(ks)))])
        p.uid, p.team, p.last_dev, p.walk_on = league.next_uid, tid, None, True
        league.next_uid += 1
        came.setdefault(tid, []).append(p)
        return p
    league.camps, league.recruited = {}, True
    league.shaped = True                                                  # the newcomers are (engine/positions.py)
    for t in league.teams:
        slots = {"bat": sorted(p.pid for p in t.batters), "pit": sorted(p.pid for p in _staff(t))}
        back = {"bat": [p for p in t.batters if p.pid not in going], "pit": [p for p in _staff(t) if p.pid not in going]}
        new = {side: [p for p in came.get(t.tid, []) if p.side == side] for side in ("bat", "pit")}
        for side in ("bat", "pit"):
            while len(back[side]) + len(new[side]) < size[side] + (c9.CAMP_WALKONS if t.tid in hold else 0):
                missing = [pos for pos in FIELD_POSITIONS if side == "bat" and all(p.pos != pos for p in back[side] + new[side])]
                new[side].append(walk_on(t.tid, side, missing[0] if missing else None))
        cut, extras = [], []
        for side in ("bat", "pit"):
            over = len(back[side]) + len(new[side]) - size[side]
            if over <= 0:
                continue
            if t.tid in hold:                                            # his own surplus waits for his cuts: the lowest-valued newcomers sit outside the 35
                ps = sorted(new[side], key=lambda p: (keep_value(cfg, p, 0.0), p.uid))[:over]
                if len(ps) < over:                                       # more returners than spots: some of them wait too
                    ps += sorted(back[side], key=lambda p: (keep_value(cfg, p, 0.0), p.uid))[:over - len(ps)]
                extras += ps
            else:
                ps = []
                pool = sorted(back[side] + new[side], key=lambda p: (keep_value(cfg, p, c9.VALUE_POTENTIAL), p.uid))
                for p in pool:
                    if len(ps) == over:
                        break
                    if side == "bat" and p.pos in FIELD_POSITIONS and sum(1 for q in pool if q.pos == p.pos and all(q is not x for x in ps)) < 2:
                        continue                                          # the last man at his position
                    ps.append(p)
                cut += ps
            gone = {p.uid for p in ps}
            back[side] = [p for p in back[side] if p.uid not in gone]
            new[side] = [p for p in new[side] if p.uid not in gone]
        for side in ("bat", "pit"):
            used = {p.pid for p in back[side]}
            for pid, p in zip([x for x in slots[side] if x not in used], new[side]):
                p.pid = pid
                league.players[pid] = p
        for p in back["bat"] + back["pit"] + new["bat"] + new["pit"]:
            league.players[p.pid] = p
        for p in new["bat"] + extras:
            if p.side == "bat":
                p.group = "bench"
        for p in new["pit"] + [x for x in extras if x.side == "pit"]:
            p.group = "rp"
            p.log_theta = scale.log_theta("rp", p.ratings["stamina"])
        t.batters, t.weekend_sp, t.midweek_sp, t.relievers = back["bat"] + new["bat"], [], [], back["pit"] + new["pit"]
        for p in extras:
            p.pid = -1
        _cover(t, tools, c9.CONVERT_COST)
        _seat(cfg, t, scale)
        if extras:
            league.camps[t.tid] = extras
        _rank_team(cfg, t, turn)
        arrived = {p.uid for p in came.get(t.tid, [])}
        out["teams"][t.tid] = {"left": left[t.tid], "arrived": [(p.uid, p.name, p.year, p.group, p.pos) for p in t.batters + _staff(t) if p.uid in arrived],
                               "cut": [(p.uid, p.name, p.year, p.group, p.pos) for p in cut]}
        out["cut"] += len(cut)
        out["cut_returners"] += sum(1 for p in cut if p.uid not in arrived)
        for p in t.batters + _staff(t):
            if p.uid in arrived:
                out["arrived"][p.year] += 1
    off = np.array([c9.TALENT_OFFSET.get(k, 0.0) for k in RATES])
    now, want, sh = talent_means(league), {k: v + off for k, v in recruited_fit()["mean"].items()}, league.pool_shift
    share = (out["arrived"]["Fr"] + sum(out["arrived"][c] for c in CLASSES[1:])) / len(league.players)
    for side in ("bat", "pit"):                                          # the next pools make up what this league is short
        sh[side] = sh[side] + c9.POOL_CORRECTION * (want[side] - now[side])
    for k, x in now["tools"].items():
        sh["tools"][k] = sh["tools"].get(k, 0.0) + c9.POOL_CORRECTION * (recruited_fit()["tools"][k] - x)
    out["miss"] = {side: (now[side] - want[side]).tolist() for side in ("bat", "pit")}
    out["new_share"] = share
    _set_strength(cfg, league)
    return out


def cut_recruited(cfg, league, tid: int, cut_uids, rng) -> list:
    """The user's cuts after a recruited offseason: the players in cut_uids leave, the rest are the roster, and the depth chart
    is set from scratch."""
    bad = check_cuts(league, tid, cut_uids)
    if bad:
        raise ValueError(bad)
    from config import phase9 as c9
    t, scale = league.teams[tid], RatingScale()
    everyone, cut = camp(league, tid), set(cut_uids)
    gone = [p for p in everyone if p.uid in cut]
    del league.camps[tid]
    slots = {"bat": sorted(p.pid for p in t.batters), "pit": sorted(p.pid for p in _staff(t))}
    keep = {side: [p for p in everyone if p.side == side and p.uid not in cut] for side in ("bat", "pit")}
    for side in ("bat", "pit"):
        used = {p.pid for p in keep[side] if p.pid >= 0}
        free = [x for x in slots[side] if x not in used]
        for p in keep[side]:
            if p.pid < 0:
                p.pid = free.pop(0)
            league.players[p.pid] = p
    t.batters, t.weekend_sp, t.midweek_sp, t.relievers = keep["bat"], [], [], keep["pit"]
    _cover(t, _Tools(scale), c9.CONVERT_COST)
    _seat(cfg, t, scale)
    _rank_team(cfg, t, rng)
    _set_strength(cfg, league)
    return [(p.uid, p.name, p.year, p.group, p.pos) for p in gone]
