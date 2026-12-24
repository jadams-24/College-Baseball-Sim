"""Dynasty, the next year (Phase 8: app/dynasty.py new_year on engine/roster.py advance_year).

The offseason after a finished season: every returning player of the user's team is one class up with the same
ratings, leavers' roster slots hold newcomers, the finished year is in the history, the new year has its own
schedule and empty stats and plays, and the dynasty saves and loads. A dynasty whose players carry no class year
(started before Phase 8) cannot advance. The season is cut short here (the stage is set to done after one game):
the full season to Year 2 is the same call.
"""
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import dynasty as dm       # noqa: E402
from config import phase2, phase8   # noqa: E402

TID = 120


def test_next_year_turns_the_roster_over_and_plays():
    cfg = phase2.load()
    d = dm.Dynasty(cfg, 7, "t")
    d.start(TID)
    assert all(p.year in phase8.CLASSES for p in d.league.players)
    with pytest.raises(ValueError):
        d.new_year()                                    # the season is not over
    d.set_lineup(d.default_lineup())
    d.advance("game", True)
    d.sim_game()
    d.stage = "done"
    assert dm.summary_json(d)["can_advance"]
    before = {p.uid: (p.year, p.z.copy(), p.pid) for p in d.team.batters + dm.staff(d.team)}
    off = d.new_year()
    assert d.year == 2 and d.stage == "regular" and d.pending is None and not d.results and not d.reg_games
    assert len(d.history) == 1 and d.history[0]["year"] == 1
    now = d.team.batters + dm.staff(d.team)
    back = [p for p in now if p.uid in before]
    cut_back = [g for g in off["cut"] if g[0] in before]          # returning players cut in camp (the AI's cuts here)
    assert len(back) + len(off["arrived"]) == len(now) == len(before) and len(off["left"]) + len(cut_back) == len(off["arrived"]) > 0
    for p in back:
        y0, z0, pid0 = before[p.uid]
        assert phase8.CLASSES.index(p.year) == phase8.CLASSES.index(y0) + 1 and p.pid == pid0 and p.last_dev is not None      # he developed (engine.roster)
    assert {x[0] for x in off["left"]} | {g[0] for g in cut_back} == set(before) - {p.uid for p in back}
    assert all(sum(r) == 0 for r in d.bstats) and d.hub()["record"] == [0, 0]
    if d.pref_lineup is not None:                       # kept only when all nine are back
        assert all(d._player(pid).uid in before for pid in d.pref_lineup)
    assert [r["year"] for r in dm.roster_json(d)["batters"]] and dm.lineup_json(d)["next"] is not None
    d.advance("game", True)
    rec = d.sim_game()
    assert rec["hr"] != rec["ar"]
    d2 = dm.load_bytes(cfg, dm.save_bytes(d))
    assert d2.year == 2 and d2.history == d.history and d2.offseason["year"] == 2
    d2.advance("day", False)
    assert len(d2.reg_games) > len(d.reg_games)


def test_a_dynasty_from_before_class_years_cannot_advance():
    cfg = phase2.load()
    d = dm.Dynasty(cfg, 8, "t")
    d.start(5)
    for p in d.league.players:
        p.year = ""
    d.stage = "done"
    assert not dm.summary_json(d)["can_advance"]
    with pytest.raises(ValueError):
        d.new_year()


