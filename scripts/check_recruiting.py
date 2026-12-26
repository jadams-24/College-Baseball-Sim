"""Does talent keep its calibrated distribution when players choose their programs? Offseasons only: each season is a coin-flip
schedule on the programs' strength, so a decade takes minutes. The full sim is scripts/check_programs.py.

    python3 scripts/check_recruiting.py --years 12 --seeds 1 2 [--fit]      # --fit: writes the pools' settled shift as the first shift"""
import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from config import phase2, phase8, phase9 as c9      # noqa: E402
from engine import roster                             # noqa: E402
from engine.league import build_league                # noqa: E402
from program import recruiting as rc                  # noqa: E402

K_WIN = 3.05          # win pct per unit of (strength difference), logit: about the engine's own


def season(league, rng) -> dict:
    s = np.array([t.o + t.d for t in league.teams])
    conf = {}
    for t in league.teams:
        conf.setdefault(t.conference, []).append(t.tid)
    rec = {t.tid: {"w": 0, "l": 0, "reach": None} for t in league.teams}
    for t in league.teams:
        mates = [x for x in conf[t.conference] if x != t.tid] or list(range(len(s)))
        near = np.argsort(np.abs(s - s[t.tid]))[1:90]
        opp = np.r_[rng.choice(mates, 14), rng.choice(near, 13)]
        w = rng.random(27) < 1 / (1 + np.exp(-K_WIN * (s[t.tid] - s[opp])))
        for o, x in zip(opp, w):
            rec[t.tid]["w" if x else "l"] += 1; rec[int(o)]["l" if x else "w"] += 1
    order = np.argsort(-(s + 0.12 * rng.standard_normal(len(s))))
    for r, k in (("regional", 64), ("super", 16), ("omaha", 8)):
        for t in order[:k]:
            rec[int(t)]["reach"] = r
    return rec


def stats(league, value) -> dict:
    w = np.array([roster.roster_worth(t, value) for t in league.teams])
    f = roster.recruited_fit()
    o, d = f["o"][0] + f["o"][1] * w[:, 0], f["d"][0] + f["d"][1] * w[:, 1]
    tier = np.array([t.tier for t in league.teams])
    out = {}
    for k, x in (("o", o), ("d", d), ("s", o + d)):
        out[f"sd_{k}"] = x.std()
        for t in ("p4", "mid", "low"):
            out[f"{k}_{t}"] = x[tier == t].mean(); out[f"sd_{k}_{t}"] = x[tier == t].std()
    for side in ("bat", "pit"):
        v = np.array([rc.raw_value(side, p.z) for p in league.players if p.side == side])
        out[f"ind_sd_{side}"] = v.std()
        for g in (("regular", "bench") if side == "bat" else ("sp_weekend", "sp_midweek", "rp")):
            x = np.array([rc.raw_value(side, p.z) for p in league.players if p.group == g])
            out[f"m_{g}"], out[f"sd_{g}"] = x.mean(), x.std()
    sh = roster.class_shares(league)
    for t in ("p4", "mid", "low"):
        out[f"Fr_{t}"] = sh[t]["Fr"]; out[f"up_{t}"] = sh[t]["Sr"] + sh[t]["5th"]
    return out


