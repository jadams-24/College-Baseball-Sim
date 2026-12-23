"""Phase 8, class years and turnover (engine/roster.py; plan: plans/phase8_plan_2026-11-26.md).

1. Class years are a label from their own stream: the league is identical with them on and off.
2. Offseasons keep the roster container whole (pids are the slots, every regular position filled, orders complete,
   unique people) and the class shares where the 2025 rosters have them.
3. Turnover does not move the talent distributions: each role group's mean and SD of every rate stay where the drawn
   league had them (the Phase 8 gate's fast form; the 40-season rows run in the reports).
"""
import numpy as np
import pytest

from config import phase2, phase8
from engine import roster
from engine.league import build_league


def _league(cfg, seed):
    return build_league(cfg, np.random.Generator(np.random.PCG64(np.random.SeedSequence(seed).spawn(3)[0])))


def test_class_years_move_no_other_draw():
    cfg = phase2.load()
    old = phase8.FEATURES["classes"]
    try:
        phase8.FEATURES["classes"] = False
        a = _league(cfg, 11)
        phase8.FEATURES["classes"] = True
        b = _league(cfg, 11)
    finally:
        phase8.FEATURES["classes"] = old
    assert all(p.year == "" for p in a.players) and all(p.year in phase8.CLASSES for p in b.players)
    for p, q in zip(a.players, b.players):
        assert np.array_equal(p.z, q.z) and (p.name, p.pos, p.bats, p.throws, p.order, p.bat_order, p.run, p.err, p.arm, p.hold, p.log_theta) == \
            (q.name, q.pos, q.bats, q.throws, q.order, q.bat_order, q.run, q.err, q.arm, q.hold, q.log_theta)
    assert all((t.o, t.d) == (u.o, u.d) for t, u in zip(a.teams, b.teams))


def test_turnover_keeps_the_container_the_classes_and_the_talent():
    cfg = phase2.load()
    lg = _league(cfg, 12)
    groups = ("regular", "bench", "sp_weekend", "sp_midweek", "rp")
    stat = lambda L, g: np.array([p.z for p in L.players if p.group == g])
    rng = np.random.Generator(np.random.PCG64(np.random.SeedSequence(13)))
    target = phase8.roster()["shares"]
    year0 = {g: stat(lg, g) for g in groups}        # the same teams before any turnover: the team offsets stay, the players change
    years = []
    for _ in range(5):
        info = roster.advance_year(cfg, lg, rng)
        years.append({g: stat(lg, g) for g in groups})
        assert sum(info["left"].values()) + info["cut_returners"] == sum(info["arrived"].values()) and info["left"]["5th"] > 0
        assert all(p.pid == i for i, p in enumerate(lg.players))
        assert len({p.uid for p in lg.players}) == len(lg.players)
        for t in lg.teams:
            assert sorted(p.pos for p in t.batters if p.group == "regular") == ["1b", "2b", "3b", "c", "cf", "dh", "lf", "rf", "ss"]
            assert sorted(p.order for p in t.batters) == list(range(len(t.batters))) == sorted(p.bat_order for p in t.batters)
            assert all(p.team == t.tid for p in t.batters + t.weekend_sp + t.midweek_sp + t.relievers)
        sh = roster.class_shares(lg)
        for tier in ("p4", "mid", "low"):
            n = sum(1 for p in lg.players if lg.teams[p.team].tier == tier)
            for c in phase8.CLASSES:           # 5 binomial SEs around the 2025 rosters' share
                assert abs(sh[tier][c] - target[tier][c]) < 5 * np.sqrt(target[tier][c] * (1 - target[tier][c]) / n) + .005, (tier, c, sh[tier][c], target[tier][c])
    for g in groups:                            # the mean of every rate: the turnover years against the drawn league
        f_mean, f_sd = year0[g].mean(0), year0[g].std(0)
        t_mean = np.mean([y[g].mean(0) for y in years], 0); t_sd = np.mean([y[g].std(0) for y in years], 0)
        # development moves players, promotions move them between regulars and bench, and the newcomers' shift holds
        # each group's mean (relative to its teams): the raw means stay within .05 logit
        assert np.all(np.abs(t_mean - f_mean) < .05), (g, t_mean, f_mean)
        if g != "bench":                        # the spread grows a little with individual development (GUESSES.md: watch)
            assert np.all(np.abs(t_sd - f_sd) < .20 * f_sd + .01), (g, t_sd, f_sd)


