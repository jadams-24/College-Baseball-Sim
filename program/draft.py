"""Draft day (Phase 9, Install 9B, 2026-12-25; spec Section 8, the "current" ruleset): 20 rounds, 30 teams. The Division I players
are engine/roster.py run_draft's, already decided by the offseason's plan. High-school players are drafted too: a recruit who signed
with a school may turn pro instead, and his school can answer with NIL. The other picks are junior college and other players.
"""
from __future__ import annotations

import csv
import functools
import math
from pathlib import Path

import numpy as np

from config import phase9 as c9

ROOT = Path(__file__).resolve().parents[1]


@functools.lru_cache(maxsize=1)
def teams() -> list:
    """The 30 teams in the first round's order (the real 2025 order where a team had a first-round pick; names only)."""
    seen = []
    with open(ROOT / "app" / "mlb_draft_order_2025.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["team"] not in seen:
                seen.append(r["team"])
    return seen


def slot(round_: int) -> float:
    return c9.SLOT[min(round_, len(c9.SLOT)) - 1]


def chance(hs, i: int, round_: int, nil: float = 0.0) -> float:
    """The chance that a drafted signee turns pro: his round, his school's name for developing pros, and the NIL waiting for him."""
    from program.recruiting import DRAFT
    base = next(p for r, p in c9.HS_SIGN if round_ <= r)
    g = float(hs.g[int(hs.to[i]), DRAFT])
    money = float(hs.deal[i, 1]) + nil
    return float(np.clip(base * (1 + c9.DRAFT_GRADE * (1 - 2 * g)) * math.exp(-c9.DRAFT_NIL * money / slot(round_)), 0.0, 0.99))


def run(league, plan: dict, hs, rng) -> dict:
    """The whole draft. {"picks": [...] in order, "hs": {recruit: {"round", "pick", "team", "u", "nil"}}}: a high-school pick's `u` is his own
    fixed draw, compared with chance() when the decisions are due."""
    T, clubs = c9.DRAFT_TEAMS, teams()
    rounds = {r: [] for r in range(1, c9.DRAFT_ROUNDS + 1)}
    by = {p.pid: p for p in league.players}
    for pid, x in plan.items():
        if x.get("draft"):
            rounds[x["draft"]["round"]].append((x["draft"]["pick"], "D1", pid))
    for r in rounds.values():
        r.sort()
    free = {r: max(T - len(v), 0) for r, v in rounds.items()}
    order = [int(i) for i in np.argsort(-(hs.v + c9.HS_DRAFT_NOISE * rng.standard_normal(len(hs.players))), kind="stable") if hs.players[i] is not None and hs.to[i] >= 0]
    total, k = sum(free.values()), 0
    share = min(c9.HS_PICKS / max(total, 1), 1.0)
    for r in range(1, c9.DRAFT_ROUNDS + 1):                               # high-school players go in the first rounds or not at all: twice the share early, less late
        n = min(free[r], int(round(free[r] * share * (1.5 if r <= 5 else 1.0 if r <= 14 else 0.6))))
        n = min(n, max(c9.HS_PICKS - k, 0))
        rounds[r] += [(0, "HS", i) for i in order[k:k + n]]
        k += n
        rounds[r] += [(0, "JC", None)] * (T - len(rounds[r]))
    picks, mine, no = [], {}, 0
    from program.recruiting import new_name
    for r in range(1, c9.DRAFT_ROUNDS + 1):
        row = rounds[r]
        pro = [x for x in row if x[1] == "D1"]
        rest = [x for x in row if x[1] != "D1"]
        spots = np.sort(rng.choice(len(row), len(pro), replace=False))    # the D1 players keep their order; the others fall in between
        at = [None] * len(row)
        for s_, x in zip(spots, pro):
            at[int(s_)] = x
        rest = iter([rest[int(j)] for j in rng.permutation(len(rest))])
        for n, x in enumerate(at):
            _, kind, who = x or next(rest)
            no += 1
            club = clubs[n % T]
            if kind == "D1":
                p = by[who]
                picks.append({"pick": no, "round": r, "club": club, "kind": "D1", "pid": who, "name": p.name, "side": p.side, "pos": p.pos, "throws": p.throws, "tid": p.team, "year": p.year, "signed": bool(plan[who]["draft"]["signed"])})
            elif kind == "HS":
                p = hs.players[who]
                mine[who] = {"round": r, "pick": no, "club": club, "u": float(rng.random()), "nil": 0.0}
                picks.append({"pick": no, "round": r, "club": club, "kind": "HS", "i": who, "name": p.name, "side": p.side, "pos": p.pos, "throws": p.throws, "tid": int(hs.to[who]), "year": "HS", "signed": None})
            else:
                picks.append({"pick": no, "round": r, "club": club, "kind": "JC", "name": new_name(rng), "side": "pit" if rng.random() < 0.55 else "bat", "pos": ("ss", "cf", "c", "3b", "1b", "rf")[int(rng.integers(6))], "throws": "L" if rng.random() < 0.25 else "R", "tid": -1, "year": "", "signed": True})
    return {"picks": picks, "hs": mine, "settled": False}


def settle(draft: dict, hs) -> list:
    """The signing deadline: each drafted signee turns pro or comes to school. Returns the recruits who turned pro."""
    if draft["settled"]:
        return [i for i, x in draft["hs"].items() if x["pro"]]
    for i, x in draft["hs"].items():
        x["pro"] = bool(x["u"] < chance(hs, i, x["round"], x["nil"]))
        hs.pro[i] = x["pro"]
        if x["pro"]:
            hs.deal[i] = 0.0
        else:
            hs.deal[i, 1] += x["nil"]
    for p in draft["picks"]:
        if p["kind"] == "HS":
            p["signed"] = draft["hs"][p["i"]]["pro"]
    draft["settled"] = True
    return [i for i, x in draft["hs"].items() if x["pro"]]
