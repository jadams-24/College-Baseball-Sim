"""What a dynasty remembers (app/history.py), the user's rotation, and the save written during a long sim.

The season is cut short (the stage is set to done after a few days), as in tests/test_app_year2.py: careers, awards, records and
former players come from the same calls as after a full season.
"""
import os
import sys
import time

import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import dynasty as dm       # noqa: E402
from app import history             # noqa: E402
from config import phase2           # noqa: E402

TID = 120


def _done(cfg, seed=7, days=6):
    d = dm.Dynasty(cfg, seed, "t")
    d.start(TID)
    for _ in range(days):
        d.advance("day", False)
    d.stage = "done"
    return d


def test_careers_awards_and_former_players_survive_the_offseason(monkeypatch):
    monkeypatch.setattr(history, "STARTER_GS", 1)          # six days: a starter has one or two starts
    monkeypatch.setattr(history, "CLOSER_G", 1)
    cfg = phase2.load()
    d = _done(cfg)
    aw = history.awards_json(d)
    assert aw["hitter"]["side"] == "bat" and aw["pitcher"]["side"] == "pit" and len(aw["all_america"]) >= 9
    assert [x["slot"] for x in aw["all_america"]][:9] == ["C", "1B", "2B", "3B", "SS", "OF", "OF", "OF", "DH"]
    assert len({x["uid"] for x in aw["all_america"]}) == len(aw["all_america"])
    line = {p.uid: dm._bat_stats(d.bstats[p.pid]) for p in d.team.batters if d.bstats[p.pid][0] > 0}
    old, strength = {p.uid for p in d.team.batters + dm.staff(d.team)}, {t.tid: t.o + t.d for t in d.league.teams}
    d.new_year()
    now = {p.uid: p for p in d.team.batters + dm.staff(d.team)}
    a = history.of(d)
    # everyone who was here is still on the roster or in the former players, with a reason and his line
    assert old - set(now) == set(a["alumni"]) and all(x["exit"] for x in a["alumni"].values())
    for uid, st in line.items():
        lines = a["careers"][uid] if uid in now else a["alumni"][uid]["lines"]
        assert len(lines) == 1 and dm._bat_stats(history.unpack(lines[0][4])) == st
    assert set(a["careers"]) <= {p.uid for p in d.league.players}                # nobody else's leavers are kept
    assert a["awards"][1]["hitter"]["uid"] == aw["hitter"]["uid"] and any("National Hitter" in h for h in history.honors(d, aw["hitter"]["uid"]))
    j = history.history_json(d)
    assert j["program"][0]["year"] == 1 and j["movers"]["mine"]["tid"] == TID and len(j["alumni"]) == len(a["alumni"])
    assert np.std([t.o + t.d - strength[t.tid] for t in d.league.teams]) > .1      # the programs moved
    # the next season adds a second line to a returning regular, and the records hold both years
    back = []
    while not back:                                                              # until a returning batter has played
        d.advance("day", False)
        back = [p for p in d.team.batters if p.uid in line and d.bstats[p.pid][0] > 0]
    p = back[0]
    c = history.career_json(d, p)
    assert [s["year"] for s in c["seasons"]] == [1, 2] and c["total"]["h"] == sum(s["stats"]["h"] for s in c["seasons"])
    r = history.records_json(d)
    assert {x["year"] for k in ("h", "rbi", "r") for x in r["season"][k]["rows"]} <= {1, 2} and r["season"]["h"]["rows"] and r["national"]["hr"]["rows"][0]["year"] == 1
    d2 = dm.load_bytes(cfg, dm.save_bytes(d))
    assert history.records_json(d2) == r and history.history_json(d2) == history.history_json(d)
    # a dynasty saved before there was a history starts remembering now
    d2.archive = None
    assert history.history_json(d2)["since"] == 2 and dm.player_page_json(d2, p.pid)["career"]["seasons"][-1]["year"] == 2