def test_development_follows_the_class_means_and_holds_the_league(monkeypatch):
    """A returner changes by his class's mean (config.phase8.development) plus his own rate plus noise and moves
    up a class; a newcomer has no last change; freshmen sit below seniors once classes have turned over; a
    player's potential is his ratings after his remaining seasons; with development off a returner keeps his z."""
    monkeypatch.setitem(phase8.FEATURES, "programs", False)      # development alone: a moving program also moves its returners
    cfg = phase2.load()
    lg = _league(cfg, 31)
    rng = np.random.Generator(np.random.PCG64(np.random.SeedSequence(32)))
    assert all(p.dev is not None and p.last_dev is None for p in lg.players)
    dev = phase8.development()["mean"]
    assert dev["batter"]["Fr"]["HR"] > dev["batter"]["So"]["HR"] > 0 > dev["batter"]["Fr"]["K"]       # freshmen gain most: power up, strikeouts down
    assert all(dev[r][c]["XBH"] == 0 and dev[r][c]["HBP"] == 0 for r in dev for c in dev[r])
    before = {p.uid: (p.year, p.z.copy(), p.dev.copy(), p.side, dict(p.ratings)) for p in lg.players}
    roster.advance_year(cfg, lg, rng)
    back = [p for p in lg.players if p.uid in before]
    new = [p for p in lg.players if p.uid not in before]
    assert back and new and all(p.last_dev is None for p in new)
    assert all(phase8.CLASSES.index(p.year) == phase8.CLASSES.index(before[p.uid][0]) + 1 for p in back)
    from config.phase2 import RATES
    for side, role in (("bat", "batter"), ("pit", "pitcher")):
        for c in phase8.CLASSES[:-1]:
            d = np.array([p.z - before[p.uid][1] - before[p.uid][2] for p in back if p.side == side and before[p.uid][0] == c])
            want = np.array([dev[role][c][r] for r in RATES])
            assert len(d) > 80 and np.all(np.abs(d.mean(0) - want) < 5 * d.std(0) / np.sqrt(len(d)) + 2e-3), (side, c, d.mean(0), want)
    p = next(p for p in back if p.side == "bat")
    assert set(p.last_dev) >= {"contact", "gap", "power", "eye", "avoid_k", "speed", "glove"} and abs(p.last_dev["power"] - (p.ratings["power"] - before[p.uid][4]["power"])) < 1e-9
    assert p.last_dev["gap"] == 0
    # the tools (owner decision 2026-11-27): glove, arm and stamina improve, speed slightly; the value behind each rating moves with it
    tool = lambda k, side: np.mean([q.last_dev[k] for q in back if q.side == side and k in q.last_dev and before[q.uid][0] == "Fr"])
    assert 1.5 < tool("glove", "bat") < 2.5 and 1.0 < tool("arm", "bat") < 2.0 and 1.5 < tool("stamina", "pit") < 2.5 and 0.2 < tool("speed", "bat") < 0.8
    from engine.ratings import RatingScale
    sc = RatingScale()
    assert all(abs(q.log_theta - sc.log_theta(q.group, q.ratings["stamina"])) < 1e-9 for q in back if q.side == "pit")
    for _ in range(3):
        roster.advance_year(cfg, lg, rng)
    mean = lambda key, g, c: np.mean([q.ratings[key] for q in lg.players if q.group == g and q.year == c])
    assert mean("power", "regular", "Sr") > mean("power", "regular", "Fr") + 2 and mean("avoid_k", "regular", "Sr") > mean("avoid_k", "regular", "Fr") + 2
    fr = next(q for q in lg.players if q.year == "Fr" and q.side == "bat")
    old = next(q for q in lg.players if q.year == "5th" and q.side == "bat")
    pot = roster.potential(fr)
    assert set(pot) >= {"power", "contact", "glove", "speed"} and pot != {k: fr.ratings[k] for k in pot}
    assert all(abs(v - old.ratings[k]) < 1e-9 for k, v in roster.potential(old).items())
    for t in lg.teams:                          # promotions keep one regular per position
        assert sorted(q.pos for q in t.batters if q.group == "regular") == sorted(set(q.pos for q in t.batters if q.group == "regular")) and sum(q.group == "regular" for q in t.batters) == 9
    phase8.FEATURES["development"] = False
    try:
        keep = {q.uid: q.z.copy() for q in lg.players}
        roster.advance_year(cfg, lg, rng)
        assert all(np.array_equal(q.z, keep[q.uid]) for q in lg.players if q.uid in keep)
    finally:
        phase8.FEATURES["development"] = True


