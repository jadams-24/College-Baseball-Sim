"""Recruiting in a dynasty (Phase 9, Install 9A): the high-school class week by week during the season, the transfer portal after
Omaha, and what the Recruiting and Portal screens read. The rules are program/recruiting.py's; this file holds the boards in the
dynasty (Dynasty.recruit), feeds the offseason, and turns true talent into the ranges a coach sees.
"""
from __future__ import annotations

import numpy as np

from app import schools
from app.world import BAT_RATINGS, PIT_RATINGS, POS_LABEL, staff
from config import phase8, phase9 as c9
from program import draft as dr, lower, recruiting as rc, scouting

JUMP = 600                       # news: a recruit scouted as a junior who moved this many places
FROM = {"juco": "Junior college", "d2": "Division II"}
MOVER = 2.5                      # news: a mean change of this many rating points over his developed ratings
ROWS = 60                       # rows a page of the board
LABEL = dict(schools.LABELS, playing_time="Playing Time", proximity="Proximity to Home")


# ---- the boards in the dynasty -----------------------------------------------------------------------------------------------
def active(d) -> bool:
    return c9.on("recruiting") and d.tid is not None and getattr(d.league.teams[0], "tb", None) is not None and all(getattr(p, "year", "") for p in d.team.batters)


def boards(d) -> dict | None:
    r = getattr(d, "recruit", None)
    return r if r and r["year"] == d.year else None


def ensure(d) -> dict | None:
    """This year's high-school board, made the first time it is needed. A dynasty saved before recruiting existed opens it in the
    week it is in, with the weeks that are left."""
    if not active(d) or d.camp_open():
        return None
    r = boards(d)
    if r is None:
        left = 1
        if d.stage == "regular":
            left = max(1, min(c9.HS_WEEKS, 1 + sum(1 for x in range(int(d.today) + 1, d.last_date() + 1) if x % 7 == 0)))
        juniors = getattr(d, "juniors", None)
        juniors = juniors if juniors is not None and juniors.year == d.year - 1 and juniors.me == d.tid else None
        hs = rc.hs_board(d.cfg, d.league, d.seed, d.year, d.tid, left, juniors=juniors)
        jr = rc.jr_board(d.cfg, d.league, d.seed, d.year, d.tid, left)
        jr.year, hs.sib, jr.sib = d.year, jr, hs
        d.juniors = None
        r = d.recruit = {"year": d.year, "hs": hs, "jr": jr, "portal": None}
        _staff_knows(d, hs, jr)
        if juniors is not None:
            for i in np.nonzero((np.abs(hs.jump) >= JUMP) & (hs.clear > 0))[0][:6]:
                x = int(hs.jump[i])
                d.news.append({"date": d.date_now(), "text": f"{'Late bloomer' if x > 0 else 'Cooling off'}: {pos_label(hs.players[i])} {hs.players[i].name} ({hs.players[i].home[0]}), whom you scouted as a junior, {'climbed' if x > 0 else 'fell'} {abs(x):,} spots to #{int(hs.rank[i]):,}."})
        from app.dynasty import ensure_money
        ensure_money(d)
        odds = d.risk()
        rc.fund_class(r["hs"], d.league, lambda p: odds[p.pid][0])
    if r["hs"].budget is None:
        r["hs"].budget = budget(d)
    return r


def _staff_knows(d, *bs) -> None:
    staff_ = scouting.coaches(d.league, d.seed, d.tid)
    for b in bs:
        b.regions = {"pit": staff_["pitching"]["region"], "bat": staff_["hitting"]["region"]}


def weekend_value(d) -> np.ndarray:
    """What the weekend just played is worth to each program's official visitors (config.phase9 VISIT_*): the same for everybody."""
    n = len(d.league.teams)
    home, diff = np.zeros(n, bool), np.zeros(n)
    for date, h, a, hr, ar, *_ in reversed(d.reg_games):
        if date < d.today - 7:
            break
        if date % 7 >= 4 and date < d.today:                              # Friday to Sunday (date 0 is a Monday)
            home[h] = True
            diff[h] += 1 if hr > ar else -1
    return np.where(home, c9.VISIT_HOME + c9.VISIT_WON * (diff > 0), c9.VISIT_ROAD)


