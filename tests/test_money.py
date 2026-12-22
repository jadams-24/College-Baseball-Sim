"""Phase 8 money pools (program/money.py): bookkeeping only. Pools follow their shape by tier, deals never exceed the
pools, the opt-outs stay at the old limit with no revenue share, deals are reproducible, and setting up or running
the money changes no player, roster or order (games cannot change: nothing in the engine reads it)."""
import numpy as np
import pytest

from config import phase2, phase8
from engine import roster
from program import money
from engine.league import build_league


def _league(seed=7):
    cfg = phase2.load()
    lg = build_league(cfg, np.random.Generator(np.random.PCG64(np.random.SeedSequence(seed).spawn(3)[0])))
    roster.draw_classes(lg, np.random.default_rng(seed + 1))
    roster.draw_potential(lg, np.random.default_rng(seed + 2))
    return cfg, lg


def _fingerprint(lg):
    return [(p.uid, p.pid, p.team, p.year, tuple(np.round(np.asarray(p.z, float), 12)), tuple(sorted(p.ratings.items())),
             getattr(p, "order", None), getattr(p, "group", None)) for p in lg.players] + \
           [(t.tid, tuple(p.uid for p in money.roster(t))) for t in lg.teams]


def _check(lg):
    for t in lg.teams:
        j = money.team_json(lg, t.tid)
        assert j["scholarship"]["used"] <= j["scholarship"]["equivalents"] + 1e-9
        assert j["scholarship"]["equivalents"] <= phase8.ROSTER_CEILING
        assert j["revenue_share"]["used"] <= j["revenue_share"]["pool"] + 100
        assert j["nil"]["committed"] <= j["nil"]["capacity"] * phase8.NIL_COMMIT + 100
        for p in money.roster(t):
            assert 0.0 <= p.money["sch"] <= 1.0
        if not j["opt_in"]:
            assert j["scholarship"]["equivalents"] <= phase8.OLD_LIMIT and j["revenue_share"]["pool"] == 0


def test_pools_by_tier_and_bookkeeping_only():
    cfg, lg = _league()
    before = _fingerprint(lg)
    money.setup(cfg, lg, 7)
    assert _fingerprint(lg) == before
    _check(lg)
    info = money.schools()
    assert sum(not v["opt_in"] for v in info.values()) == 40
    med = lambda tier, f: float(np.median([f(money.team_json(lg, t.tid)) for t in lg.teams if t.tier == tier]))
    eq = lambda j: j["scholarship"]["equivalents"]
    assert med("p4", eq) > med("mid", eq) > med("low", eq)
    assert med("low", eq) <= phase8.OLD_LIMIT
    assert 250000 < med("p4", lambda j: j["revenue_share"]["pool"]) < 500000      # Texas Tech 389,500; "under $500K"
    assert med("low", lambda j: j["revenue_share"]["pool"]) == 0


def test_deals_reproducible():
    cfg, a = _league()
    _, b = _league()
    money.setup(cfg, a, 7)
    money.setup(cfg, b, 7)
    assert [p.money for p in a.players] == [p.money for p in b.players]


def test_offseasons_keep_returners_deals_and_stay_inside_the_pools():
    cfg, lg = _league()
    money.setup(cfg, lg, 7)
    for year in (2, 3):
        kept = {p.uid: dict(p.money) for p in lg.players}
        before = _fingerprint(lg)
        rng = np.random.Generator(np.random.PCG64(np.random.SeedSequence(100 + year)))
        roster.advance_year(cfg, lg, rng)
        moved = _fingerprint(lg)
        recs = {t.tid: {"w": 40 if t.tid % 2 else 20, "l": 20 if t.tid % 2 else 40, "reach": "omaha" if t.tid == 0 else None} for t in lg.teams}
        money.offseason(cfg, lg, year, recs)
        assert _fingerprint(lg) == moved and moved != before
        _check(lg)
        back = [p for p in lg.players if p.uid in kept]
        assert back and all(p.money == kept[p.uid] for p in back)                   # a returner keeps his deal
        assert all(p.money is not None for t in lg.teams for p in money.roster(t))  # every newcomer has one
    assert lg.money["teams"][0]["nil"] > money._targets(money.schools()[0], None)["nil"]   # Omaha grows the collective