def test_who_leaves_follows_class_role_and_playing_time():
    """The plan's stay rates are the source's cells (data/wmt_player_seasons/retention_by_class.csv), the buckets
    are the source's cut (floor, then thirds within the role), the draws recover the rates, and a persuaded player
    stays while a fifth-year never does."""
    cfg = phase2.load()
    lg = _league(cfg, 21)
    ret = phase8.retention()
    assert ret["stay"]["batter"]["Fr"]["t3"] > ret["stay"]["batter"]["Fr"]["unknown"] + .3      # freshmen who play stay
    assert ret["stay"]["batter"]["Jr"]["t3"] < ret["stay"]["batter"]["Jr"]["t2"] - .1           # the most-used juniors leave
    assert all(ret["stay"][r]["5th"][b] == 0 for r in ret["stay"] for b in phase8.BUCKETS)
    urng = np.random.Generator(np.random.PCG64(5))
    usage = {p.pid: int(urng.integers(0, 260)) for p in lg.players}
    b = roster.buckets(lg, usage)
    for side in ("bat", "pit"):
        over = [p.pid for p in lg.players if p.side == side and usage[p.pid] >= phase8.USAGE_FLOOR]
        assert all(b[p.pid] == "unknown" for p in lg.players if p.side == side and usage[p.pid] < phase8.USAGE_FLOOR)
        n3 = [sum(1 for pid in over if b[pid] == t) for t in ("t1", "t2", "t3")]
        assert max(n3) - min(n3) <= 1
        assert max(usage[pid] for pid in over if b[pid] == "t1") <= min(usage[pid] for pid in over if b[pid] == "t3")
    cell = {}
    for s in range(6):                                                  # six plans of the same league: no one moves
        plan = roster.plan_offseason(lg, np.random.Generator(np.random.PCG64(100 + s)), usage)
        for p in lg.players:
            d = plan[p.pid]
            assert d["p"] == ret["stay"]["batter" if p.side == "bat" else "pitcher"][p.year][b[p.pid]] and (d["reason"] is None) == d["stays"]
            c = cell.setdefault((p.side, p.year, b[p.pid]), [0, 0, d["p"]])
            c[0] += d["stays"]; c[1] += 1
    for k, (st, n, pr) in cell.items():
        assert abs(st / n - pr) < 5 * np.sqrt(max(pr * (1 - pr), 1e-9) / n) + 1e-9, (k, st / n, pr)
    plan = roster.plan_offseason(lg, np.random.Generator(np.random.PCG64(1)), usage)
    again = roster.plan_offseason(lg, np.random.Generator(np.random.PCG64(1)), usage)
    assert plan == again
    leaving = [p for p in lg.players if not plan[p.pid]["stays"]]
    keep = {p.pid for p in leaving[:40]}
    uid = {p.pid: (p.uid, p.year) for p in lg.players}
    info = roster.apply_offseason(cfg, lg, plan, np.random.Generator(np.random.PCG64(np.random.SeedSequence(2))), kept=keep, hold={p.team for p in leaving[:40]})
    for tid in sorted(lg.camps):                # the persuading coaches cut only extras here
        roster.cut_roster(cfg, lg, tid, [n.uid for n in lg.camps[tid]], np.random.Generator(np.random.PCG64(3)))
    for pid in keep:
        u, y = uid[pid]
        assert (lg.players[pid].uid == u) == (y != "5th")                # persuaded: back, unless the clock ran out
    gone = {pid for pid in uid if lg.players[pid].uid != uid[pid][0]}
    want = {p.pid for p in leaving if p.pid not in keep or uid[p.pid][1] == "5th"}
    held = {lg.players[pid].team for pid in keep}
    assert want <= gone and {pid for pid in gone if lg.players[pid].team in held} == {pid for pid in want if lg.players[pid].team in held}      # elsewhere the AI also cut returners
    assert all(len(x) == 6 and x[5] for t in info["teams"].values() for x in t["left"])


