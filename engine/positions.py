"""Players shaped like their positions (config.phase10): who plays where, not how good anybody is.

engine.league draws a team's hitters and hands out their positions at random. `shape` hands the same positions out again inside
each team and role group, so that the players at each position look like real ones: center fielders run, first basemen hit for
power. Every player keeps his bat, his legs and his glove; a position keeps its hands and its arm. So a team's hitting,
running and pitching are exactly what they were, and the league's totals with them.

Glove. The Glove rating stays with the player. His errors are read against the average glove at his position
(error_at), so the league's errors by position stay where they were calibrated.
"""
from __future__ import annotations

import numpy as np

from config import phase10
from config.phase2 import RATES
from config.phase4 import POINTS_PER_SD

_MOVES = ("pos", "arm", "throws", "bats")         # what belongs to the position


def _error_sd(pos: str) -> float:
    from config import phase6
    v = phase6.load()["fielding6"]["error"]["by_position"].get(pos, {}).get("sd_logit", 0.0)
    return v if v == v else 0.0


def error_at(p, pos: str) -> float:
    """His error log-odds at a position: his glove against the average glove there."""
    mean = phase10.profiles()["glove_mean"].get(pos, 0.0)
    return -_error_sd(pos) * ((float(p.ratings["glove"]) - phase10.profiles()["center"]) / POINTS_PER_SD - mean)


def traits(ps: list, tal: dict) -> np.ndarray:
    """(player, trait): his talent within his group, in SDs, with Speed and Glove."""
    z = np.array([p.z for p in ps], float)
    g = [p.group for p in ps]
    sd = np.array([[tal["batter"][r]["groups"][k]["sd_ind_logit"] for r in RATES] for k in g])
    z = z / np.where(sd > 0, sd, 1.0)
    tools = np.array([[p.ratings["speed"], p.ratings["glove"]] for p in ps], float) / POINTS_PER_SD
    return np.hstack([z, tools])


def shape(cfg, league, rng) -> None:
    """Hand out the positions of every team's regulars, and of its bench, by fit (module docstring)."""
    if not phase10.on("positions"):
        return
    league.shaped = True
    f = phase10.profiles()
    order = tuple(RATES) + ("speed", "glove")
    weight = {pos: np.array([w[k] for k in order]) for pos, w in f["weight"].items()}
    for t in league.teams:
        for group in ("regular", "bench"):
            ps = sorted((p for p in t.batters if p.group == group), key=lambda p: p.pid)
            if not ps or any("glove" not in p.ratings for p in ps):
                continue
            x = traits(ps, cfg.talent)
            x = x - x.mean(axis=0)
            slots = [{**{k: getattr(p, k) for k in _MOVES}, "arm_rating": p.ratings.get("arm")} for p in ps]
            fit = np.array([[float(row @ weight[s["pos"]]) for s in slots] for row in x]) + rng.gumbel(size=(len(ps), len(ps)))
            at = _assign(fit)
            for p, j in zip(ps, at):
                s = slots[j]
                for k in _MOVES:
                    setattr(p, k, s[k])
                p.ratings.pop("arm", None)
                if s["arm_rating"] is not None:
                    p.ratings["arm"] = s["arm_rating"]
                p.err = error_at(p, p.pos)


def mean_value(cfg, pos: str) -> float:
    """What an average player at a position hits above his teammates (engine.roster's linear value): a catcher is worth more
    than a right fielder with the same bat."""
    if not phase10.on("positions"):
        return 0.0
    from engine.roster import recruited_fit
    w = phase10.profiles()["want"].get(pos)
    if w is None:
        return 0.0
    v = recruited_fit()["value"]["bat"]
    return float(sum(v[k] * w[r] * cfg.talent["batter"][r]["groups"]["regular"]["sd_ind_logit"] for k, r in enumerate(RATES)))


def move_to(p, pos: str) -> None:
    """He plays another position from now on."""
    p.pos = pos
    if phase10.on("positions") and "glove" in p.ratings:
        p.err = error_at(p, pos)


def _assign(fit: np.ndarray) -> list:
    """One slot each, by trading places while a trade raises the total."""
    n = len(fit)
    at = list(range(n))
    better = True
    while better:
        better = False
        for i in range(n):
            for j in range(i + 1, n):
                if fit[i, at[j]] + fit[j, at[i]] > fit[i, at[i]] + fit[j, at[j]]:
                    at[i], at[j] = at[j], at[i]
                    better = True
    return at
