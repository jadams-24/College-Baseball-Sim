"""Dynasty money pools (app/dynasty.py budget_json on program/money.py, Phase 8 bookkeeping).

A new dynasty sets up every program's pools and every rostered player's deal; the Budget screen's data stays inside
the pools; the next year keeps returners' deals and pays the newcomers; saves keep it; a save from before the money
pools gets them on first look. The money never changes a game: the dynasty's games equal the engine's own
(tests/test_app_dynasty.py) because nothing reads it.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import dynasty as dm       # noqa: E402
from config import phase2           # noqa: E402
from program import money           # noqa: E402

TID = 120


def _inside(j):
    b = j["budget"]
    assert b["scholarship"]["used"] <= b["scholarship"]["equivalents"] + 1e-9
    assert b["revenue_share"]["used"] <= b["revenue_share"]["pool"] + 100
    assert b["nil"]["committed"] <= b["nil"]["capacity"] + 100
    assert j["players"] and all(p["total"] >= p["sch_usd"] for p in j["players"])


def test_budget_from_start_through_year_two_and_saves():
    cfg = phase2.load()
    d = dm.Dynasty(cfg, 7, "t")
    d.start(TID)
    assert d.league.money["year"] == 1
    j = dm.budget_json(d)
    _inside(j)
    assert len(j["players"]) == len(money.roster(d.team)) and 1 <= j["tier_rank"] <= j["tier_teams"]
    assert dm.budget_json(d, 0)["tid"] == 0
    d.advance("game", True)
    d.sim_game()
    d.stage = "done"
    deals = {p.uid: dict(p.money) for p in d.team.batters + dm.staff(d.team)}      # a transfer from another program gets a new deal
    d.new_year()
    assert d.league.money["year"] == 2
    j2 = dm.budget_json(d)
    _inside(j2)
    now = money.roster(d.team)
    assert all(p.money is not None for p in now)
    assert all(p.money == deals[p.uid] for p in now if p.uid in deals)
    d2 = dm.load_bytes(cfg, dm.save_bytes(d))
    assert dm.budget_json(d2) == j2


def test_a_save_from_before_the_money_pools_gets_them():
    cfg = phase2.load()
    d = dm.Dynasty(cfg, 7, "t")
    d.start(TID)
    d.league.money = None
    for p in d.league.players:
        p.money = None
    _inside(dm.budget_json(d))
    assert d.league.money is not None