def test_camp_and_cuts():
    """Every team brings in extras and cuts back to its roster size; a held team's camp waits for its coach: the
    cut rules (the number per side, every position covered), the AI's choice, a cut regular's and a cut starter's
    vacancy filled, the survivors seated in the freed slots."""
    from engine.league import FIELD_POSITIONS
    cfg = phase2.load()
    lg = _league(cfg, 41)
    size = {t.tid: (len(t.batters), len(t.weekend_sp), len(t.midweek_sp), len(t.relievers)) for t in lg.teams}
    info = roster.advance_year(cfg, lg, np.random.Generator(np.random.PCG64(np.random.SeedSequence(42))))
    n_extra = sum(phase8.CAMP_EXTRA.values())
    assert info["cut"] == n_extra * len(lg.teams) and not lg.camps
    for t in lg.teams:
        assert (len(t.batters), len(t.weekend_sp), len(t.midweek_sp), len(t.relievers)) == size[t.tid]
        assert sorted(p.pos for p in t.batters if p.group == "regular") == sorted(FIELD_POSITIONS + ("dh",))
    assert all(lg.players[p.pid] is p for t in lg.teams for p in t.batters + t.weekend_sp + t.midweek_sp + t.relievers)
    assert len({p.uid for p in lg.players}) == len(lg.players)
    # a held team
    tid = 7
    plan = roster.plan_offseason(lg, np.random.Generator(np.random.PCG64(1)))
    roster.apply_offseason(cfg, lg, plan, np.random.Generator(np.random.PCG64(np.random.SeedSequence(43))), hold={tid})
    t = lg.teams[tid]
    assert set(lg.camps) == {tid} and len(lg.camps[tid]) == n_extra and len(roster.camp(lg, tid)) == sum(size[tid]) + n_extra
    auto = roster.auto_cuts(cfg, lg, tid)
    assert roster.check_cuts(lg, tid, auto) is None and len(auto) == n_extra
    assert "position players" in roster.check_cuts(lg, tid, auto[:-1] if lg.camps[tid][0].side == "pit" else auto[1:]) or "pitchers" in roster.check_cuts(lg, tid, auto[:-1])
    ss = [p for p in t.batters + lg.camps[tid] if p.side == "bat" and p.pos == "ss"]
    others = [p.uid for p in t.batters if p.pos != "ss" and p.group == "bench"]
    if len(ss) <= phase8.CAMP_EXTRA["bat"]:
        bad = [p.uid for p in ss] + others[:phase8.CAMP_EXTRA["bat"] - len(ss)] + [u for u in auto if next(q for q in roster.camp(lg, tid) if q.uid == u).side == "pit"]
        assert "SS" in roster.check_cuts(lg, tid, bad)
    # cut a regular with a backup at his position, the ace, and fill the rest from the AI's list
    by = {p.uid: p for p in roster.camp(lg, tid)}
    reg = next(p for p in t.batters if p.group == "regular" and p.pos != "dh" and any(q.pos == p.pos and q.uid != p.uid for q in t.batters + lg.camps[tid] if q.side == "bat"))
    ace = t.weekend_sp[0]
    cuts = [reg.uid] + [u for u in auto if by[u].side == "bat"][:phase8.CAMP_EXTRA["bat"] - 1] + [ace.uid] + [u for u in auto if by[u].side == "pit"][:phase8.CAMP_EXTRA["pit"] - 1]
    assert roster.check_cuts(lg, tid, cuts) is None
    stam = {p.uid: p.ratings["stamina"] for p in by.values() if p.side == "pit"}
    gone = roster.cut_roster(cfg, lg, tid, cuts, np.random.Generator(np.random.PCG64(5)))
    assert {g[0] for g in gone} == set(cuts) and tid not in lg.camps
    assert (len(t.batters), len(t.weekend_sp), len(t.midweek_sp), len(t.relievers)) == size[tid]
    assert sorted(p.pos for p in t.batters if p.group == "regular") == sorted(FIELD_POSITIONS + ("dh",))
    everyone = t.batters + t.weekend_sp + t.midweek_sp + t.relievers
    assert not {p.uid for p in everyone} & set(cuts) and all(lg.players[p.pid] is p and p.team == tid for p in everyone)
    assert all(p.group == "sp_weekend" for p in t.weekend_sp) and all(p.group == "rp" for p in t.relievers)
    from engine.ratings import RatingScale
    sc = RatingScale()
    assert all(p.ratings["stamina"] == stam[p.uid] and abs(p.log_theta - sc.log_theta(p.group, p.ratings["stamina"])) < 1e-9 for p in t.weekend_sp + t.midweek_sp + t.relievers)
    with pytest.raises(ValueError):
        roster.cut_roster(cfg, lg, tid, cuts, np.random.Generator(np.random.PCG64(5)))