def weekend(d) -> dict | None:
    """The coming weekend for the user's visitors: home or away, and against whom."""
    if d.stage != "regular":
        return None
    end = (int(d.today) // 7) * 7 + 7
    for i in d.my_games():
        g = d.schedule[i]
        if d.today <= g.date < end and g.date % 7 >= 4:
            at = g.home == d.tid
            return {"home": at, "opp": d.tname(g.away if at else g.home)}
    return {"home": False, "opp": None}


def name_players(d) -> None:
    """A new dynasty's players get full names from the same lists as recruits (the engine's drawn names are kept nowhere else), and homes."""
    scouting.settle_homes(d.league, d.seed)
    rng = rc.stream(d.seed, 0, 5)
    for p in d.league.players:
        p.name = rc.new_name(rng)


def shape_players(d) -> None:
    """A new dynasty's players take the positions that fit them (engine/positions.py)."""
    from engine import positions
    positions.shape(d.cfg, d.league, rc.stream(d.seed, 0, 6))


def _say(d, b, events: list) -> None:
    for e in events:
        if e["type"] == "showcase":
            x = b.events[e["k"]]
            find = sorted((i for i in x["ids"] if b.to[i] < 0), key=lambda i: -_read(d, b, int(i)))[:3]
            d.news.append({"date": d.date_now(), "text": f"{x['name']}: your assistant liked " + ", ".join(f"{pos_label(b.players[i])} {b.players[i].name} (#{int(b.rank[i]):,})" for i in find) + ". Open the showcase to see everyone he watched."})
            continue
        p = b.players[e["i"]]
        who = f"{b.stars[e['i']]}-star {pos_label(p)} {p.name} ({p.home[0]})"
        if e["type"] == "commit":
            d.news.append({"date": d.date_now(), "text": f"{who} commits to {d.tname(d.tid)}."})
        elif e["type"] == "waver":
            d.news.append({"date": d.date_now(), "text": f"{who} is having second thoughts" + (f": {d.tname(e['to'])} is in his ear" if e["to"] >= 0 else "") + ". You have a week to steady him."})
        elif e["type"] == "firm":
            d.news.append({"date": d.date_now(), "text": f"{who} is firm again on {d.tname(d.tid)}."})
        elif e["type"] == "reopen":
            d.news.append({"date": d.date_now(), "text": f"{who} reopens his recruitment and backs away from {d.tname(e['from'])}."})
        elif e["type"] == "opening":
            d.news.append({"date": d.date_now(), "text": f"{who} is wavering on {d.tname(e['to'])}. You can still flip him."})
        elif e["type"] == "lost":
            d.news.append({"date": d.date_now(), "text": f"{who} picks {d.tname(e['to'])} over you."})


def week(d) -> None:
    """One recruiting week (a Monday of the regular season)."""
    r = ensure(d)
    if r and not r["hs"].closed and r["hs"].week < r["hs"].weeks - 1:        # the last week is signing day, when the regular season ends
        r["hs"].budget = budget(d)
        x = weekend_value(d)
        if r.get("jr"):
            r["jr"].step()                                                # before the seniors: one week of hours for both
        _say(d, r["hs"], r["hs"].step(x))


def sign_class(d) -> None:
    """The regular season is over: signing day."""
    r = ensure(d)
    if r and not r["hs"].closed:
        b = r["hs"]
        b.budget = budget(d)
        while not b.closed:
            _say(d, b, b.step())
        if r.get("jr"):
            r["jr"].closed = True
        d.news.append({"date": d.date_now(), "text": f"Signing day: {b.signed_mine()} recruits sign with {d.tname(d.tid)}, class ranked #{class_rank(d, b)[d.tid]}."})


def open_portal(d) -> dict:
    """After Omaha: the leavers are final (no more persuading) and the portal opens."""
    if d.stage != "done":
        raise ValueError("the season is not over")
    r = ensure(d)
    if r is None:
        raise ValueError("this dynasty has no recruiting")
    if not r["hs"].closed:
        sign_class(d)
    if r["portal"] is None:
        plan, kept = d.off_plan(), {pid for pid, ok in d.persuade.items() if ok}
        if draft_day(d):                                                  # the signing deadline: each drafted signee turns pro or comes to school
            b = r["hs"]
            for i in dr.settle(r["draft"], b):
                if b.to[i] == d.tid:
                    x = r["draft"]["hs"][i]
                    d.news.append({"date": d.date_now(), "text": f"{pos_label(b.players[i])} {b.players[i].name} signs with the {x['club']} (round {x['round']}) and will not come to {d.tname(d.tid)}."})
            for i, x in r["draft"]["hs"].items():
                if b.to[i] == d.tid and not x["pro"]:
                    d.news.append({"date": d.date_now(), "text": f"{pos_label(b.players[i])} {b.players[i].name} turns down the {x['club']} (round {x['round']}) and is coming to {d.tname(d.tid)}."})
        need = rc.openings(d.league, plan, r["hs"].signees(), kept)
        r["portal"] = rc.portal_board(d.cfg, d.league, d.seed, d.year, d.tid, rc.entrants(d.league, plan, kept), need)
        r["portal"].budget = budget(d)
        if r["hs"].funds is not None:
            rc.fund_portal(r["portal"], d.league, lambda p: float((plan[p.pid]["stays"] or p.pid in kept) and p.year != "5th"), r["hs"])
    return r


def draft_day(d) -> dict | None:
    """The draft, held once the season is over and before the portal opens. None for a class recruited before the draft existed."""
    r = boards(d)
    if d.stage != "done" or not r or not r["hs"].closed or d.camp_open():
        return None
    if r.get("draft") is None:
        if r["portal"] is not None or r["hs"].funds is None:
            return None
        r["draft"] = dr.run(d.league, d.off_plan(), r["hs"], rc.stream(d.seed, d.year, 8))
    return r["draft"]


def draft_json(d) -> dict:
    """Draft day as the screen reads it: every pick in order, the user's own players and signees, and what NIL would do."""
    x = draft_day(d)
    if x is None:
        return {"open": False}
    b, plan = boards(d)["hs"], d.off_plan()
    picks = [[p["pick"], p["round"], p["club"], p["kind"], p["name"], ("LHP" if p["throws"] == "L" else "RHP") if p["side"] == "pit" else POS_LABEL.get(p["pos"], p["pos"].upper()), p["tid"], p["year"],
              p["signed"] if p["kind"] != "HS" or x["settled"] else None, d.tname(p["tid"]) if p["tid"] >= 0 else ""] for p in x["picks"]]
    left = nil_left(d)
    mine = []
    for p in x["picks"]:
        if p["tid"] != d.tid:
            continue
        o = {"pick": p["pick"], "round": p["round"], "club": p["club"], "name": p["name"], "kind": p["kind"], "year": p["year"]}
        if p["kind"] == "HS":
            i, h = p["i"], x["hs"][p["i"]]
            o.update(i=i, nil=h["nil"], bonus=dr.slot(h["round"]), deal=float(b.deal[i, 1]), odds=round(100 * dr.chance(b, i, h["round"], h["nil"])), pro=h.get("pro"), stars=int(b.stars[i]))
        else:
            o["pro"] = not plan[p["pid"]]["stays"]
        mine.append(o)
    return {"open": True, "settled": x["settled"], "picks": picks, "mine": mine, "nil_left": round(left), "rounds": c9.DRAFT_ROUNDS}


def nil_left(d) -> float:
    r = boards(d)
    return budget(d)["nil"] - sum(x["nil"] for i, x in r["draft"]["hs"].items() if r["hs"].to[i] == d.tid and not r["draft"]["settled"])


def draft_nil(d, i: int, nil: float) -> dict:
    """More NIL for a drafted signee, if he comes to school (it is spent only then)."""
    x = draft_day(d)
    if x is None or x["settled"]:
        raise ValueError("the signing deadline has passed")
    if i not in x["hs"] or boards(d)["hs"].to[i] != d.tid:
        raise ValueError("he is not your signee")
    if nil < 0 or nil > nil_left(d) + x["hs"][i]["nil"] + 1:
        raise ValueError(f"the collective has ${max(nil_left(d) + x['hs'][i]['nil'], 0):,.0f} left")
    x["hs"][i]["nil"] = float(nil)
    return draft_json(d)


def portal_week(d) -> None:
    r = boards(d)
    if not r or r["portal"] is None:
        raise ValueError("the portal is not open")
    _say(d, r["portal"], r["portal"].step())


def finish(d, plan: dict, kept: set, rng, records: dict) -> dict:
    """The offseason's arrivals (called by Dynasty.begin_offseason): both boards close and everyone reports."""
    r = open_portal(d)
    po, hs = r["portal"], r["hs"]
    while not po.closed:
        po.step()
    rc.write_deals((hs, po), d.league)
    for b in (hs, po):
        for i, o in b.offers.items():                                    # a class from before the staffs had budgets: the user's offers still stand
            if b.to[i] == d.tid and b.players[i].money is None:
                b.players[i].money = {"sch": o["sch"], "rev": None, "nil": o["nil"], "in_state": b.players[i].home[0] == rc.fixed()["state"][d.tid]}
    went = {int(p.uid): int(po.to[i]) for i, p in enumerate(po.players) if p is not None and p.uid >= 0}
    ranks = {"hs": class_rank(d, hs)[d.tid], "portal": class_rank(d, po)[d.tid]}
    rc.season_over(d.league, records)
    info = rc.run_offseason(d.cfg, d.league, plan, hs, po, rng, kept=kept, hold={d.tid})
    scouting.move_pipelines(d.league)
    rng2 = rc.stream(d.seed, d.year, 10)
    _coach_track(d, (hs, po))
    lower.after(d.league, hs, po, rng2, d.year, d.tid)
    d.juniors = r.get("jr")
    if d.juniors is not None:
        d.juniors.sib = None
    info["coaches"] = scouting.coaches_move(d.league, d.seed, d.year)
    info["class_rank"] = ranks
    info["went"] = went
    d.recruit = None
    from app import history
    a = history.of(d)["alumni"]
    fix = []
    for x in info["teams"][d.tid]["left"]:
        t = went.get(int(x[0]))
        why = x[5] if t is None else f"Transferred to {d.tname(t)}" if t >= 0 else "Left Division I"
        fix.append((*x[:5], why))
        if t is not None and int(x[0]) in a:
            a[int(x[0])]["exit"] = why
    info["teams"][d.tid]["left"] = fix
    return info


def budget(d) -> dict:
    """What the user can promise newcomers: the pools less the deals of the players expected back (in season, each player's deal
    times his odds of returning; after Omaha, the players who are staying) and, in the portal, less the signed class's."""
    from app.dynasty import ensure_money
    ensure_money(d)
    m = d.league.money["teams"][d.tid]
    ps = d.team.batters + staff(d.team)
    if d.stage == "done":
        plan = d.off_plan()
        back = {p.pid: float((plan[p.pid]["stays"] or bool(d.persuade.get(p.pid))) and p.year != "5th") for p in ps}
    else:
        back = {k: v[0] for k, v in d.risk().items()}
    sch = m["eq"] - sum(p.money["sch"] * back[p.pid] for p in ps if p.money)
    nil = m["nil"] * phase8.NIL_COMMIT - sum(p.money["nil"] * back[p.pid] for p in ps if p.money)
    r = boards(d)
    if d.stage == "done" and r:
        b = r["hs"]
        for i in b.mine():
            if b.pro[i]:
                continue
            o = b.offers.get(i)
            sch -= float(b.deal[i, 0]) if b.funds is not None else o["sch"] if o else float(b.ask[i])
            nil -= float(b.deal[i, 1]) if b.funds is not None else o["nil"] if o else 0.0
    return {"sch": round(max(sch, 0.0), 2), "nil": round(max(nil, 0.0), -2)}


# ---- what the screens read -------------------------------------------------------------------------------------------------------
def pos_label(p) -> str:
    if p.side == "pit":
        return ("LHP" if p.throws == "L" else "RHP")
    return POS_LABEL.get(p.pos, p.pos.upper())


def class_rank(d, b) -> dict:
    """tid -> rank of its class: the sum of its best ten signees' star points."""
    pts = {t.tid: 0.0 for t in d.league.teams}
    per = {}
    for i in np.nonzero(b.to >= 0)[0]:
        per.setdefault(int(b.to[i]), []).append(1.6 ** float(b.stars[i]) * (1.0 + 0.5 * (1 - b.rank[i] / len(b.players))))
    for t, x in per.items():
        pts[t] = sum(sorted(x, reverse=True)[:10])
    order = sorted(pts, key=lambda t: (-pts[t], t))
    return {t: k + 1 for k, t in enumerate(order)}


def _keys(p) -> list:
    return [k for k in (BAT_RATINGS if p.side == "bat" else PIT_RATINGS) if k in p.ratings and k != "hold"]


def _watcher(b, i: int, staff_: dict | None) -> dict | None:
    return scouting.watcher(staff_, b.players[i], int(b.src[i])) if staff_ and b.src[i] else None


def _eyes(d) -> dict:
    return scouting.coaches(d.league, d.seed, d.tid)


def _read(d, b, i: int) -> float:
    """How good the reports on him are: the middle of his key ranges against the pool's rank."""
    r = ranges(b, i, _eyes(d))
    key = ("contact", "power", "eye", "speed") if b.players[i].side == "bat" else ("stuff", "control", "movement")
    return float(np.mean([sum(r[k]["now"]) / 2 for k in key if k in r]))


def _coach_track(d, bs) -> None:
    """The user's signees have arrived and their true ratings are known: how each coach's reports held up, by rating."""
    st = _eyes(d)
    for b in bs:
        for i in b.mine():
            who = _watcher(b, i, st)
            if who is None or b.pro[i]:
                continue
            p = b.players[i]
            for k, v in ranges(b, i, st).items():
                t = who["track"].setdefault(f"{p.side}:{k}", [0, 0.0])
                t[0] += 1; t[1] += sum(v["now"]) / 2 - float(p.ratings[k])


def ranges(b, i: int, staff_: dict | None = None) -> dict:
    """rating -> {"now": [lo, hi], "pot": [lo, hi]}: what the coach sees. The center is off the truth by a fixed error of his own
    scouts, and the range closes in as they watch him."""
    from engine import roster
    p, clear = b.players[i], float(b.clear[i])
    pot = roster.potential(p)
    out = {}
    who = _watcher(b, i, staff_)
    for k, key in enumerate(_keys(p)):
        lean = who[p.side]["bias"] * clear if who and who[p.side]["rating"] == key else 0.0
        eye = 1.0 + (who["eye"] - 1.0) * clear if who else 1.0
        def band(x, err, wide):
            h = max(c9.FOG_MIN, c9.FOG["portal" if b.kind == "portal" else "hs"] * (1 - clear)) * wide
            m = x + lean + float(np.clip(err, -2, 2)) * c9.FOG_ERROR * h * eye
            return [int(np.clip(round(m - h), 20, 80)), int(np.clip(round(m + h), 20, 80))]
        out[key] = {"now": band(p.ratings[key], b.err_now[i, k], 1.0), "pot": band(pot.get(key, p.ratings[key]), b.err_pot[i, k], c9.FOG_POTENTIAL)}
    return out


def _aid(b, i: int, j: int) -> dict | None:
    """What a school has offered him: the user's offer, or its staff's."""
    if not b.offered[i, j]:
        return None
    if j == 0 and i in b.offers:
        return {"sch": b.offers[i]["sch"], "nil": b.offers[i]["nil"]}
    return None if b.funds is None else {"sch": round(float(b.staff_offer[i, j, 0]), 2), "nil": round(float(b.staff_offer[i, j, 1]))}


def _race(d, b, i: int) -> list:
    """The schools in it, the leader first, each with its interest against the leader's (100)."""
    t = b.total()[i]
    c = b._counts()[i]
    c[0] = True if b.to[i] == d.tid or b.offered[i, 0] or b.points[i, 0] > 0 or b.on_list[i] else False
    top = t[c].max()
    done = b.week / max(b.weeks, 1)
    keep = 8 if done < 0.35 else 5 if done < 0.65 else 3
    out = []
    for j in sorted(np.nonzero(c)[0], key=lambda j: -t[j]):
        s = int(b.cand[i, j])
        out.append({"tid": s, "team": d.tname(s), "abbr": d.tabbr(s), "me": s == d.tid, "interest": int(round(100 * float(np.exp((t[j] - top) / 1.4)))), "offered": bool(b.offered[i, j]), "aid": _aid(b, i, int(j))})
    mine = [x for x in out if x["me"]]
    cut = out[:keep]
    return cut + [x for x in mine if x not in cut]


def _stage(b, i: int) -> str:
    if b.kind == "jr":
        return "Junior"
    if b.pro[i]:
        return "Turned pro"
    if b.to[i] >= 0:
        return "Signed" if b.closed else "Committed"
    if b.closed:
        return "Unsigned"
    done = b.week / max(b.weeks, 1)
    return "Open" if b.week == 0 else "Top 8" if done < 0.35 else "Top 5" if done < 0.65 else "Top 3"


def row(d, b, i: int, race=None) -> dict:
    p = b.players[i]
    race = _race(d, b, i) if race is None else race
    me = next((x for x in race if x["me"]), None)
    r = ranges(b, i, _eyes(d))
    pl = b.plan.get(i)
    return {"i": int(i), "name": p.name, "side": p.side, "pos": pos_label(p), "role": "" if p.side == "bat" else "Starter" if p.starter else "Reliever",
            "hand": p.throws if p.side == "pit" else f"{p.bats}/{p.throws}", "year": "HS" if b.kind != "portal" else p.year,
            "home": p.home[0], "miles": int(round(float(b.miles_me[i]), -1)), "stars": int(b.stars[i]), "rank": int(b.rank[i]),
            "ratings": {k: v["now"] for k, v in r.items()}, "scouted": int(round(100 * float(b.clear[i]))),
            "from": None if b.kind != "portal" else FROM.get(getattr(p, "level", None)) or ("Junior college" if p.uid < 0 else d.tname(p.team)), "story": getattr(p, "story", None),
            "waver": bool(b.waver[i]), "reopened": int(b.reopened[i]), "pro": bool(b.pro[i]), "jump": int(b.jump[i]), "ranks": [int(x) for x in b.opin[i]], "pipe": round(float(_pipes(d)[int(b.home_i[i])]), 2) if b.kind != "portal" else 0.0,
            "stage": _stage(b, i), "leader": race[0] if race else None, "me": me, "place": next((k + 1 for k, x in enumerate(race) if x["me"]), None),
            "to": None if b.to[i] < 0 else {"tid": int(b.to[i]), "team": d.tname(int(b.to[i])), "me": int(b.to[i]) == d.tid},
            "offer": b.offers.get(i) and {"sch": b.offers[i]["sch"], "nil": b.offers[i]["nil"]}, "staff": bool(b.offered[i, 0]) and i not in b.offers and i not in b.plan,
            "plan": pl and {"acts": pl["acts"], "pitch": pl["pitch"]}, "hours": sum(c9.ACTIONS[a]["hours"] for a in pl["acts"]) if pl else 0,
            "wants": [LABEL[rc.CAT[b.top[i, k]]] if b.known[i, k] else None for k in range(3)]}


def _pipes(d) -> np.ndarray:
    return scouting.pipelines(d.league)[d.tid]


def staff_json(d) -> dict:
    """The user's coaches, what their reports have been worth, and the program's pipelines."""
    out = []
    for role, label in c9.COACHES:
        c = _eyes(d)[role]
        rows = [{"rating": k.split(":")[1], "side": k.split(":")[0], "n": n, "off": round(x / n, 1)} for k, (n, x) in sorted(c["track"].items()) if n >= 3]
        rows.sort(key=lambda r: -abs(r["off"]))
        n = max((v[0] for v in c["track"].values()), default=0)
        out.append({"role": label, "name": c["name"], "region": c["region"], "years": c["years"], "reports": n, "track": rows[:4]})
    from program.recruiting import places
    x, st = _pipes(d), places()["states"]
    order = [int(i) for i in np.argsort(-x, kind="stable") if x[i] >= 0.1][:10]
    n = {}
    for p in d.team.batters + staff(d.team):
        if getattr(p, "home", None):
            n[p.home[0]] = n.get(p.home[0], 0) + 1
    return {"coaches": out, "pipelines": [{"state": st[i], "strength": round(100 * float(x[i])), "players": n.get(st[i], 0)} for i in order], "home": rc.fixed()["state"][d.tid], "home_players": n.get(rc.fixed()["state"][d.tid], 0), "points": c9.PIPE_POINTS}


def send(d, k: int, on: bool) -> dict:
    r = boards(d)
    if not r or r["hs"].closed:
        raise ValueError("the board is not open")
    r["hs"].send(k, on)
    return head(d, r["hs"])


def _my_need(d, b) -> list:
    got = [0] * len(rc.BUCKETS)
    for i in b.mine():
        got[int(b.bucket[i])] += 1
    names = {"C": "Catchers", "1B": "First basemen", "2B": "Second basemen", "3B": "Third basemen", "SS": "Shortstops", "OF": "Outfielders", "P": "Pitchers"}
    return [{"key": k, "label": names[k], "need": int(b.start_need[d.tid, j]), "signed": got[j]} for j, k in enumerate(rc.BUCKETS)]


def head(d, b) -> dict:
    s, n = b.promised()
    bud = b.budget or (budget(d) if b.kind != "jr" else {"sch": 0.0, "nil": 0.0})
    rank = class_rank(d, b)
    return {"kind": b.kind, "week": int(b.week), "weeks": int(b.weeks), "closed": b.closed, "hours": {"total": b.my_hours(), "used": b.used_hours()}, "assist": b.assist,
            "weekend": weekend(d) if b.kind == "hs" and not b.closed else None, "visitors": sum("visit" in p["acts"] for p in b.plan.values()), "visitors_max": c9.VISITORS_MAX,
            "events": [{"k": k, "week": e["week"], "name": e["name"], "who": {"pit": "Pitchers", "bat": "Hitters", "all": "Everyone"}[e["who"]], "where": ", ".join(e["regions"]) if len(e["regions"]) < 4 else "National",
                        "open": e["open"], "n": len(e["ids"]), "sent": e["sent"], "done": e["done"], "past": e["week"] <= b.week, "next": e["week"] == b.week + 1} for k, e in enumerate(b.events)], "event_hours": c9.SHOWCASE_HOURS,
            "early": list(c9.EARLY_ACTIONS) if b.kind == "jr" else None, "services": [{"name": x["name"], "about": x["about"]} for x in c9.SERVICES] if b.kind != "portal" else [],
            "budget": {"sch": bud["sch"], "sch_used": round(s, 2), "nil": bud["nil"], "nil_used": round(n)}, "need": _my_need(d, b), "signed": b.signed_mine(), "class_max": c9.CLASS_MAX,
            "class_rank": rank[d.tid] if (b.to == d.tid).any() else None, "targets": len(b.plan), "max_targets": c9.MAX_TARGETS, "visit_week": b.visit_week,
            "actions": [{"key": k, "label": a["label"], "hours": a["hours"], "tip": a["tip"]} for k, a in c9.ACTIONS.items()], "cap": int(c9.RECRUIT_CAP * (c9.PORTAL_PACE if b.kind == "portal" else 1))}


def board_json(d, kind: str = "hs", view: str = "all", pos: str = "", stars: int = 0, state: str = "", q: str = "", sort: str = "rank", page: int = 0, event: int = -1, taken: bool = False) -> dict:
    """A page of the board. view: all (still available), targets (the user's work, offers and his staff's), class (signed with him)."""
    r = ensure(d) if d.stage != "done" else boards(d) or ensure(d)
    b = r and r.get(kind)
    if not b:
        return {"open": False, "kind": kind}
    n = len(b.players)
    here = np.array([p is not None for p in b.players])
    m = here.copy()
    if view == "class":
        m = b.to == d.tid
    elif view == "targets":
        m = np.zeros(n, bool)
        m[list(b.plan) + list(b.offers)] = True
        m |= b.offered[:, 0]
        m &= (b.to < 0) | (b.to == d.tid) | np.isin(np.arange(n), list(b.plan) + list(b.offers))
    else:
        m = here & (b.to < 0) if not b.closed and not taken else here & (b.to != d.tid) if taken else m
        if b.kind == "portal":
            m &= np.array([p is not None and p.team != d.tid for p in b.players])
    if pos:
        want = {"C": {"c"}, "1B": {"1b"}, "2B": {"2b"}, "3B": {"3b"}, "SS": {"ss"}, "IF": {"1b", "2b", "3b", "ss"}, "OF": {"lf", "cf", "rf"}}
        if pos in want:
            m &= np.array([p is not None and p.side == "bat" and p.pos in want[pos] for p in b.players])
        elif pos in ("P", "SP", "RP", "LHP"):
            m &= np.array([p is not None and p.side == "pit" and (pos == "P" or (pos == "SP" and bool(p.starter)) or (pos == "RP" and not p.starter) or (pos == "LHP" and p.throws == "L")) for p in b.players])
    if 0 <= event < len(b.events):
        x = np.zeros(n, bool); x[b.events[event]["ids"]] = True
        m &= x
    if stars:
        m &= b.stars >= int(stars)
    if state:
        m &= np.array([p is not None and p.home[0] == state.upper() for p in b.players])
    if q:
        m &= np.array([p is not None and q.lower() in p.name.lower() for p in b.players])
    ids = np.nonzero(m)[0]
    if sort == "near":
        key = b.miles_me
    elif sort == "reports":                                              # by what the user's own coaches saw, not the services
        key = np.full(n, np.inf)
        for i in np.nonzero(m & (b.clear > 0))[0]:
            key[i] = -_read(d, b, int(i))
    elif sort == "gems":                                                  # the services disagree the most about them
        o = np.log(b.opin.astype(float)) if b.opin.shape[1] else np.zeros((n, 1))
        key = -(o.max(axis=1) - o.min(axis=1)) + np.where(o.min(axis=1) < np.log(n / 5), 0.0, 50.0)
    elif sort == "interest":
        t = b.total()
        rest = np.where(np.arange(t.shape[1])[None, :] == 0, -np.inf, t).max(axis=1)
        key = b.rank if b.kind == "jr" else b.rank + 10000.0 * (t[:, 0] + c9.OFFER_POINTS * ~b.offered[:, 0] < rest - 1.0)      # the best players first among those within reach
    else:
        key = b.rank
    ids = ids[np.argsort(np.asarray(key, float)[ids], kind="stable")]
    if view == "targets":
        ids = np.array(sorted(ids, key=lambda i: (0 if i in b.plan or i in b.offers else 1, b.rank[i])), int)
    page = max(int(page), 0)
    rows = [row(d, b, int(i)) for i in ids[page * ROWS:(page + 1) * ROWS]]
    return dict(head(d, b), open=True, view=view, total=int(len(ids)), page=page, pages=int(np.ceil(len(ids) / ROWS)), rows=rows, states=sorted({p.home[0] for p in b.players if p is not None}))


def recruit_json(d, kind: str, i: int) -> dict:
    """One recruit's card: ranges now and projected, what he wants, the race, how each pitch would land, his asks."""
    r = boards(d)
    b = r and r.get(kind)
    if not b or not 0 <= i < len(b.players) or b.players[i] is None:
        raise ValueError("no such recruit")
    p = b.players[i]
    race = _race(d, b, i)
    card = schools.report_card(d.tid, schools.omaha_grades(d.league.teams).get(d.tid))["grades"]
    from config.report_cards import GRADES

    def letter(v):
        return GRADES[int(round((1 - float(np.clip(v, 0, 1))) * (len(GRADES) - 1)))]
    known = {rc.CAT[b.top[i, k]] for k in range(3) if b.known[i, k]}
    pitches = []
    for k, cat in enumerate(rc.CAT):
        g = letter(b.near_me[i]) if k == rc.PROX else letter(b.pt_me[i]) if k == rc.PT else letter(b.g[d.tid, k])
        pitches.append({"key": cat, "label": LABEL[cat], "grade": g, "wants": cat in known, "rank": GRADES.index(g)})
    pitches.sort(key=lambda x: (not x["wants"], x["rank"], x["label"]))
    line = None
    if p.uid >= 0 and kind == "portal":
        from app.dynasty import _bat_stats, _pit_stats
        line = _bat_stats(d.bstats[p.pid]) if p.side == "bat" else _pit_stats(d.pstats[p.pid])
    if getattr(p, "level", None):
        line = lower.season_line(d.cfg, d.league, p, rc.stream(d.seed, d.year, 11, i))
    b.budget = b.budget or (budget(d) if kind != "jr" else {"sch": 0.0, "nil": 0.0})
    sch, nil = b.promised()
    mine = b.offers.get(i, {"sch": 0.0, "nil": 0.0})
    left = {"sch": round(b.budget["sch"] - sch + mine["sch"], 2), "nil": round(b.budget["nil"] - nil + mine["nil"])}
    return dict(row(d, b, i, race), ranges=ranges(b, i, _eyes(d)), race=race, pitches=pitches, ask={"sch": float(b.ask[i]), "nil": float(b.nil_ask[i])}, left=left, visited=bool(b.visited[i, 0]),
                watched=(lambda w: w and {"name": w["name"], "role": dict(c9.COACHES)[w["role"]]})(_watcher(b, i, _eyes(d))), shows=bool(b.shows[i]) or b.clear[i] < 0.2,
                visits_open=b.week + 1 >= b.visit_week, line=line, passed=i in b.passed, done={a: b.done_acts.get((i, a), 0) for a in c9.ACTIONS}, steps=list(c9.OFFER_STEPS), head=head(d, b))


def act(d, kind: str, i: int, what: str, acts=None, pitch=None, sch: float = 0.0, nil: float = 0.0) -> dict:
    """The user's order on a recruit: work (weekly actions), offer, withdraw, drop."""
    r = boards(d)
    b = r and r.get(kind)
    if not b:
        raise ValueError("the board is not open")
    if what == "work":
        b.order(i, acts or [], pitch)
        b.passed.discard(i)
    elif what == "offer":
        b.budget = budget(d)
        b.offer(i, float(sch), float(nil))
    elif what == "withdraw":
        b._check(i)
        if b.to[i] == d.tid:
            raise ValueError("he has committed")
        b.withdraw(i)
    elif what == "drop":
        b.drop(i)
    else:
        raise ValueError("no such order")
    return recruit_json(d, kind, i)


def portal_state(d) -> str | None:
    """After Omaha: None (no recruiting in this dynasty), "closed" (not open yet), "open", "done"."""
    if not active(d) or d.stage != "done" or d.camp_open():
        return None
    r = boards(d)
    po = r and r["portal"]
    return "closed" if po is None else "done" if po.closed else "open"


def hub_json(d) -> dict | None:
    """The hub's recruiting card."""
    r = boards(d)
    if not active(d) or d.camp_open():
        return None
    if r is None:
        return {"ready": False}
    b = r["portal"] or r["hs"]
    h = head(d, b)
    return {"ready": True, "kind": b.kind, "week": h["week"], "weeks": h["weeks"], "closed": h["closed"], "hours": h["hours"], "signed": h["signed"], "need": sum(x["need"] for x in h["need"]), "class_rank": h["class_rank"], "targets": h["targets"]}


def movers(d, uids: set) -> list:
    """The returning players who changed the most over the offseason, for the news: at most two breakouts and two steps back."""
    from app.dynasty import _dev_json
    rows = []
    for p in d.team.batters + staff(d.team):
        dv = _dev_json(p) if p.uid in uids else None
        if dv and dv["last"]:
            x = sum(dv["last"].values()) / len(dv["last"])
            best = (max if x > 0 else min)(dv["last"], key=lambda k: dv["last"][k])
            rows.append((x, p.uid, p, best, dv["last"][best]))
    rows.sort(key=lambda r: (r[0], r[1]))
    name = lambda k: k.replace("_", " ").replace("avoid k", "avoiding strikeouts")
    up = [f"Breakout: {p.year} {pos_label(p)} {p.name} came back much better, up {v:.0f} in {name(k)}." for x, _, p, k, v in rows[::-1][:2] if x >= MOVER]
    down = [f"Step back: {p.year} {pos_label(p)} {p.name} lost ground over the offseason, down {-v:.0f} in {name(k)}." for x, _, p, k, v in rows[:2] if x <= -MOVER]
    return up + down
