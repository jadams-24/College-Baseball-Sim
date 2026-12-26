"""Junior college and D2 (Phase 9, Install 9B, 2026-12-25): the players Division I left behind. The best recruits nobody signed go to
junior college, the best players the portal left out go to D2. They play and develop there like everyone, and the ones who get good
enough come back into the portal. A light world: people and their talent, no teams or games (the spec's full D2 and junior college
seasons belong to career mode). Kept in league.lower.
"""
from __future__ import annotations

import copy

import numpy as np

from config import phase8, phase9 as c9
from config.phase2 import RATES


def people(league) -> list:
    """[{"p": player, "level": "juco" or "d2", "years": seasons there, "story": where the user knows him from}]"""
    if getattr(league, "lower", None) is None:
        league.lower = []
    return league.lower


def _older(scale, p, rng) -> None:
    """One season there: his class's mean gain, his own rate and luck, as in Division I (engine/roster.py _develop)."""
    from engine import roster
    from engine.roster import CLASSES, _class_mean, _dev_sd, _set_z, _Tools
    side = p.side
    noise = _dev_sd(scale, side, "year") * rng.standard_normal(len(RATES))
    _set_z(scale, p, np.asarray(p.z, float) + _class_mean(side)[p.year] + (p.dev if getattr(p, "dev", None) is not None else 0.0) + noise)
    p.z = np.asarray(p.z, float)
    p.ratings = {k: round(float(v), 3) for k, v in p.ratings.items()}
    p.year = CLASSES[CLASSES.index(p.year) + 1]


def returning(league, rng) -> list:
    """The ones who enter this year's portal: copies as they are after this season, each knowing his level and his story."""
    from engine.ratings import RatingScale
    from program.recruiting import raw_value
    scale, out = RatingScale(), []
    for level, most in c9.LOWER_BACK.items():
        seen = []
        for k, x in enumerate(people(league)):
            if x["level"] != level or (level == "juco" and x["years"] < 2 and rng.random() < 1 - c9.JUCO_CLASS["So"]):
                continue
            q = copy.copy(x["p"])
            q.ratings, q.hidden, q.last_dev = dict(q.ratings), dict(q.hidden), None
            q.level, q.story, q.lower_k = level, x["story"], k
            if q.uid < 0:                                                 # a D1 transfer develops when he arrives (engine/roster.py apply_recruited)
                _older(scale, q, rng)
            seen.append(q)
        for side in ("bat", "pit"):
            ps = sorted((q for q in seen if q.side == side), key=lambda q: -float(raw_value(side, q.z)))
            out += ps[:most // 2]
    return out


def after(league, hs, portal, rng, year: int, me: int) -> None:
    """The offseason is over: those who signed are gone, the rest play on until their time is up, and this year's leftovers join them."""
    from engine.ratings import RatingScale
    from engine.roster import CLASSES
    scale, stay = RatingScale(), []
    gone = {p.lower_k for i, p in enumerate(portal.players) if p is not None and getattr(p, "lower_k", None) is not None and portal.to[i] >= 0}
    for k, x in enumerate(people(league)):
        if k in gone or x["p"].year in CLASSES[-2:] or (x["level"] == "juco" and x["years"] >= 2):
            continue
        _older(scale, x["p"], rng)
        x["years"] += 1
        stay.append(x)
    for b, level, most in ((hs, "juco", c9.LOWER_JUCO), (portal, "d2", c9.LOWER_D2)):
        left = [i for i, p in enumerate(b.players) if p is not None and b.to[i] < 0 and not b.pro[i] and p.year in CLASSES[:3] and getattr(p, "lower_k", None) is None
                and (p.uid >= 0) == (level == "d2") and not getattr(p, "walk_on", False)]
        for i in sorted(left, key=lambda i: -b.v[i])[:most]:
            p = b.players[i]
            knew = i in b.passed or b.points[i, 0] > 0 or i in b.offers
            story = f"You recruited him in Year {year}" if knew and level == "juco" else f"Played for you in Year {year}" if level == "d2" and p.team == me else None
            q = copy.copy(p)
            q.ratings, q.hidden, q.money = dict(p.ratings), dict(p.hidden), None
            if q.uid >= 0:                                                # his D1 season counts before he moves down
                _older(scale, q, rng)
            stay.append({"p": q, "level": level, "years": 1, "story": story})
    league.lower = stay


def season_line(cfg, league, p, rng) -> dict:
    """Last season's numbers there, from his own rates against that level's opposition."""
    from engine.matchup import matchup_probs
    opp = np.array([c9.LOWER_OPP.get(k, 0.0) for k in RATES])
    zero = np.zeros(len(RATES))
    z = np.asarray(p.z, float)
    if p.side == "bat":
        q = matchup_probs(cfg, z, np.array([-c9.LOWER_OPP["K"], opp[1], opp[2], opp[3], 0, 0])[:len(RATES)] if RATES[0] == "K" else zero, league.location)
    else:
        q = matchup_probs(cfg, np.array([c9.LOWER_OPP["K"], -opp[1], -opp[2], -opp[3], 0, 0])[:len(RATES)] if RATES[0] == "K" else zero, z, league.location)
    ks = sorted(q)
    pa = int(rng.integers(150, 231)) if p.side == "bat" else int(rng.integers(210, 331) if p.starter else rng.integers(90, 151))
    x = dict(zip(ks, rng.multinomial(pa, np.array([q[k] for k in ks]) / sum(q.values()))))
    h, bb = int(x["1B"] + x["2B"] + x["3B"] + x["HR"]), int(x["BB"])
    if p.side == "bat":
        ab = pa - bb - int(x["HBP"])
        tb = h + int(x["2B"]) + 2 * int(x["3B"]) + 3 * int(x["HR"])
        obp = (h + bb + int(x["HBP"])) / pa
        return {"pa": pa, "avg": round(h / ab, 3), "hr": int(x["HR"]), "ops": round(obp + tb / ab, 3), "k": int(x["K"]), "bb": bb}
    outs = int(x["K"] + x["OUT"])
    runs = 0.47 * int(x["1B"]) + 0.77 * int(x["2B"]) + 1.05 * int(x["3B"]) + 1.4 * int(x["HR"]) + 0.33 * (bb + int(x["HBP"])) - 0.10 * outs      # linear weights around the average (MLB values, GUESS here)
    era = max(9 * (runs + 0.19 * pa * 0.72) / (outs / 3), 0.4)
    return {"era": round(float(era), 2), "ip": f"{outs // 3}.{outs % 3}", "k": int(x["K"]), "bb": bb, "h": h, "bf": pa}