def test_the_draft_decides_which_players_go():
    """The D1 picks follow the feed's class counts and round bands, go to the best players, and sign by the table;
    a signed pick leaves, an unsigned one returns, and every cell of class, role and playing time still returns
    at the source's rate. Tier split and programs with a pick are outcomes, inside the feed's range."""
    cfg = phase2.load()
    lg = _league(cfg, 51)
    d = phase8.draft()
    assert abs(sum(d["by_class"].values()) - 437) < 3 and d["by_class"]["Jr"] > d["by_class"]["Sr"] > d["by_class"]["5th"] > d["by_class"]["So"]
    assert abs(sum(sh for _, _, sh in d["bands"]) - 1) < 1e-9
    tiers, progs, cells = {"p4": 0, "mid": 0, "low": 0}, [], {}
    seasons = 4
    ret = phase8.retention()["stay"]
    for s in range(seasons):
        plan = roster.plan_offseason(lg, np.random.Generator(np.random.PCG64(np.random.SeedSequence(300 + s))), None, cfg)
        assert plan == roster.plan_offseason(lg, np.random.Generator(np.random.PCG64(np.random.SeedSequence(300 + s))), None, cfg)
        dr = {pid: v["draft"] for pid, v in plan.items() if v["draft"]}
        by_class = {c: sum(1 for pid in dr if lg.players[pid].year == c) for c in phase8.CLASSES}
        assert by_class["Fr"] == 0 and all(abs(by_class[c] - d["by_class"][c]) <= 1 for c in d["by_class"])
        assert sorted(v["pick"] for v in dr.values()) == list(range(1, len(dr) + 1))
        for band, (r0, r1), sh in d["bands"]:
            got = [v for v in dr.values() if v["band"] == band]
            assert abs(len(got) - sh * len(dr)) <= 2 and all(r0 <= v["round"] <= r1 for v in got)
        for pid, v in plan.items():
            p = lg.players[pid]
            if v["draft"]:
                assert v["stays"] == (not v["draft"]["signed"] and p.year != "5th") and (v["reason"] == "MLB Draft") == (not v["stays"])
            else:
                assert v["reason"] != "MLB Draft"
            c = cells.setdefault((p.side, p.year, v["bucket"]), [0, 0])
            c[0] += v["stays"]; c[1] += 1
        assert all(v["signed"] for pid, v in dr.items() if lg.players[pid].year in ("Sr", "5th"))
        # the picks are the good players: a drafted junior hitter out-hits the undrafted ones
        jr = [p for p in lg.players if p.year == "Jr" and p.side == "bat"]
        val = lambda p: roster._bat_value(cfg, p)
        assert np.mean([val(p) for p in jr if p.pid in dr]) > np.percentile([val(p) for p in jr if p.pid not in dr], 90)
        for pid in dr:
            tiers[lg.teams[lg.players[pid].team].tier] += 1
        progs.append(len({lg.players[pid].team for pid in dr}))
        roster.apply_offseason(cfg, lg, plan, np.random.Generator(np.random.PCG64(np.random.SeedSequence(400 + s))))
    for (side, year, b), (st, n) in cells.items():
        pr = ret["batter" if side == "bat" else "pitcher"][year][b]
        assert abs(st / n - pr) < 5 * np.sqrt(max(pr * (1 - pr), 1e-9) / n) + .01, ((side, year, b), st / n, pr)
    # one world's conferences decide much of the tier split (a weak P4 draw), and moving programs (2026-12-22) spread it
    # further: the split is read over three worlds, the same range
    for seed in (52, 53):
        other = _league(cfg, seed)
        for s in range(seasons):
            for pid in roster.run_draft(cfg, other, np.random.default_rng(seed * 100 + s)):
                tiers[other.teams[other.players[pid].team].tier] += 1
            roster.advance_year(cfg, other, np.random.Generator(np.random.PCG64(np.random.SeedSequence(seed * 100 + s))))
    tot = sum(tiers.values())
    # feed: P4 .57-.61, mid .34-.37, low .04-.07. The sim runs lower on P4 and higher on low-tier (.47-.58, .32-.39, .08-.10):
    # reported in PHASE8_NOTES, left for the balancing pass (owner 2026-11-27)
    assert .42 < tiers["p4"] / tot < .66 and .28 < tiers["mid"] / tot < .44 and tiers["low"] / tot < .14
    assert 135 <= np.mean(progs) <= 180                                                                    # feed: 148 to 171 programs with a pick


def _strength(lg):
    return np.array([[t.o, t.d] for t in lg.teams])