def coach(b) -> None:
    """A capable coach's week, from what the screens show: the players worth the most for the hours it should take to win them, at
    the positions he needs, with the pitch that fits, a visit, and an offer at the ask."""
    from statistics import NormalDist
    from program.recruiting import CAT, MINE
    n = len(b.players)
    if getattr(b, "_err", None) is None:
        b._err = np.random.Generator(np.random.PCG64(b.seed % 2 ** 32)).standard_normal(n)
        b._z = np.array([NormalDist().inv_cdf(1 - (r - 0.5) / n) for r in b.rank]) * 0.9
    # his own read of the rating ranges (each one's center is off by FOG_ERROR half-widths; a few ratings average it out), with the service's rank
    sd = c9.FOG_ERROR * np.maximum(c9.FOG_MIN, c9.FOG[b.kind] * (1 - b.clear)) / 10 / 3 ** 0.5
    wt = c9.SERVICE_NOISE ** 2 / (c9.SERVICE_NOISE ** 2 + sd ** 2)
    nd = wt * (b.v + sd * b._err) + (1 - wt) * b._z
    t = b.total().copy()
    t[:, MINE] += c9.OFFER_POINTS * ~b.offered[:, MINE]
    left = b.weeks - b.week
    rival = t[:, 1:].max(axis=1) + 0.12 * left * (3 if b.kind == "portal" else 1)             # they keep working too
    short = np.maximum(rival - t[:, MINE], 0)
    hours = 6 * left ** 0.5 + 24 * short + np.maximum(short - 2.0, 0) * 60
    floor = np.quantile(nd, 0.15 + 0.5 * float(b.level[b.me]))
    worth = np.maximum(nd - floor, 0.02) ** 1.5 / hours
    worth[b.to >= 0] = -1
    for i in b.passed:
        worth[i] = -1
    pool, need, pick = b.my_hours() * left, 1.4 * np.maximum(b.need[b.me], 0), []
    for i in np.argsort(-worth, kind="stable")[:600]:
        k = b.bucket[i]
        if worth[i] <= 0 or need[k] <= 0 or hours[i] > pool:
            continue
        need[k] -= 1; pool -= hours[i]; pick.append(int(i))
    for i in list(b.offers):
        if b.to[i] < 0 and i not in pick:
            b.withdraw(i)
    b.plan = {}
    for i in pick:
        try:
            if i not in b.offers:
                b.offer(i, float(b.ask[i]), 0.0)
        except ValueError:
            continue
    for i in sorted(pick, key=lambda i: -worth[i] * (1 + short[i])):
        known = [CAT[b.top[i, k]] for k in range(3) if b.known[i, k]] or ["proximity", "playing_time"]
        cat = max(known, key=lambda c: b.fit(i, c))
        if b.clear[i] < 0.3 and b.week < b.weeks / 2:
            try:
                b.order(i, ["scout", "call"], cat)
                continue
            except ValueError:
                pass
        tries = (["visit"], ["pitch", "call"], ["pitch"], ["call"]) if short[i] > 0 or b.week + 2 >= b.weeks else (["visit"], ["call"], ["message"])
        for acts in tries:
            try:
                b.order(i, acts, cat)
                break
            except ValueError:
                continue