def test_the_users_rotation_starts_in_order():
    cfg = phase2.load()
    d = dm.Dynasty(cfg, 7, "t")
    d.start(TID)
    t = d.team
    rp, w, m = t.relievers[0], list(t.weekend_sp), list(t.midweek_sp)
    d.set_rotation([rp.pid, w[2].pid, w[0].pid], [m[1].pid, m[0].pid])
    assert dm.lineup_json(d)["rotation"]["custom"] and [p.pid for p in d.team.weekend_sp] == [rp.pid, w[2].pid, w[0].pid]
    d2 = dm.load_bytes(cfg, dm.save_bytes(d))
    assert d2.rotation and [p.pid for p in d2.team.weekend_sp] == [rp.pid, w[2].pid, w[0].pid]
    d.advance("week", False)
    from engine.game2 import P_GS
    starts = {}
    for rec in d.results.values():
        if TID in (rec["home"], rec["away"]) and rec["weekend"]:
            pit = rec["box"]["home" if rec["home"] == TID else "away"]["pit"]
            starts[d.schedule[rec["i"]].day] = next(int(x[0]) for x in pit if x[1 + P_GS])
    assert starts and all(starts[k] == [rp.pid, w[2].pid, w[0].pid][k] for k in starts)
    with pytest.raises(ValueError):
        d.set_rotation([rp.pid, rp.pid, w[0].pid], [m[1].pid, m[0].pid])
    d.set_rotation(None, [])
    assert not d.rotation and len(d.team.weekend_sp) == 3


def test_a_sim_resumed_from_a_mid_day_save_plays_on_exactly():
    cfg = phase2.load()
    a = dm.Dynasty(cfg, 7, "t")
    a.start(TID)
    n, saves = [0], []

    def progress(d):
        n[0] += 1
        if n[0] in (3, 150):
            saves.append(dm.save_bytes(d))
    a.advance("week", False, progress)
    for blob in saves:
        d = dm.load_bytes(cfg, blob)
        assert 0 < len(d.reg_games) < len(a.reg_games)
        d.advance("week", False)
        assert d.reg_games == a.reg_games and d.bstats == a.bstats and d.pstats == a.pstats and d.today == a.today


def test_a_long_sim_saves_itself(monkeypatch, tmp_path):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    from app import dynasty_api
    monkeypatch.setattr(dynasty_api, "SAVE_DIR", tmp_path)
    monkeypatch.setattr(dynasty_api, "CHECKPOINT_SECONDS", 4)
    monkeypatch.setattr(dynasty_api, "CHECKPOINT_SHARE", 0)
    from app.api import app
    with TestClient(app) as c:
        did = c.post("/api/dynasties", json={"seed": 7}).json()["id"]
        assert c.get(f"/api/dynasties/{did}/progress").json()["known"] is False
        c.post(f"/api/dynasties/{did}/start", json={"tid": TID})
        c.post(f"/api/dynasties/{did}/sim", json={"target": "week", "pause_mine": False, "stops": []})
        for _ in range(600):
            p = c.get(f"/api/dynasties/{did}/progress").json()
            if not p["running"]:
                break
            time.sleep(.5)
        assert p["known"] and not p["error"] and p["checkpoint"]
        k = c.get(f"/api/dynasties/{did}/checkpoint").json()
        assert k["save"] and k["meta"]["seed"] == 7
        h = c.post("/api/dynasties/load", json={"save": k["save"]}).json()
        assert h["games_played"] == p["played"]
        assert c.get(f"/api/dynasties/{h['id']}/history").json()["team"] and c.get(f"/api/dynasties/{h['id']}/records").json()["order"]
        lu = c.get(f"/api/dynasties/{h['id']}/lineup").json()["rotation"]
        r = c.post(f"/api/dynasties/{h['id']}/rotation", json={"weekend": lu["weekend"][::-1], "midweek": lu["midweek"]})
        assert r.status_code == 200 and r.json()["rotation"]["weekend"] == lu["weekend"][::-1]
        assert c.post(f"/api/dynasties/{h['id']}/rotation", json={"weekend": lu["weekend"][:2], "midweek": lu["midweek"]}).status_code == 400
