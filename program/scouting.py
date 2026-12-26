"""What anybody knows about a recruit, and where a program is known (Phase 9, Install 9B, 2026-12-25; spec Sections 2 to 5):
scouting services that disagree, showcases, the user's own coaches and their blind spots, and pipelines into other states.

Nothing here is a player's true talent: it is what services print and coaches report. Constants: config/phase9.py.
"""
from __future__ import annotations

import csv
import functools
from pathlib import Path

import numpy as np

from config import phase9 as c9

ROOT = Path(__file__).resolve().parents[1]
REGION = {**{s: "Northeast" for s in "CT ME MA NH RI VT NJ NY PA".split()}, **{s: "Midwest" for s in "IL IN MI OH WI IA KS MN MO NE ND SD".split()},
          **{s: "South" for s in "DE DC FL GA MD NC SC VA WV AL KY MS TN AR LA OK TX".split()}, **{s: "West" for s in "AZ CO ID MT NV NM UT WY AK CA HI OR WA".split()}}      # Census regions
REGIONS = ("South", "West", "Midwest", "Northeast")


# ---- where a recruit is from -------------------------------------------------------------------------------------------
@functools.lru_cache(maxsize=1)
def climate() -> dict:
    """state -> warm, mid or cold, by the latitude of its center of population."""
    from program.recruiting import places
    pl = places()
    return {s: "warm" if la < c9.WARM_BELOW else "cold" if la > c9.COLD_ABOVE else "mid" for s, (la, _) in zip(pl["states"], pl["pos"])}


def opinions(v: np.ndarray, loud: np.ndarray, states: list, shows: np.ndarray, noise: np.ndarray) -> np.ndarray:
    """(recruit, service): each service's view of his standing, in SDs."""
    cl = np.array([climate().get(s, "mid") for s in states])
    out = np.zeros((len(v), len(c9.SERVICES)))
    v = v + c9.HERD * noise[:, -1]
    for k, s in enumerate(c9.SERVICES):
        sd = np.where(cl == s["home"], s["at_home"], s["noise"]) if s["home"] else np.full(len(v), s["noise"])
        out[:, k] = v + s["tools"] * loud - s["skips"] * ~shows + sd * noise[:, k]
    return out


def showcases(players: list, shows: np.ndarray, rng) -> list:
    """The season's showcases: when, where and who is there."""
    reg = np.array([REGION.get(p.home[0], "") for p in players])
    pit = np.array([p.side == "pit" for p in players])
    out = []
    for wk, name, regions, who, open_ in c9.SHOWCASES:
        ok = np.isin(reg, regions) & (pit if who == "pit" else ~pit if who == "bat" else True) & (True if open_ else shows)
        ids = np.nonzero(ok)[0]
        w = np.where(shows[ids], 1.0, 2.0) if open_ else np.ones(len(ids))               # an open tryout is where the kids off the circuit go
        n = min(c9.SHOWCASE_SIZE, len(ids))
        ids = np.sort(rng.choice(ids, n, replace=False, p=w / w.sum())) if n else ids
        out.append({"week": wk, "name": name, "regions": list(regions), "who": who, "open": open_, "ids": ids.astype(np.int32), "sent": False, "done": False})
    return out


# ---- the user's coaches ------------------------------------------------------------------------------------------------
def new_coach(rng, role: str) -> dict:
    from program.recruiting import new_name
    lo, hi = c9.COACH_EYE[role]
    c = {"role": role, "name": new_name(rng), "eye": round(float(rng.uniform(lo, hi)), 2), "region": REGIONS[int(rng.integers(len(REGIONS)))], "years": 0, "track": {}}
    for side in ("pit", "bat"):
        k = c9.BLIND[side][int(rng.integers(len(c9.BLIND[side])))]
        c[side] = {"rating": k[0], "bias": k[1], "label": k[2]}
    return c


def coaches(league, seed: int, tid: int) -> dict:
    """role -> the user's assistant, hired with the dynasty and kept in the league (each AI staff's eye is Board.eye)."""
    if getattr(league, "coaches", None) is None or league.coaches["tid"] != tid:
        from program.recruiting import stream
        rng = stream(seed, 0, 7)
        league.coaches = {"tid": tid, "staff": {r: new_coach(rng, r) for r, _ in c9.COACHES}}
    return league.coaches["staff"]


