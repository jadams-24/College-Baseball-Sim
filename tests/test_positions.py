"""Players shaped like their positions (engine/positions.py, config/phase10.py) and the wider development (config.phase8).

The positions are handed out again inside each team: nobody's bat, legs or glove change, the league's errors by position stay,
and the players at each position differ from their teammates as the 2025 profiles do."""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import phase2, phase8, phase10          # noqa: E402
from engine import positions, roster                  # noqa: E402
from engine.league import build_league                # noqa: E402


def _league(seed):
    return build_league(phase2.load(), np.random.Generator(np.random.PCG64(seed)))


def test_positions_fit_the_players_and_nothing_else_moves():
    cfg = phase2.load()
    a, b = _league(4), _league(4)
    positions.shape(cfg, b, np.random.default_rng(1))
    for p, q in zip(a.players, b.players):
        assert p.pid == q.pid and np.array_equal(p.z, q.z) and p.run == q.run and p.group == q.group
        assert p.ratings.get("glove") == q.ratings.get("glove") and p.ratings.get("speed") == q.ratings.get("speed")
    for t, u in zip(a.teams, b.teams):
        assert t.err_team == u.err_team
        for g in ("regular", "bench"):
            assert sorted(p.pos for p in t.batters if p.group == g) == sorted(p.pos for p in u.batters if p.group == g)
    want, order = phase10.profiles()["want"], phase10.TRAITS + ("glove",)
    got = {pos: [] for pos in want}
    for t in b.teams:
        ps = [p for p in t.batters if p.group == "regular"]
        x = positions.traits(ps, cfg.talent)
        for p, r in zip(ps, x - x.mean(axis=0)):
            got[p.pos].append(r)
    gap = np.array([[np.mean(got[pos], axis=0)[i] - want[pos][k] for i, k in enumerate(order)] for pos in want])
    assert np.sqrt((gap ** 2).mean()) < 0.10 and np.abs(gap).max() < 0.30            # one league: sampling error of a mean over 307 teams about .05
    err = lambda L, pos: np.mean([p.err for p in L.players if p.pos == pos])
    assert all(abs(err(b, pos) - err(a, pos)) < 0.08 for pos in ("c", "1b", "2b", "3b", "ss", "lf", "rf"))      # errors by position stay


def test_a_shortstop_at_first_and_a_first_baseman_at_short():
    p = next(p for p in _league(4).players if p.side == "bat")
    p.ratings["glove"] = 55.0
    assert positions.error_at(p, "1b") < 0 < positions.error_at(p, "ss")               # the same glove is good at first and short of the average shortstop
    positions.move_to(p, "ss")
    assert p.pos == "ss" and p.err == positions.error_at(p, "ss")
    cfg = phase2.load()
    assert positions.mean_value(cfg, "rf") > positions.mean_value(cfg, "ss") > positions.mean_value(cfg, "c")


def test_development_spreads_as_far_as_the_setting_says(monkeypatch):
    cfg = phase2.load()
    L = _league(6)
    plan = {p.pid: {"stays": p.year != "5th", "reason": None, "bucket": "t2", "p": 1.0, "draft": None} for p in L.players}
    before = {p.uid: (dict(p.ratings), p.year) for p in L.players}
    monkeypatch.setattr(phase8, "DRAWN_DEV", 1.0)                                      # the recruited offseason's share
    roster.apply_offseason(cfg, L, plan, np.random.Generator(np.random.PCG64(np.random.SeedSequence(3))))
    ch = {}
    for p in L.players:
        if p.uid in before and p.side == "bat":
            r, y = before[p.uid]
            ch.setdefault(y, []).append(p.ratings["eye"] - r["eye"])
    sd = np.mean([np.std(v) for v in ch.values()])
    want = np.hypot(phase8.DEV_SD_POINTS["potential"], phase8.DEV_SD_POINTS["year"])
    assert abs(sd / want - 1) < 0.12