def test_players_leaving_and_persuasion():
    """The Players Leaving stage: the list is the plan the turnover applies (the same after a load), an attempt is
    one per player and limited per offseason, a persuaded player is back, and the roster shows each risk."""
    cfg = phase2.load()
    d = dm.Dynasty(cfg, 9, "t")
    d.start(TID)
    r = dm.roster_json(d)
    assert all(x["risk"]["level"] in ("Low", "Medium", "High", "Final year") and 0 <= x["risk"]["stay"] <= 100 for x in r["batters"] + r["pitchers"])
    with pytest.raises(ValueError):
        dm.leaving_json(d)                              # the season is not over
    d.advance("game", True)
    d.sim_game()
    d.stage = "done"
    L = dm.leaving_json(d)
    plan = d.off_plan()
    mine = d.team.batters + dm.staff(d.team)
    assert {x["pid"] for x in L["players"]} == {p.pid for p in mine if not plan[p.pid]["stays"]}
    assert L["attempts_left"] == L["attempts"] == phase8.PERSUADE_ATTEMPTS and all(x["reason"] for x in L["players"])
    assert all(x["can_ask"] == (x["year"] != "5th") for x in L["players"])
    d2 = dm.load_bytes(cfg, dm.save_bytes(d))
    d2.stage = "done"
    assert dm.leaving_json(d2)["players"] == L["players"]
    ask = [x["pid"] for x in L["players"] if x["can_ask"]]
    assert len(ask) > phase8.PERSUADE_ATTEMPTS
    got = {pid: d.persuade_player(pid) for pid in ask[:phase8.PERSUADE_ATTEMPTS]}
    assert {pid: d2.persuade_player(pid) for pid in reversed(ask[:phase8.PERSUADE_ATTEMPTS])} == got      # the order changes nothing
    for bad in (ask[0], ask[phase8.PERSUADE_ATTEMPTS], next(p.pid for p in mine if plan[p.pid]["stays"])):
        with pytest.raises(ValueError):
            d.persuade_player(bad)
    assert dm.leaving_json(d)["attempts_left"] == 0 and not any(x["can_ask"] for x in dm.leaving_json(d)["players"])
    d3 = dm.load_bytes(cfg, dm.save_bytes(d))
    assert d3.persuade == got
    uid = {p.pid: p.uid for p in mine}
    off = d.new_year()
    now = {p.pid: p.uid for p in d.team.batters + dm.staff(d.team)}
    kept = {pid for pid, ok in got.items() if ok}
    cut_uids = {g[0] for g in off["cut"]}                           # the AI made this user's camp cuts (new_year)
    changed = {pid for pid in uid if now[pid] != uid[pid]}
    assert changed - {pid for pid in uid if uid[pid] in cut_uids} == {pid for pid in uid if not plan[pid]["stays"]} - kept - {pid for pid in uid if uid[pid] in cut_uids}
    assert off["persuaded"] == len(kept) and d.persuade == {} and all(len(x) == 6 for x in off["left"])


def test_development_on_the_roster_and_player_page():
    """Every player shows an upside level and potential ranges; after an offseason a returner shows his rating
    changes, a newcomer shows none, and the player page carries the same block."""
    cfg = phase2.load()
    d = dm.Dynasty(cfg, 11, "t")
    d.start(TID)
    r = dm.roster_json(d)
    rows = r["batters"] + r["pitchers"]
    assert all(x["dev"] and x["dev"]["last"] is None and x["dev"]["level"] in ("High", "Medium", "Low", "–") for x in rows)
    assert all(lo <= hi and 20 <= lo and hi <= 80 for x in rows for lo, hi in x["dev"]["pot"].values())
    assert all((x["dev"]["level"] == "–") == (x["year"] == "5th") for x in rows)
    assert {x["dev"]["level"] for x in rows} >= {"High", "Low"} or {x["dev"]["level"] for x in rows} >= {"Medium", "Low"}
    d.advance("game", True)
    d.sim_game()
    d.stage = "done"
    uid = {p.pid: p.uid for p in d.team.batters + dm.staff(d.team)}
    before = {x["pid"]: x["ratings"] for x in rows}
    d.new_year()
    r2 = dm.roster_json(d)
    now = {p.pid: p.uid for p in d.team.batters + dm.staff(d.team)}
    back = [x for x in r2["batters"] + r2["pitchers"] if now[x["pid"]] == uid[x["pid"]]]
    new = [x for x in r2["batters"] + r2["pitchers"] if now[x["pid"]] != uid[x["pid"]]]
    assert back and new and all(x["dev"]["last"] is None for x in new if now[x["pid"]] >= len(d.league.players)) and all(x["dev"]["last"] is not None for x in back)
    assert any(x["ratings"] != before[x["pid"]] for x in back)
    assert all(abs(sum(x["dev"]["last"].values()) - x["dev"]["last_total"]) < .25 for x in back)
    pg = dm.player_page_json(d, back[0]["pid"])
    assert pg["dev"] == back[0]["dev"]
    d2 = dm.load_bytes(cfg, dm.save_bytes(d))
    assert dm.roster_json(d2)["batters"][0]["dev"] == r2["batters"][0]["dev"]


