"""Phase 8 money pools: one roster budget per program, as bookkeeping (owner decision 2026-11-26; spec Section 6).

Three pools per program and year (config.phase8, money section):
  scholarship   equivalents (full scholarships' worth) the school funds; dollars = each player's % x his cost of
                attendance (in-state or out-of-state at a public school, one price at a private one)
  revenue share the athletic director's baseball allocation, dollars (zero at the opt-outs)
  NIL           the collective's yearly capacity, dollars; commitments to players come out of it; not the school's
                money and outside the cap
Each player on a roster carries a deal, `p.money` = {"sch": share of a scholarship, "rev": revenue share $, "nil": NIL
commitment $, "in_state": bool}. A returning player keeps his deal; leavers free theirs; newcomers are paid from what
is free, by value (a recruit gets the scholarship and NIL he signed for: program/recruiting.py). Winning moves the revenue share and the collective from year to year.

Bookkeeping only: nothing here is read by the game engine, the schedule, the offseason or any gated row, and it draws
from its own keyed streams (seed, uid), so games and rosters are identical with it on or off (tests/test_money.py).
Raises and NIL that falls through are later work.
"""
from __future__ import annotations

import csv
import functools
import zipfile
from pathlib import Path
from statistics import NormalDist

import numpy as np

from config import phase8

ROOT = Path(__file__).resolve().parents[1]
SCHOOLS = ROOT / "data" / "schools" / "schools.csv"
CARDS = ROOT / "data" / "schools" / "report_cards.csv"
HD = ROOT / "data" / "ipeds" / "HD2024.zip"
IN_STATE = ROOT / "data" / "phase8_11" / "in_state_share_by_school_state_2025.csv"
STREAM = 9                      # spawn-key tag of the money streams (in-state draws), apart from every other stream


def _pct(values: dict) -> dict:
    """Mid-rank percentile of each key's value among the dict's values (0 to 1)."""
    keys = sorted(values, key=lambda k: (values[k], k))
    n = len(keys)
    return {k: (i + phase8.ONE_HALF) / n for i, k in enumerate(keys)}