def coaches_move(league, seed: int, year: int) -> list:
    """After a season an assistant may take another job. Returns [(role, who left, who came)]."""
    from program.recruiting import stream
    if getattr(league, "coaches", None) is None:
        return []
    rng, out = stream(seed, year, 7), []
    for role, _ in c9.COACHES:
        c, u, new = league.coaches["staff"][role], rng.random(), new_coach(rng, role)
        c["years"] += 1
        if u < c9.COACH_LEAVES:
            league.coaches["staff"][role] = new
            out.append((role, c["name"], new["name"]))
    return out


def watcher(staff: dict, p, how: int) -> dict:
    """Who filed the report: 1 the coach of his side, 2 the graduate assistant at a showcase."""
    return staff["assistant"] if how == 2 else staff["pitching" if p.side == "pit" else "hitting"]


# ---- pipelines ----------------------------------------------------------------------------------------------------------
@functools.lru_cache(maxsize=1)
def real_homes() -> dict:
    """tid -> {state: share of the 2025 roster} for the schools in the roster aggregates."""
    tid = {r["school"]: int(r["tid"]) for r in csv.DictReader((ROOT / "data" / "schools" / "schools.csv").open())}
    n = {}
    for r in csv.DictReader((ROOT / "data" / "ncaa_2025" / "roster_aggregates" / "hometown_by_school.csv").open()):
        if r["team"] in tid:
            d = n.setdefault(tid[r["team"]], {})
            d[r["hometown_area"]] = d.get(r["hometown_area"], 0) + int(r["count"])
    return {t: {s: c / sum(d.values()) for s, c in d.items() if s in REGION} for t, d in n.items()}


def pipelines(league) -> np.ndarray:
    """(program, state) 0 to 1: how well it is known there. Its own state is not a pipeline: the recruit's distance has it."""
    if getattr(league, "pipes", None) is None:
        from program.recruiting import places
        st = places()["states"]
        x = np.zeros((len(league.teams), len(st)), np.float32)
        for t, d in real_homes().items():
            for s, share in d.items():
                if s in st:
                    x[t, st.index(s)] = min(share / c9.PIPE_FULL, 1.0)
        league.pipes = _away(x)
    return league.pipes


def _away(x: np.ndarray) -> np.ndarray:
    from program.recruiting import fixed, places
    st = places()["states"]
    for t, s in enumerate(fixed()["state"]):
        if s in st:
            x[t, st.index(s)] = 0.0
    return x


def move_pipelines(league) -> None:
    """After an offseason: each pipeline follows the players who are on the roster."""
    from program.recruiting import places
    st = {s: k for k, s in enumerate(places()["states"])}
    x = pipelines(league)
    now, known = np.zeros_like(x), np.zeros(len(x))
    for p in league.players:
        h = getattr(p, "home", None)
        if h and h[0] in st:
            now[p.team, st[h[0]]] += 1
            known[p.team] += 1
    ok = known >= 10
    now[ok] = np.minimum(now[ok] / known[ok, None] / c9.PIPE_FULL, 1.0)
    x[ok] = c9.PIPE_CARRY * x[ok] + (1 - c9.PIPE_CARRY) * now[ok]
    league.pipes = _away(x)


def settle_homes(league, seed: int) -> None:
    """A new dynasty's players come from where the school's real players do (its own state's share where the school has no roster data)."""
    from program import money
    from program.recruiting import _home, places, stream
    rng, st, real, info = stream(seed, 0, 8), places()["states"], real_homes(), money.schools()
    for p in league.players:
        d = {s: x for s, x in real.get(p.team, {}).items() if s in st}
        if d:
            ks = sorted(d); w = np.array([d[k] for k in ks])
            p.home = _home(rng, ks[int(rng.choice(len(ks), p=w / w.sum()))])
        else:
            p.home = _home(rng, info[p.team]["state"] if rng.random() < info[p.team]["in_state_p"] else None)