def test_camp_and_the_users_cuts():
    """The offseason stops at the user's camp: the roster and the extras, how many to cut, the AI's suggestion; bad
    cuts are refused; the user's cuts are the ones made; the next season starts; a save in camp loads in camp."""
    cfg = phase2.load()
    d = dm.Dynasty(cfg, 13, "t")
    d.start(TID)
    d.advance("game", True)
    d.sim_game()
    d.stage = "done"
    with pytest.raises(ValueError):
        dm.camp_json(d)
    off = d.begin_offseason()
    assert d.camp_open() and d.year == 1 and d.stage == "done" and dm.summary_json(d)["camp"]
    c = dm.camp_json(d)
    need = phase8.CAMP_EXTRA
    assert c["need"] == need and len(c["players"]) == c["roster"] + sum(need.values()) and c["year"] == 2
    assert sum(x["status"] == "camp" for x in c["players"]) == sum(need.values()) and {x["status"] for x in c["players"]} == {"camp", "new", "returning"}
    assert all((x["line"] is not None) == (x["status"] == "returning") for x in c["players"])
    assert len(c["auto"]) == sum(need.values()) and len({x["uid"] for x in c["players"]}) == len(c["players"])
    for bad in (dm.leaving_json, lambda dd: dd.begin_offseason(), lambda dd: dd.persuade_player(0)):
        with pytest.raises(ValueError):
            bad(d)
    with pytest.raises(ValueError):
        d.finish_offseason(c["auto"][:-1])
    assert d.camp_open()
    d2 = dm.load_bytes(cfg, dm.save_bytes(d))
    assert d2.camp_open() and dm.camp_json(d2)["players"] == c["players"]
    # the user's own cuts: a returning bench bat and a returning reliever instead of two of the AI's picks
    by = {x["uid"]: x for x in c["players"]}
    auto_b = [u for u in c["auto"] if by[u]["side"] == "bat"]; auto_p = [u for u in c["auto"] if by[u]["side"] == "pit"]
    mine_b = next(x["uid"] for x in c["players"] if x["side"] == "bat" and x["role"] != "regular" and x["status"] == "returning" and x["uid"] not in auto_b
                  and sum(1 for y in c["players"] if y["side"] == "bat" and y["pos"] == x["pos"]) > 1)
    mine_p = next(x["uid"] for x in c["players"] if x["side"] == "pit" and x["status"] == "returning" and x["uid"] not in auto_p)
    cuts = [mine_b] + auto_b[1:] + [mine_p] + auto_p[1:]
    out = d.finish_offseason(cuts)
    team = d.team.batters + dm.staff(d.team)
    assert not d.camp_open() and d.year == 2 and d.stage == "regular" and len(team) == c["roster"]
    assert not {p.uid for p in team} & set(cuts) and {g[0] for g in out["cut"]} == set(cuts)
    assert {p.uid for p in team} == {x["uid"] for x in c["players"]} - set(cuts)
    assert {x[0] for x in out["arrived"]} == {x["uid"] for x in c["players"] if x["status"] != "returning"} - set(cuts)
    d.advance("game", True)                     # the new season plays
    assert d.pending is not None or d.reg_games


def test_the_draft_in_the_leaving_list():
    """Drafted players show their round; one who signed cannot be persuaded; one who did not sign is returning."""
    cfg = phase2.load()
    found = False
    for tid in (TID, 3, 40, 77, 150, 201):
        d = dm.Dynasty(cfg, 17, "t")
        d.start(tid)
        d.advance("game", True)
        d.sim_game()
        d.stage = "done"
        L = dm.leaving_json(d)
        plan = d.off_plan()
        mine = d.team.batters + dm.staff(d.team)
        assert {x["pid"] for x in L["drafted"]} == {p.pid for p in mine if plan[p.pid]["draft"]} and 400 < L["draft_picks"] < 470
        rows = {x["pid"]: x for x in L["players"]}
        for x in L["drafted"]:
            if x["signed"]:
                found = True
                r = rows[x["pid"]]
                assert r["status"] == "signed" and not r["can_ask"] and r["reason"] == f"MLB Draft, round {x['round']}"
                with pytest.raises(ValueError):
                    d.persuade_player(x["pid"])
            else:
                assert x["pid"] not in rows or x["year"] == "5th"
        if found:
            break
    assert found
