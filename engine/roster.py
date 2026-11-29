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
teams: the talent and team-strength distributions cannot drift, which is the Phase 8 gate (every Phase 1-7 row
over 20+ years of turnover).

Development (2026-11-27): a returner's talent changes by his class's mean gain, his own rate and noise; newcomers
arrive lower so each group's league mean holds; a bench batter can take a regular's job (PHASE8_NOTES).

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


def _newcomer(scale, donor, d_team, leaver, t, year: str, uid: int):
    """The donor player in the leaver's slot on team t: the donor's own draw (his deviation from his team, his
    position, speed, glove, arm, hands, stamina, hold and name), on team t's level."""
    p = copy.copy(donor)
    off_d, off_t = (d_team.tb, t.tb) if p.side == "bat" else (d_team.tp, t.tp)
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
    gloves and arms stay each player's own). Pitchers keep their role groups for now, and the DH his."""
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
    for side, value in (("bat", lambda p: _bat_value(cfg, p)), ("pit", _PIT_QUALITY)):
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


def advance_year(cfg, league, rng, usage=None) -> dict:
    """One offseason, in place (module docstring): the plan, then its application with nobody persuaded."""
    s_plan, s_apply = rng.bit_generator.seed_seq.spawn(2)
    plan = plan_offseason(league, np.random.Generator(np.random.PCG64(s_plan)), usage, cfg)
    return apply_offseason(cfg, league, plan, np.random.Generator(np.random.PCG64(s_apply)))


def apply_offseason(cfg, league, plan: dict, rng, kept=(), hold=()) -> dict:
    """Apply a plan in place: returns move up a class, leavers (less the pids in `kept`, persuaded to stay) are
    replaced by newcomers. `rng` gives the donor league's seed and the newcomers' draws. Returns the counts by
    class and each team's leavers (uid, name, class, group, pos, reason) and newcomers (uid, name, class, group, pos).
    Camp (config.phase8.CAMP_EXTRA): every team also brings in extra players; each team cuts back to its roster size
    at once (the AI's cuts), except the teams in `hold`, whose extras wait in league.camps[tid] for cut_roster."""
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
    left_year = {}
    dev_on = phase8.on("development")
    s_dev = seeds[1].spawn(1)[0]                                         # development's own stream: the other draws stay put
    devr = np.random.Generator(np.random.PCG64(s_dev))
    cmean = {side: _class_mean(side) for side in ("bat", "pit")}
    ysd = {side: _dev_sd(scale, side, "year") for side in ("bat", "pit")}
    tools, ynoise = _Tools(scale), phase8.DEV_SD_POINTS["year"]
    for p in league.players:
        if p.pid in going:
            left_year[p.pid] = p.year
        else:
            if dev_on:                                                   # a returner's season-to-season change
                noise = ysd[p.side] * devr.standard_normal(len(RATES))
                before = dict(p.ratings)
                _set_z(scale, p, np.asarray(p.z, float) + cmean[p.side][p.year] + (p.dev if getattr(p, "dev", None) is not None else 0.0) + noise)
                own_t = getattr(p, "dev_tools", None) or {}
                for k in sorted(phase8.DEV_TOOLS):
                    if k in p.ratings:
                        tools.add(p, k, phase8.DEV_TOOLS[k][p.year] + own_t.get(k, 0.0) + ynoise * phase8.DEV_TOOL_SPREAD[k] * float(devr.standard_normal()))
                p.last_dev = {k: float(p.ratings[k] - before[k]) for k in p.ratings if k != "hold"}
            p.year = CLASSES[CLASSES.index(p.year) + 1]
            out["returned"] += 1
    # the newcomers' class mix, by tier: in proportion to each class's shortfall against the rosters' shares once
    # the returners have moved up (all freshmen are new; the later classes' newcomers are transfers)
    mix = {}
    for tier in shares:
        ys = [p.year for p in league.players if league.teams[p.team].tier == tier]
        back = [p.year for p in league.players if league.teams[p.team].tier == tier and p.pid not in going]
        short = {c: max(shares[tier][c] * len(ys) - back.count(c), 0.0) for c in CLASSES}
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
            n = _newcomer(scale, d, dt, p, t, _pick(turn, mix[t.tier]), league.next_uid)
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
                n = _newcomer(scale, d, d2, d, t, _pick(turn, mix[t.tier]), league.next_uid)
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
        own = n.dev if getattr(n, "dev", None) is not None else 0.0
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
        if not any(p.pos == pos for p in left):
            return f"no one left to play {pos.upper()}"
    return None


def auto_cuts(cfg, league, tid: int) -> list:
    """The AI's cuts: the lowest current value among bench batters, relievers and the extras (config.phase8)."""
    t = league.teams[tid]
    extras = getattr(league, "camps", {}).get(tid, [])
    return _auto(cfg, t, extras)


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
    bad = check_cuts(league, tid, cut_uids)
    if bad:
        raise ValueError(bad)
    t = league.teams[tid]
    gone = _cut(cfg, league, t, league.camps.pop(tid), list(cut_uids), RatingScale())
    if phase8.on("development"):
        _promote(cfg, t)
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