@functools.lru_cache(maxsize=1)
def schools() -> dict:
    """tid -> {"tier", "conference", "state", "public", "budget_pct", "nil_q", "opt_in", "in_state_p"}: the fixed
    inputs of every program's pools (data/schools, IPEDS HD2024, the 2025 roster in-state shares)."""
    rows = {int(r["tid"]): r for r in csv.DictReader(SCHOOLS.open())}
    cards = {int(r["tid"]): r for r in csv.DictReader(CARDS.open())}
    control = {}
    with zipfile.ZipFile(HD) as z:
        name = next(n for n in z.namelist() if n.lower().endswith(".csv"))
        with z.open(name) as f:
            for r in csv.DictReader(line.decode("latin-1") for line in f):
                r = {k.lstrip("﻿").lstrip("ï»¿"): v for k, v in r.items()}
                control[r["UNITID"]] = r["CONTROL"]
    share = {}
    for r in csv.DictReader(IN_STATE.open()):
        share[(r["school_state"], r["tier"])] = float(r["in_state_share_pooled"])
    out = {}
    exp = {}
    for tid, r in rows.items():
        c = cards.get(tid, {})
        e = c.get("baseball_expenses_2024_25") or ""
        exp[tid] = float(e) if e else None
    for tier in ("p4", "mid", "low"):
        ids = [t for t, r in rows.items() if r["tier"] == tier]
        known = sorted(exp[t] for t in ids if exp[t] is not None)
        med = known[len(known) // 2] if known else 0.0
        bp = _pct({t: exp[t] if exp[t] is not None else med for t in ids})
        score = lambda t, k: float(cards.get(t, {}).get(f"{k}_score") or 0.0)
        bq, fq = _pct({t: score(t, "brand_exposure") for t in ids}), _pct({t: score(t, "facilities") for t in ids})
        for t in ids:
            out[t] = {"tier": tier, "conference": rows[t]["conference"], "state": rows[t]["state"],
                      "public": control.get(rows[t]["unitid"], "1") == "1", "budget_pct": bp[t],
                      "nil_q": (bq[t] + fq[t]) / 2, "budget_eada": exp[t] if exp[t] is not None else med, "opt_in": True,
                      "in_state_p": share.get((rows[t]["state"], tier), share.get((rows[t]["state"], "all"), phase8.IN_STATE_DEFAULT))}
    for conf, n in phase8.OPT_OUTS.items():                      # the conference's lowest EADA budgets (GUESS: who)
        members = sorted((t for t in out if out[t]["conference"] == conf), key=lambda t: (out[t]["budget_eada"], t))
        for t in members[:n]:
            out[t]["opt_in"] = False
    return out


def _coa(info: dict, in_state: bool, year: int) -> float:
    base = phase8.COA["private"] if not info["public"] else phase8.COA["public_in" if in_state else "public_out"]
    return base * (1 + phase8.COA_GROWTH) ** (year - 1)


def _targets(info: dict, rec: dict | None) -> dict:
    """A program's pools before smoothing: scholarship equivalents (fixed), revenue share and NIL capacity this year."""
    tier, p = info["tier"], info["budget_pct"]
    lo, slope = phase8.SCHOLARSHIP_EQ[tier]
    eq = min(lo + slope * p, phase8.ROSTER_CEILING)
    if not info["opt_in"]:
        eq = min(eq, phase8.OLD_LIMIT)
    if tier == "p4":
        rev = phase8.REV_SHARE["p4"] * p ** phase8.REV_SHARE_POWER
    elif tier == "mid":
        rev = phase8.REV_SHARE["mid"] * max(p - phase8.ONE_HALF, 0.0) / phase8.ONE_HALF
    else:
        rev = float(phase8.REV_SHARE["low"])
    if not info["opt_in"]:
        rev = 0.0
    nil = phase8.NIL_BASE[tier] * (phase8.NIL_SPREAD[0] + phase8.NIL_SPREAD[1] * info["nil_q"])
    if rec:
        g = rec["w"] + rec["l"]
        wp = rec["w"] / g if g else phase8.ONE_HALF
        for k in ("rev", "nil"):
            m = (1 + phase8.WIN_SLOPE[k] * (wp - phase8.ONE_HALF)) * phase8.POST_BONUS[k].get(rec.get("reach"), 1.0)
            if k == "rev":
                rev *= m
            else:
                nil *= m
    return {"eq": round(eq, 1), "rev": rev, "nil": nil}


def paid(p) -> bool:
    """He has a full deal: a recruit who just signed still waits for his share of the revenue (rev None)."""
    return getattr(p, "money", None) is not None and p.money["rev"] is not None


def roster(t) -> list:
    return list(t.batters) + list(t.weekend_sp) + list(t.midweek_sp) + list(t.relievers)


def _value_z(cfg, league) -> dict:
    """pid -> normal score of his pro value: engine.roster run_draft's percentile within his side, no noise."""
    from engine.roster import _bat_value, _PIT_QUALITY
    nd, z = NormalDist(), {}
    for side, value in (("bat", lambda p: _bat_value(cfg, p)), ("pit", _PIT_QUALITY)):
        pool = sorted((p for p in league.players if p.side == side), key=lambda p: (value(p), p.pid))
        for k, p in enumerate(pool):
            z[p.uid] = nd.inv_cdf((k + phase8.ONE_HALF) / len(pool))
    return z


def _in_state(seed: int, uid: int, p_in: float) -> bool:
    g = np.random.Generator(np.random.PCG64(np.random.SeedSequence(entropy=int(seed), spawn_key=(STREAM, int(uid)))))
    return bool(g.random() < p_in)


def _scholarships(weights: list, total: float) -> list:
    """Shares of a scholarship (each at most 1, in steps of SCH_STEP) proportional to the weights, summing to at most
    `total`: water-filling, then rounded down to the step with the leftover steps to the heaviest uncapped weights."""
    n = len(weights)
    if n == 0 or total <= 0:
        return [0.0] * n
    total = min(total, float(n))
    w = np.asarray(weights, float)
    lo, hi = 0.0, 1.0 / w.min()
    for _ in range(100):
        c = (lo + hi) / 2
        if np.minimum(1.0, c * w).sum() < total:
            lo = c
        else:
            hi = c
    raw = np.minimum(1.0, hi * w)
    step = phase8.SCH_STEP
    out = np.floor(raw / step + 1e-9) * step
    left = int(round((total - out.sum()) / step + 1e-9))
    for i in np.argsort(-w, kind="stable"):
        if left <= 0:
            break
        if out[i] + step <= 1.0 + 1e-9:
            out[i] += step
            left -= 1
    return [round(float(x), 2) for x in out]


def _share(weights: list, amount: float) -> list:
    s = sum(weights)
    return [amount * w / s for w in weights] if s > 0 and amount > 0 else [0.0] * len(weights)


def _allocate(cfg, league, tid: int, z: dict, new: list) -> None:
    """Pay the players in `new` (no deal yet) out of what the team's pools have free."""
    t, b = league.teams[tid], league.money["teams"][tid]
    ros = roster(t)
    new_ids = {id(p) for p in new}
    old = [p for p in ros if getattr(p, "money", None) is not None and id(p) not in new_ids]
    seed, info = league.money["seed"], schools()[tid]
    signed = [p for p in new if getattr(p, "money", None) is not None]    # recruits: they signed for a scholarship and NIL (program/recruiting.py)
    open_ = [p for p in new if getattr(p, "money", None) is None]
    for p in signed:
        p.money["rev"] = 0.0
    for p in open_:
        p.money = {"sch": 0.0, "rev": 0.0, "nil": 0.0, "in_state": p.home[0] == info["state"] if getattr(p, "home", None) else _in_state(seed, p.uid, info["in_state_p"])}
    if not new:
        return
    # weights by rank within the team (league value orders them): the normal score of his rank on this roster
    rank = sorted(ros, key=lambda p: (-z.get(p.uid, 0.0), p.uid))
    nd = NormalDist()
    tz = {id(p): nd.inv_cdf(1 - (k + phase8.ONE_HALF) / len(rank)) for k, p in enumerate(rank)}
    free_eq = max(b["eq"] - sum(p.money["sch"] for p in old + signed), 0.0)
    shares = _scholarships([np.exp(phase8.SCH_WEIGHT * tz[id(p)]) for p in open_], free_eq)
    for p, s in zip(open_, shares):
        p.money["sch"] = s
    for key, top, wt, pool in (("rev", phase8.REV_TOP, phase8.REV_WEIGHT, b["rev"]),
                               ("nil", phase8.NIL_TOP, phase8.NIL_WEIGHT, b["nil"] * phase8.NIL_COMMIT)):
        free = max(pool - sum(p.money[key] for p in old + (signed if key == "nil" else [])), 0.0)
        cand = [p for p in rank[:top] if id(p) in new_ids and (key == "rev" or all(p is not q for q in signed))]
        for p, a in zip(cand, _share([np.exp(wt * tz[id(p)]) for p in cand], free)):
            p.money[key] = float(int(a // 100) * 100)     # whole hundreds, rounded down: never over the pool


def setup(cfg, league, seed: int, year: int = 1) -> None:
    """Year 1: every program's pools from its targets, and every rostered player's deal."""
    info = schools()
    league.money = {"seed": int(seed), "year": int(year), "teams": {}}
    for t in league.teams:
        tg = _targets(info[t.tid], None)
        league.money["teams"][t.tid] = dict(tg)
    for p in league.players:
        p.money = None
    z = _value_z(cfg, league)
    for t in league.teams:
        _allocate(cfg, league, t.tid, z, roster(t))


def offseason(cfg, league, year: int, records: dict | None = None) -> None:
    """After the offseason's moves: the pools move toward this year's targets (winning), leavers' money is free,
    newcomers are paid from it. records: tid -> {"w", "l", "reach": None | "regional" | "super" | "omaha"}."""
    if getattr(league, "money", None) is None:
        raise ValueError("money pools were not set up for this league")
    info = schools()
    league.money["year"] = int(year)
    for t in league.teams:
        b = league.money["teams"][t.tid]
        tg = _targets(info[t.tid], (records or {}).get(t.tid))
        b["eq"] = tg["eq"]
        for k in ("rev", "nil"):
            b[k] = b[k] + phase8.SMOOTH * (tg[k] - b[k])
        # a shrinking pool still honors the deals its returners hold
        deals = [p.money for p in roster(t) if paid(p)]
        b["rev"] = max(b["rev"], sum(d["rev"] for d in deals))
        b["nil"] = max(b["nil"], sum(d["nil"] for d in deals) / phase8.NIL_COMMIT)
    z = _value_z(cfg, league)
    for t in league.teams:
        _allocate(cfg, league, t.tid, z, [p for p in roster(t) if not paid(p)])


def team_json(league, tid: int) -> dict:
    """A program's budget: the pools, what is committed and free, and what counts against the athletics-wide cap."""
    m = league.money
    b, info, year = m["teams"][tid], schools()[tid], m["year"]
    ros = roster(league.teams[tid])
    deals = [p.money for p in ros if getattr(p, "money", None)]
    sch_eq = sum(d["sch"] for d in deals)
    sch_usd = sum(d["sch"] * _coa(info, d["in_state"], year) for d in deals)
    rev = sum(d["rev"] for d in deals)
    nil = sum(d["nil"] for d in deals)
    avg_coa = sch_usd / sch_eq if sch_eq else _coa(info, True, year)
    over_limit = max(sch_eq - phase8.OLD_LIMIT, 0.0) * avg_coa if info["opt_in"] else 0.0
    cap = phase8.REV_CAP[1] * (1 + phase8.REV_CAP_GROWTH) ** (year - 1)
    return {"year": year, "opt_in": info["opt_in"], "public": info["public"],
            "coa": {"in_state": round(_coa(info, True, year)), "out_of_state": round(_coa(info, False, year))},
            "scholarship": {"equivalents": b["eq"], "used": round(sch_eq, 2), "free": round(max(b["eq"] - sch_eq, 0.0), 2),
                            "dollars": round(sch_usd), "players": sum(1 for d in deals if d["sch"] > 0),
                            "full": sum(1 for d in deals if d["sch"] >= 1.0)},
            "revenue_share": {"pool": round(b["rev"], -2), "used": round(rev), "free": round(max(b["rev"] - rev, 0.0), -2),
                              "players": sum(1 for d in deals if d["rev"] > 0)},
            "nil": {"capacity": round(b["nil"], -2), "committed": round(nil), "reserve": round(max(b["nil"] - nil, 0.0), -2),
                    "players": sum(1 for d in deals if d["nil"] > 0)},
            "budget": round(sch_usd + b["rev"]),            # the school's money: scholarships plus revenue share (NIL is not)
            "cap_counted": round(min(over_limit, phase8.AID_OVER_LIMIT_CAP) + rev),   # against the athletics-wide revenue-share cap
            "athletics_cap": round(cap),
            "over": {"scholarship": sch_eq > b["eq"] + 1e-9, "revenue_share": rev > b["rev"] + 1, "nil": nil > b["nil"] + 1}}


def player_json(league, p, tid: int | None = None) -> dict | None:
    d = getattr(p, "money", None)
    if not d or getattr(league, "money", None) is None:
        return None
    info = schools()[p.team if tid is None else tid]
    coa = _coa(info, d["in_state"], league.money["year"])
    return {"sch": d["sch"], "sch_usd": round(d["sch"] * coa), "rev": round(d["rev"]), "nil": round(d["nil"]),
            "total": round(d["sch"] * coa + d["rev"] + d["nil"]), "in_state": d["in_state"]}