def one(seed: int, years: int, verbose=True, me=120, hands_on=False) -> list:
    cfg = phase2.load()
    L = build_league(cfg, np.random.Generator(np.random.PCG64(np.random.SeedSequence(seed))))
    from engine import positions
    positions.shape(cfg, L, rc.stream(seed, 0, 6))
    value = roster.recruited_fit()["value"]
    from program import money, scouting
    scouting.settle_homes(L, seed)
    money.setup(cfg, L, seed, 1)
    juniors = None
    rows = [dict(stats(L, value), strength=[t.o + t.d for t in L.teams])]
    for y in range(1, years + 1):
        t0 = time.time()
        rng = np.random.Generator(np.random.PCG64(np.random.SeedSequence((seed, y))))
        hs = rc.hs_board(cfg, L, seed, y, me, juniors=juniors)
        juniors = rc.jr_board(cfg, L, seed, y, me)
        odds = roster.buckets(L)
        rc.fund_class(hs, L, lambda p: roster.stay_rate(p, odds[p.pid]))
        hs.budget = {"sch": float(hs.funds[me, 0]), "nil": float(hs.funds[me, 1])}        # the scripted coach has what his staff would have
        t1 = time.time()
        weeks = []
        while not hs.closed:
            if hands_on:
                coach(hs)
            home = rng.random(len(L.teams)) < 0.5
            hs.step(np.where(home, c9.VISIT_HOME + c9.VISIT_WON * (rng.random(len(home)) < 0.5), c9.VISIT_ROAD)); weeks.append(int((hs.to >= 0).sum()))
        t2 = time.time()
        rec = season(L, rng)
        rc.season_over(L, rec)
        plan = roster.plan_offseason(L, np.random.Generator(np.random.PCG64(np.random.SeedSequence((seed, y, 1)))), None, cfg)
        from program import draft, lower
        dr = draft.run(L, plan, hs, rng)
        pros = draft.settle(dr, hs)
        ent = rc.entrants(L, plan)
        need = rc.openings(L, plan, hs.signees())
        po = rc.portal_board(cfg, L, seed, y, me, ent, need)
        rc.fund_portal(po, L, lambda p: float(plan[p.pid]["stays"] and p.year != "5th"), hs)
        po.budget = {"sch": float(po.funds[me, 0]), "nil": float(po.funds[me, 1])}
        while not po.closed:
            if hands_on:
                coach(po)
            po.step()
        t3 = time.time()
        wp = np.array([rec[t.tid]["w"] / (rec[t.tid]["w"] + rec[t.tid]["l"]) for t in L.teams])
        geo = geography(L, hs, po)
        aid = {t: [round(float(np.mean([b.deal[i, 0] for b in (hs, po) for i in np.nonzero(b.to >= 0)[0] if L.teams[int(b.to[i])].tier == t])), 2),
                   round(float(np.mean([(hs.deal[hs.to == x.tid, 0].sum() + po.deal[po.to == x.tid, 0].sum()) / max(hs.funds[x.tid, 0] + po.funds[x.tid, 0], 0.01) for x in L.teams if x.tier == t])), 2)] for t in ("p4", "mid", "low")}
        over = sum(1 for b in (hs, po) for x in L.teams if (b.deal[b.to == x.tid].sum(axis=0) > b.funds[x.tid] + 1e-3).any())
        rc.write_deals((hs, po), L)
        info = rc.run_offseason(cfg, L, plan, hs, po, np.random.Generator(np.random.PCG64(np.random.SeedSequence((seed, y, 2)))))
        scouting.move_pipelines(L)
        lo = [i for i, p in enumerate(po.players) if p is not None and getattr(p, "lower_k", None) is not None]
        in_ = [i for i in lo if po.to[i] >= 0]
        if verbose:
            print(f"   draft {len(dr['picks'])} picks, {len(dr['hs'])} high school, {len(pros)} signees turn pro | {len(lo)} back from junior college and D2, {len(in_)} land, best standing {max([float(po.q[i]) for i in lo], default=0):.2f}, mean {np.mean([po.q[i] for i in lo] or [0]):.2f} | lower world {len(lower.people(L))}")
        lower.after(L, hs, po, rng, y, me)
        if verbose:
            from statistics import correlation
            gems = np.argsort(-hs.v)[:300]
            print(f"   reopened {(hs.reopened > 0).sum() / max((hs.to >= 0).sum(), 1):.1%} of commitments | consensus rank r {correlation((-hs.rank).tolist(), hs.v.tolist()):.2f} | of the true top 300, ranked below 1000: {(hs.rank[gems] > 1000).sum()} | pipelines {scouting.pipelines(L).sum():.0f}")
        money.offseason(cfg, L, y + 1, rec)
        use = {t: tuple(round(float(np.mean([sum(p.money[k] for p in money.roster(x)) / max(L.money["teams"][x.tid][q], 1) for x in L.teams if x.tier == t])), 2) for k, q in (("sch", "eq"), ("nil", "nil"))) for t in aid}
        if verbose:
            print("   aid per signee, share of the money:", aid, "over budget:", over, "| pools in use (scholarships, NIL):", use, flush=True)
        rows.append(dict(stats(L, value), strength=[t.o + t.d for t in L.teams], wp=wp.tolist(), miss=info["miss"], **geo))
        if verbose:
            r = rows[-1]
            print(y, f"hs {len(hs.players)} signed {int((hs.to >= 0).sum())} by wk {weeks[2:]} | portal {len(ent)} + juco {len(po.players) - len(ent)}, landed {geo['landed']:.0%}, need {need.clip(0).sum()} | cut {info['cut']} | "
                  f"SD s {r['sd_s']:.3f} p4 {r['s_p4']:.2f} mid {r['s_mid']:.2f} low {r['s_low']:.2f} | in-state {geo['in_state']} 300mi {geo['near']} | "
                  f"{t1 - t0:.1f}s board {t2 - t1:.1f}s weeks {t3 - t2:.1f}s portal {time.time() - t3:.1f}s", flush=True)
    rows[-1]["shift"] = {k: (np.asarray(v).round(4).tolist() if k != "tools" else {a: round(b, 2) for a, b in v.items()}) for k, v in L.pool_shift.items()}
    return rows


