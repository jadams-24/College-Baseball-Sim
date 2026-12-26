"""Recruiting, first playable version (Phase 9, Install 9A: program/recruiting.py, app/recruiting.py, engine/roster.py apply_recruited).

The board is the same from the same seed; orders obey the hours, the offers and the calendar; every program fills its class; the
portal opens after Omaha and settles where the leavers go; everyone arrives, every roster is legal; a save mid-board resumes on
the same path; and the staff's rules are the AI staffs' rules.
"""
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import dynasty as dm, recruiting as ar            # noqa: E402
from config import phase2, phase9 as c9                     # noqa: E402
from config.phase2 import N_BENCH, N_MIDWEEK_SP, N_REGULARS, N_RELIEVERS, N_WEEKEND_SP      # noqa: E402
from engine import roster                                   # noqa: E402
from engine.league import FIELD_POSITIONS                   # noqa: E402
from program import recruiting as rc                        # noqa: E402

TID = 133


@pytest.fixture(scope="module")
def world():
    cfg = phase2.load()
    d = dm.Dynasty(cfg, 7, "t")
    d.start(TID)
    ar.ensure(d)
    return cfg, d


def test_the_board_follows_the_rules_and_a_save_resumes_it(world):
    cfg, d = world
    b = d.recruit["hs"]
    assert b.weeks == c9.HS_WEEKS and len(b.players) > 3000 and (b.to < 0).all()
    j = ar.board_json(d, sort="interest")
    assert len(j["rows"]) == ar.ROWS and j["hours"]["used"] == 0
    i = j["rows"][0]["i"]
    with pytest.raises(ValueError):
        ar.act(d, "hs", i, "work", ["visit"])                       # visits open later
    with pytest.raises(ValueError):
        ar.act(d, "hs", i, "work", ["pitch"])                       # pitch what?
    c = ar.act(d, "hs", i, "work", ["scout", "call"])
    assert c["hours"] == c9.ACTIONS["scout"]["hours"] + c9.ACTIONS["call"]["hours"] == ar.board_json(d)["hours"]["used"]
    c = ar.act(d, "hs", i, "offer", sch=c["ask"]["sch"])
    assert c["me"]["offered"]
    b.budget = {"sch": 0.0, "nil": 0.0}
    with pytest.raises(ValueError):
        b.offer(j["rows"][1]["i"], 1.0)                             # over the budget
    b.budget = ar.budget(d)
    for r in j["rows"][1:]:                                          # the week's hours are a hard limit
        try:
            ar.act(d, "hs", r["i"], "work", ["scout", "call"])
        except ValueError as e:
            assert "hours" in str(e)
            break
    else:
        raise AssertionError("no limit on the hours")
    wide = ar.ranges(b, i)
    d2 = dm.load_bytes(cfg, dm.save_bytes(d))
    ar.week(d)
    ar.week(d2)
    b2 = d2.recruit["hs"]
    assert (b.to == b2.to).all() and np.array_equal(b.points, b2.points) and b.week == b2.week == 1
    k = next(iter(wide))
    assert wide[k]["now"][1] - wide[k]["now"][0] > ar.ranges(b, i)[k]["now"][1] - ar.ranges(b, i)[k]["now"][0] or wide[k]["now"][1] == 80      # watching him narrows it


def test_the_ranges_are_honest(world):
    _, d = world
    b = d.recruit["hs"]
    hit = [r["now"][0] <= b.players[i].ratings[k] <= r["now"][1] for i in range(0, 1500) for k, r in ar.ranges(b, i).items() if 20 < b.players[i].ratings[k] < 80]
    assert np.mean(hit) > 0.93