def test_programs_move_and_the_league_does_not():
    """Each offseason moves who sits where: the spread of team strength and each tier's mean stay the drawn league's, the
    correlation with year 1 settles between nothing and all, players carry their team's level, and good results help."""
    cfg = phase2.load()
    lg = _league(cfg, 61)
    tier = np.array([t.tier for t in lg.teams])
    year1, sd = _strength(lg), []
    rng = np.random.Generator(np.random.PCG64(np.random.SeedSequence(62)))
    moved, wins = [], []
    for y in range(4):
        before = _strength(lg)
        recs = {t.tid: {"w": 20 + 15 * (t.tid % 2), "l": 35 - 15 * (t.tid % 2)} for t in lg.teams}      # odd teams beat what their strength predicts
        info = roster.advance_year(cfg, lg, rng, records=recs)
        now = _strength(lg)
        ch = (now - before).sum(1)
        assert all(abs(info["moved"][t.tid] - ch[t.tid]) < 1e-9 for t in lg.teams)
        moved.append(ch.std()); wins.append(ch[1::2].mean() - ch[::2].mean()); sd.append(now.sum(1).std())
        for t in lg.teams:                                              # every player's z holds a level near his team's
            lv = np.average([p.lvl for p in t.batters], axis=0, weights=[phase8.GROUP_WEIGHT[p.group] for p in t.batters])
            assert np.all(np.isfinite(lv))
    for tr in ("p4", "mid", "low"):
        assert np.allclose(_strength(lg)[tier == tr].mean(0), year1[tier == tr].mean(0), atol=1e-9)
    assert abs(np.mean(sd) / year1.sum(1).std() - 1) < .08
    assert min(moved) > .1 and .6 < np.corrcoef(year1.sum(1), _strength(lg).sum(1))[0, 1] < .95
    assert wins[0] > .05                                            # the first year they beat what is expected; then it is in their level
    # the staffs and lineups follow: a team's mean hitting level tracks its new offsets
    gap = np.array([np.average([p.lvl for p in t.batters], axis=0, weights=[phase8.GROUP_WEIGHT[p.group] for p in t.batters]) - t.tb for t in lg.teams])
    move = np.array([t.tb for t in lg.teams]) - np.array([t.tb for t in lg.teams]).mean(0)
    assert np.sqrt((gap ** 2).mean()) < .35 * np.sqrt((move ** 2).mean())
    # the same seed gives the same programs
    a, b = _league(cfg, 63), _league(cfg, 63)
    for x in (a, b):
        roster.advance_year(cfg, x, np.random.Generator(np.random.PCG64(np.random.SeedSequence(64))))
    assert np.array_equal(_strength(a), _strength(b))


def test_programs_move_in_a_league_saved_before_they_did():
    cfg = phase2.load()
    a, b = _league(cfg, 65), _league(cfg, 65)
    for t in b.teams:
        t.fx = None                                                     # a save from before 2026-12-22
    roster._team_effect(cfg, b)
    fa, fb = np.array([t.fx for t in a.teams]), np.array([t.fx for t in b.teams])
    assert np.corrcoef(fa.sum(1), fb.sum(1))[0, 1] > .9
    roster.advance_year(cfg, b, np.random.Generator(np.random.PCG64(np.random.SeedSequence(66))))


def test_set_rotation_swaps_roles():
    cfg = phase2.load()
    lg = _league(cfg, 67)
    t = lg.teams[5]
    r, w, m = t.relievers[0], list(t.weekend_sp), list(t.midweek_sp)
    size = len(t.relievers)
    roster.set_rotation(lg, 5, [w[1].pid, r.pid, w[0].pid], [m[1].pid, w[2].pid])
    assert [p.pid for p in t.weekend_sp] == [w[1].pid, r.pid, w[0].pid] and [p.pid for p in t.midweek_sp] == [m[1].pid, w[2].pid]
    assert r.group == "sp_weekend" and w[2].group == "sp_midweek" and m[0].group == "rp" and m[0] in t.relievers and len(t.relievers) == size
    assert [p.order for p in t.weekend_sp] == [0, 1, 2] and [p.order for p in t.midweek_sp] == [0, 1] and sorted(p.order for p in t.relievers) == list(range(size))
    with pytest.raises(ValueError):
        roster.set_rotation(lg, 5, [r.pid, r.pid, w[0].pid], [m[1].pid, w[2].pid])
    with pytest.raises(ValueError):
        roster.set_rotation(lg, 5, [lg.teams[6].weekend_sp[0].pid, r.pid, w[0].pid], [m[1].pid, w[2].pid])