def geography(L, hs, po) -> dict:
    fx = rc.fixed()
    out = {t: [0, 0, 0] for t in ("p4", "mid", "low")}
    for b in (hs, po):
        for i in np.nonzero(b.to >= 0)[0]:
            s, p = int(b.to[i]), b.players[i]
            x = out[L.teams[s].tier]
            x[0] += 1; x[1] += p.home[0] == fx["state"][s]
            x[2] += rc.miles([p.home[1:]], [fx["pos"][s]])[0, 0] <= 300
    real = [i for i, p in enumerate(po.players) if p is not None and p.uid >= 0]
    return {"in_state": {t: round(x[1] / max(x[0], 1), 2) for t, x in out.items()}, "near": {t: round(x[2] / max(x[0], 1), 2) for t, x in out.items()},
            "landed": float(np.mean([po.to[i] >= 0 for i in real])) if real else 0.0}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", type=int, default=8); ap.add_argument("--seeds", type=int, nargs="+", default=[1]); ap.add_argument("--fit", action="store_true")
    a = ap.parse_args()
    cfg, value = phase2.load(), roster.recruited_fit()["value"]
    base = [stats(build_league(cfg, np.random.Generator(np.random.PCG64(9100 + s))), value) for s in range(6)]
    runs = [one(s, a.years) for s in a.seeds]
    late = [r for run in runs for r in run[max(3, a.years // 2):]]
    print("\nmeasure            fresh league   recruited (later years)")
    for k in base[0]:
        print(f"{k:14s} {np.mean([b[k] for b in base]):9.3f} ({np.std([b[k] for b in base]):.3f}) {np.mean([r[k] for r in late]):9.3f}")
    lag = {}
    for run in runs:
        x = np.array([r["wp"] for r in run[1:]])
        for i in range(len(x)):
            for j in range(i + 1, len(x)):
                lag.setdefault(j - i, []).append(np.corrcoef(x[i], x[j])[0, 1])
    print("win pct correlation, real .59 .52 .46 .40 .42 .41 .41 .37:", " ".join(f"{np.mean(v):.2f}" for k, v in sorted(lag.items()) if k <= 8))
    print("last miss", runs[0][-1]["miss"]); print("shift", runs[0][-1]["shift"])
    if a.fit:
        p = ROOT / "data" / "phase9" / "recruited_fit.json"
        f = json.loads(p.read_text())
        sh = [r[-1]["shift"] for r in runs]
        f["first_shift"] = {k: np.mean([x[k] for x in sh], axis=0).round(4).tolist() for k in ("bat", "pit")}
        f["first_shift"]["tools"] = {k: round(float(np.mean([x["tools"][k] for x in sh])), 2) for k in sh[0]["tools"]}
        p.write_text(json.dumps(f, indent=1) + "\n")


if __name__ == "__main__":
    main()