def test_signing_day_the_portal_and_arrivals(world):
    cfg, d = world
    b = d.recruit["hs"]
    while not b.closed:
        b.step()
    got = np.bincount(b.to[b.to >= 0], minlength=len(d.league.teams))
    spots = b.start_need.sum(axis=1)
    others = np.arange(len(got)) != TID
    assert (got[others] <= spots[others]).all() and got[others].sum() >= 0.99 * spots[others].sum() and got[TID] >= 1      # the classes fill (a thin position can run out; the portal covers it)
    i = int(b.mine()[0])
    with pytest.raises(ValueError):
        ar.act(d, "hs", i, "work", ["call"])                          # the class has signed
    d.stage = "done"
    with pytest.raises(ValueError):
        ar.portal_week(d)
    old = {p.uid: (p.name, p.team) for p in d.league.players}
    ar.open_portal(d)
    po = d.recruit["portal"]
    left = next(p.pid for p in d.team.batters + dm.staff(d.team) if not d.off_plan()[p.pid]["stays"])
    with pytest.raises(ValueError):
        d.persuade_player(left)                                       # the leavers are final
    ar.portal_week(d)
    d.begin_offseason()
    moved = [p for p in d.league.players if p.uid in old and p.team != old[p.uid][1]]
    assert len(moved) > 1000 and all(p.last_dev is not None for p in moved)       # transfers keep their identity and develop
    assert any("Transferred to" in x[5] for x in d.offseason["left"])
    camp = dm.camp_json(d)
    assert camp["need"]["bat"] >= 1 and camp["need"]["pit"] >= 1 and roster.check_cuts(d.league, TID, camp["auto"]) is None
    d.finish_offseason(None)
    assert d.year == 2 and d.recruit is None and not d.camp_open()
    assert sorted(p.pid for p in d.league.players) == list(range(len(d.league.players))) and all(d.league.players[p.pid] is p for p in d.league.players)
    assert len({p.uid for p in d.league.players}) == len(d.league.players)
    for t in d.league.teams:
        assert len(t.batters) == N_REGULARS + N_BENCH and (len(t.weekend_sp), len(t.midweek_sp), len(t.relievers)) == (N_WEEKEND_SP, N_MIDWEEK_SP, N_RELIEVERS)
        regs = [p.pos for p in t.batters if p.group == "regular"]
        assert sorted(regs) == sorted(FIELD_POSITIONS + ("dh",))
        assert all(p.team == t.tid for p in t.batters + dm.staff(t))
    assert all(getattr(p, "money", None) for p in d.team.batters + dm.staff(d.team))
    assert abs(roster.talent_means(d.league)["bat"][0] - roster.recruited_fit()["mean"]["bat"][0]) < 0.08       # the league's talent holds


def test_a_school_left_to_its_staff_gets_what_an_ai_school_gets():
    """The staff works only the recruits who list the school, as every AI staff does, and keeps to the hours the user leaves."""
    cfg = phase2.load()
    from engine.league import build_league
    L = build_league(cfg, np.random.Generator(np.random.PCG64(np.random.SeedSequence(5))))
    b = rc.hs_board(cfg, L, 5, 1, TID)
    b.step()
    worked = np.nonzero(b.offered[:, rc.MINE])[0]
    assert len(worked) and b.on_list[worked].all()
    b.assist = False
    before = b.offered[:, rc.MINE].copy()
    b.step()
    assert (b.offered[:, rc.MINE] == before).all()


def _within(b) -> None:
    """Signed deals and open offers fit every program's money; nobody signs without a deal on the books."""
    use = np.zeros_like(b.funds)
    i = np.nonzero(b.to >= 0)[0]
    np.add.at(use, b.to[i].astype(int), b.deal[i])
    r, j = np.nonzero(b.offered & (b.to < 0)[:, None])
    np.add.at(use, b.cand[r, j].astype(int), b.staff_offer[r, j])
    assert (use <= b.funds + [1e-3, 1.0]).all()


def test_every_program_keeps_to_its_budget():
    """The AI staffs' offers, like the user's, never promise more than the program has; a school with no money still fills its class,
    and money moves recruits: the same school signs worse players when its pools are empty."""
    from engine.league import build_league
    from program import money
    cfg = phase2.load()
    got = {}
    for rich in (True, False):
        L = build_league(cfg, np.random.Generator(np.random.PCG64(np.random.SeedSequence(5))))
        roster.draw_classes(L, np.random.default_rng(1)) if not getattr(L.players[0], "year", "") else None
        money.setup(cfg, L, 5)
        b = rc.hs_board(cfg, L, 5, 1, TID)
        k = roster.buckets(L)
        rc.fund_class(b, L, lambda p: roster.stay_rate(p, k[p.pid]))
        assert (b.funds[:, 0] > 0).mean() > 0.95
        if not rich:
            b.funds[:60] = 0.0
        while not b.closed:
            b.step()
            _within(b)
        got[rich] = np.mean([b.v[b.to == t].mean() for t in range(60) if (b.to == t).any()])
        assert (b.to >= 0).sum() > 2600
        if not rich:
            assert b.deal[(b.to >= 0) & (b.to < 60)].sum() == 0
        rc.write_deals((b,), L)
        assert all(b.players[i].money["rev"] is None for i in b.mine())
    assert got[False] < got[True] - 0.05


@pytest.fixture(scope="module")
def spring():
    cfg = phase2.load()
    d = dm.Dynasty(cfg, 7, "t")
    d.start(TID)
    ar.ensure(d)
    return cfg, d


def test_one_week_of_hours_for_both_boards_and_the_showcase(spring):
    _, d = spring
    hs, jr = d.recruit["hs"], d.recruit["jr"]
    i = int(np.argmin(jr.rank))
    with pytest.raises(ValueError):
        ar.act(d, "jr", i, "work", ["visit"])                         # juniors cannot visit
    with pytest.raises(ValueError):
        ar.act(d, "jr", i, "offer", sch=0.5)
    ar.act(d, "jr", i, "work", ["scout", "message"])
    assert hs.used_hours() == jr.used_hours() == c9.ACTIONS["scout"]["hours"] + c9.ACTIONS["message"]["hours"]
    ar.send(d, 0, True)
    k = hs.events[0]
    while hs.week < k["week"]:
        ar.week(d)
    assert k["done"] and (hs.clear[k["ids"]] > 0).all() and jr.clear[i] > 0
    assert ar.board_json(d, event=0, taken=True)["total"] == len(k["ids"])
    with pytest.raises(ValueError):
        ar.send(d, 0, True)                                           # it is over
    ranks = np.array([np.corrcoef(hs.opin[:, k], hs.rank)[0, 1] for k in range(hs.opin.shape[1])])
    assert (ranks > 0.5).all() and (ranks < 0.98).all()               # the services agree in part


def test_commitments_can_waver_and_be_held(spring):
    _, d = spring
    b = d.recruit["hs"]
    while b.week < b.weeks - 2:
        b.step()
        for t in range(0, 307, 40):                                    # needs and commitments add up through every change of mind
            assert (b.start_need[t].sum() - (b.to == t).sum()) == b.need[t].sum()
    assert 0.03 < (b.reopened > 0).sum() / (b.to >= 0).sum() < 0.20
    _within(b)
    i = int(np.nonzero((b.to >= 0) & (b.to != TID))[0][0])
    ar.act(d, "hs", i, "work", ["call"])                              # a verbal commitment does not end the race
    assert i in b.plan


def test_draft_day_and_the_ones_who_come_back(spring):
    from program import draft, lower
    _, d = spring
    ar.sign_class(d)
    b = d.recruit["hs"]
    d.stage = "done"
    x = ar.draft_json(d)
    assert x["open"] and len(x["picks"]) == c9.DRAFT_ROUNDS * c9.DRAFT_TEAMS and [p[0] for p in x["picks"]] == list(range(1, 601))
    h = d.recruit["draft"]["hs"]
    assert 60 < len(h) <= c9.HS_PICKS
    i = next(iter(h))
    assert draft.chance(b, i, 20, 1e5) < draft.chance(b, i, 20) < draft.chance(b, i, 1)      # NIL helps, and a late round helps more
    with pytest.raises(ValueError):
        ar.draft_nil(d, next(i for i in h if b.to[i] != d.tid), 1000.0)
    d2 = dm.load_bytes(d.cfg, dm.save_bytes(d))
    ar.open_portal(d); ar.open_portal(d2)
    assert (b.pro == d2.recruit["hs"].pro).all() and b.pro.sum() > 20
    ids = {id(p) for ps in b.signees().values() for p in ps}
    assert all(id(b.players[i]) not in ids for i in np.nonzero(b.pro)[0])
    d.begin_offseason(); d.finish_offseason(None)
    assert len(lower.people(d.league)) > 200
    names = {b.players[i].name + str(b.players[i].home) for i in np.nonzero(b.pro)[0]}
    assert not names & {p.name + str(getattr(p, "home", "")) for p in d.league.players}
    was = d.juniors
    ar.ensure(d)
    hs = d.recruit["hs"]
    assert hs.players is was.players and (hs.top == was.top).all() and abs(np.corrcoef(hs.rank, was.rank)[0, 1]) > 0.7 and d.juniors is None
