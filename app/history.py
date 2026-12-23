"""What a dynasty remembers (2026-12-22, Install 8B): every active player's past seasons, the user's program's former players and
where they went, awards, school and national records, and every program's year-by-year record. App-side bookkeeping: it reads
the season's accumulators once the season is over and draws nothing, so games and rosters are the same with it or without.

State: Dynasty.archive (saved with the dynasty)
  careers   uid -> [[year, tid, class, side, line]]     finished seasons of players still in the league; line: the engine's row, int16 bytes
  alumni    uid -> {...}                               players who left the user's program, with their lines and their exit
  awards    year -> awards_json                        the finished years'
  programs  year -> {tid: [w, l, rank, reach, off, def, overall]}
  national  key -> [[value, name, tid, class, year, uid]]   single-season bests of this dynasty, top TOP_N
A dynasty saved before this starts remembering with the season it is in; earlier seasons are gone (`since`).
"""
from __future__ import annotations

import numpy as np

from app import schools
from app.world import staff

TOP_N = 10
# Awards and record books: display only, no rate of the engine. GUESS: the workload floors and one award value for hitters and pitchers.
# A hitter's value is his run value above the league's average bat (config.phase3 run weights, runs above average per event)
# plus what facing his opponents' pitching is worth; a pitcher's is the runs he saved against the league's average, on his
# opponents' hitting. Opponents: the mean run prevention and offense (log runs) of the teams on his team's schedule.
QUAL_PA, QUAL_OUTS = 2, 3            # per team game: the NCAA's qualifying floors
STARTER_GS, CLOSER_G = 8, 15
BAT = [("avg", "Batting average", True), ("hr", "Home runs", False), ("h", "Hits", False), ("rbi", "Runs batted in", False), ("r", "Runs", False), ("sb", "Stolen bases", False), ("ops", "OPS", True)]
PIT = [("era", "ERA", True), ("w", "Wins", False), ("k", "Strikeouts", False), ("sv", "Saves", False), ("ip", "Innings", False)]
CAREER_PA, CAREER_OUTS = 300, 300    # career rate records: at least this much playing time


def empty(year: int) -> dict:
    return {"since": int(year), "careers": {}, "alumni": {}, "awards": {}, "programs": {}, "national": {}}


def of(d) -> dict:
    if getattr(d, "archive", None) is None:
        d.archive = empty(d.year)
    return d.archive


def pack(row) -> bytes:
    return np.asarray([int(x) for x in row], np.int32).astype(np.int16).tobytes()


def unpack(b: bytes) -> list:
    return [int(x) for x in np.frombuffer(b, np.int16)]


def _stats(side: str, row) -> dict:
    from app.dynasty import _bat_stats, _pit_stats
    return _bat_stats(row) if side == "bat" else _pit_stats(row)


def _played(side: str, row) -> bool:
    from engine.game2 import B_G, P_G
    return row[B_G if side == "bat" else P_G] > 0


def _add(rows: list) -> list:
    return [sum(c) for c in zip(*rows)]


# ---- awards ------------------------------------------------------------------------------------------
def _value(d) -> dict:
    """pid -> the season's award value in runs (module header)."""
    from config import phase3
    from engine.game2 import B_2B, B_3B, B_BB, B_H, B_HBP, B_HR, B_K, B_PA, B_ROE, P_BF, P_OUTS, P_R
    w = phase3.load()["hands_batters"]["run_weights"]
    teams = d.league.teams
    opp = {t.tid: [] for t in teams}
    for _, h, a, *_ in d.all_games():
        opp[h].append(a); opp[a].append(h)
    od = {t: float(np.mean([teams[x].d for x in v])) if v else 0.0 for t, v in opp.items()}
    oo = {t: float(np.mean([teams[x].o for x in v])) if v else 0.0 for t, v in opp.items()}

    def raw(r):
        one = r[B_H] - r[B_2B] - r[B_3B] - r[B_HR]
        out = r[B_PA] - r[B_H] - r[B_BB] - r[B_HBP] - r[B_ROE]
        return (w["1B"] * one + w["2B"] * r[B_2B] + w["3B"] * r[B_3B] + w["HR"] * r[B_HR] + w["BB"] * r[B_BB] + w["HBP"] * r[B_HBP] + w["ROE"] * r[B_ROE]
                + w["OUT"] * out)
    tot_b, tot_p = _add(d.bstats), _add(d.pstats)
    if not tot_b[B_PA] or not tot_p[P_OUTS]:
        return {}
    base, rpa, ra = raw(tot_b) / tot_b[B_PA], tot_p[P_R] / tot_p[P_BF], tot_p[P_R] / tot_p[P_OUTS]
    out = {}
    for t in teams:
        for p in t.batters:
            r = d.bstats[p.pid]
            if r[B_PA]:
                out[p.pid] = raw(r) - (base - od[t.tid] * rpa) * r[B_PA]
        for p in staff(t):
            r = d.pstats[p.pid]
            if r[P_OUTS]:
                out[p.pid] = ra * (1 + oo[t.tid]) * r[P_OUTS] - r[P_R]
    return out


def _person(d, p, tid: int, value: float | None = None) -> dict:
    row = d.bstats[p.pid] if p.side == "bat" else d.pstats[p.pid]
    st = _stats(p.side, row)
    line = (f"{st['avg']:.3f}".lstrip("0") + f", {st['hr']} HR, {st['rbi']} RBI" if p.side == "bat"
            else f"{st['w']}-{st['l']}, {st['era']:.2f} ERA, {st['k']} K" + (f", {st['sv']} SV" if st["sv"] >= 5 else ""))
    return {"uid": int(p.uid), "pid": int(p.pid), "name": p.name, "tid": int(tid), "team": d.tname(tid), "year": p.year, "side": p.side,
            "pos": (p.pos or "").upper() if p.side == "bat" else ("RP" if p.group == "rp" else "SP"), "line": line, "me": tid == d.tid}


def awards_json(d) -> dict | None:
    """The season's awards once it is over: national hitter, pitcher and freshman of the year, the All-America team, and each
    conference's hitter and pitcher of the year. Cached per season."""
    if d.stage != "done":
        return None
    c = getattr(d, "_awards", None)
    if c is not None and c[0] == d.year:
        return c[1]
    from engine.game2 import B_PA, P_G, P_GS, P_OUTS
    v = _value(d)
    games = {}
    for _, h, a, *_ in d.all_games():
        games[h] = games.get(h, 0) + 1; games[a] = games.get(a, 0) + 1
    bats, sps, rps = [], [], []
    for t in d.league.teams:
        g = games.get(t.tid, 0)
        for p in t.batters:
            if p.pid in v and d.bstats[p.pid][B_PA] >= QUAL_PA * g:
                bats.append((v[p.pid], p, t.tid))
        for p in staff(t):
            r = d.pstats[p.pid]
            if p.pid not in v:
                continue
            if r[P_GS] >= STARTER_GS and r[P_OUTS] >= QUAL_OUTS * g:
                sps.append((v[p.pid], p, t.tid))
            elif r[P_GS] <= 2 and r[P_G] >= CLOSER_G:
                rps.append((v[p.pid], p, t.tid))
    key = lambda x: (-x[0], x[1].uid)
    bats.sort(key=key); sps.sort(key=key); rps.sort(key=key)
    who = lambda x: _person(d, x[1], x[2])
    team, used = [], set()
    for slot, ok in [(s, {s.lower()}) for s in ("C", "1B", "2B", "3B", "SS")] + [("OF", {"lf", "cf", "rf"})] * 3 + [("DH", None)]:
        x = next((x for x in bats if x[1].uid not in used and (ok is None or x[1].pos in ok)), None)
        if x:
            used.add(x[1].uid); team.append(dict(who(x), slot=slot))
    team += [dict(who(x), slot="SP") for x in sps[:3]] + [dict(who(x), slot="RP") for x in rps[:1]]
    fresh = sorted([x for x in bats + sps if x[1].year == "Fr"], key=key)
    confs = {}
    for t, c0 in d.real_conf.items():
        confs.setdefault(schools.conference_of(t, c0), set()).add(t)
    conf = {}
    for name in sorted(confs):
        b, s = next((x for x in bats if x[2] in confs[name]), None), next((x for x in sps if x[2] in confs[name]), None)
        conf[name] = {"full": schools.conference_full(name), "hitter": who(b) if b else None, "pitcher": who(s) if s else None}
    out = {"year": d.year, "hitter": who(bats[0]) if bats else None, "pitcher": who(sps[0]) if sps else None, "freshman": who(fresh[0]) if fresh else None,
           "all_america": team, "conference": conf, "mine_conf": schools.conference_of(d.tid, d.real_conf[d.tid])}
    d._awards = (d.year, out)
    return out


def honors(d, uid: int) -> list:
    """Every honor of one player, finished years and this one: ["Year 3 National Hitter of the Year", ...]."""
    years = dict(of(d)["awards"])
    now = awards_json(d)
    if now:
        years[d.year] = now
    out = []
    for y in sorted(years):
        a = years[y]
        for k, label in (("hitter", "National Hitter of the Year"), ("pitcher", "National Pitcher of the Year"), ("freshman", "National Freshman of the Year")):
            if a.get(k) and a[k]["uid"] == uid:
                out.append(f"Year {y} {label}")
        if any(x["uid"] == uid for x in a["all_america"]):
            out.append(f"Year {y} All-American")
        for name, c in a["conference"].items():
            for k in ("hitter", "pitcher"):
                if c.get(k) and c[k]["uid"] == uid:
                    out.append(f"Year {y} {name} {k.capitalize()} of the Year")
    return out


# ---- the season closes ---------------------------------------------------------------------------------
def close_season(d, plan: dict, kept: set, records: dict) -> None:
    """Called when the offseason starts, before anyone moves: this season's lines into every player's career, the awards, the
    programs' records, the national bests, and the user's leavers with where they went."""
    from app.dynasty import ratings_2080
    a, y = of(d), int(d.year)
    a["awards"][y] = awards_json(d)
    rank, rt = d.rpi_rank(), ratings_2080(d)
    reach = _reach(d, records)
    a["programs"][y] = {t: [r["w"], r["l"], rank.get(t), reach.get(t), rt[t]["off"], rt[t]["def"], rt[t]["overall"]] for t, r in records.items()}
    for t in d.league.teams:
        for p in t.batters + staff(t):
            row = d.bstats[p.pid] if p.side == "bat" else d.pstats[p.pid]
            if _played(p.side, row):
                a["careers"].setdefault(int(p.uid), []).append([y, int(t.tid), p.year, p.side, pack(row)])
    _national(d, a, y)
    for p in d.team.batters + staff(d.team):
        v = plan[p.pid]
        if v["stays"] or (p.pid in kept and p.year != "5th"):
            continue
        dr = v.get("draft") or {}
        why = (f"Drafted in round {dr['round']}, signed" if dr.get("signed") else "Used up his eligibility" if p.year == "5th" else
               {"Graduation": "Graduated", "Playing time": "Transferred out for playing time", "Transfer": "Transferred out"}.get(v["reason"], v["reason"] or "Left"))
        _alumnus(a, d, p, y, why, dr if dr.get("signed") else None)


def close_cuts(d, gone: list) -> None:
    """The user's cuts: players who had been on the roster join the former players; a camp invitee never played here."""
    a = of(d)
    by = {p.uid: p for p in gone}
    for uid, p in by.items():
        if any(line[1] == d.tid for line in a["careers"].get(int(uid), [])) or p.last_dev is not None:
            _alumnus(a, d, p, int(d.year), "Cut before the season", None)


def prune(d) -> None:
    """Forget the career lines of players who are out of the league (the user's former players keep theirs in `alumni`)."""
    a = of(d)
    here = {int(p.uid) for p in d.league.players}
    a["careers"] = {u: v for u, v in a["careers"].items() if u in here}


def _alumnus(a: dict, d, p, year: int, why: str, draft: dict | None) -> None:
    lines = [x for x in a["careers"].get(int(p.uid), [])]
    a["alumni"][int(p.uid)] = {"name": p.name, "side": p.side, "pos": (p.pos or "").upper() if p.side == "bat" else "P", "class": p.year, "left": year, "exit": why,
                               "round": draft["round"] if draft else None, "pick": draft["pick"] if draft else None, "lines": lines}


def _reach(d, records: dict) -> dict:
    out = {t: r.get("reach") for t, r in records.items()}
    nc = d.post.get("ncaa")
    if nc:
        out[nc["runner_up"]], out[nc["champion"]] = "final", "title"
    return out


def _national(d, a: dict, y: int) -> None:
    games = {}
    for _, h, w, *_ in d.all_games():
        games[h] = games.get(h, 0) + 1; games[w] = games.get(w, 0) + 1
    for cols, side in ((BAT, "bat"), (PIT, "pit")):
        rows = []
        for t in d.league.teams:
            for p in (t.batters if side == "bat" else staff(t)):
                row = d.bstats[p.pid] if side == "bat" else d.pstats[p.pid]
                if _played(side, row):
                    s = _stats(side, row)
                    rows.append((s, p, t.tid, (s["pa"] >= QUAL_PA * games.get(t.tid, 0)) if side == "bat" else (s["outs"] >= QUAL_OUTS * games.get(t.tid, 0))))
        for k, _, rate in cols:
            pool = [[_num(k, s), p.name, int(tid), p.year, y, int(p.uid)] for s, p, tid, q in rows if q or not rate]
            a["national"][k] = _top(a["national"].get(k, []) + pool, k)


def _num(k: str, s: dict) -> float:
    return s["outs"] if k == "ip" else s[k]


def _top(rows: list, k: str) -> list:
    return sorted(rows, key=lambda r: (r[0] if k == "era" else -r[0], r[4], r[5]))[:TOP_N]


def _show(k: str, v) -> str:
    return f"{v:.3f}".lstrip("0") if k in ("avg", "ops") and v < 1 else f"{v:.3f}" if k in ("avg", "ops") else f"{v:.2f}" if k == "era" else f"{v // 3}.{v % 3}" if k == "ip" else str(v)


# ---- what the screens read --------------------------------------------------------------------------------
def career_json(d, p) -> dict:
    """The player page's career: finished seasons, the one in progress, and the totals; honors."""
    past = of(d)["careers"].get(int(p.uid), [])
    now = d.bstats[p.pid] if p.side == "bat" else d.pstats[p.pid]
    rows = [{"year": y, "tid": t, "team": d.tabbr(t), "cls": c, "stats": _stats(p.side, unpack(b))} for y, t, c, _, b in past if y != d.year]
    raws = [unpack(b) for y, _, _, _, b in past if y != d.year]
    if _played(p.side, now):
        rows.append({"year": d.year, "tid": d.players[p.pid][1], "team": d.tabbr(d.players[p.pid][1]), "cls": p.year, "stats": _stats(p.side, now)}); raws.append(list(now))
    return {"seasons": rows, "total": _stats(p.side, _add(raws)) if len(raws) > 1 else None, "honors": honors(d, int(p.uid))}


def _school_lines(d) -> list:
    """(uid, name, class, year, side, row) of every season played for the user's program that is remembered, this one included."""
    a, out = of(d), []
    names = {int(p.uid): p.name for p in d.team.batters + staff(d.team)}
    for uid, al in a["alumni"].items():
        out += [(uid, al["name"], c, y, s, unpack(b)) for y, t, c, s, b in al["lines"] if t == d.tid]
    for uid, name in names.items():
        if uid not in a["alumni"]:
            out += [(uid, name, c, y, s, unpack(b)) for y, t, c, s, b in a["careers"].get(uid, []) if t == d.tid and not (y == d.year and d.stage == "done" and not d.camp_open())]
    if not d.camp_open():
        for p in d.team.batters + staff(d.team):
            row = d.bstats[p.pid] if p.side == "bat" else d.pstats[p.pid]
            if _played(p.side, row):
                out.append((int(p.uid), p.name, p.year, d.year, p.side, list(row)))
    return out


def records_json(d) -> dict:
    """School records (single season and career) and this dynasty's national single-season bests."""
    lines, a = _school_lines(d), of(d)
    here = {int(p.uid): int(p.pid) for p in d.team.batters + staff(d.team)}
    wl = {y: sum(v[d.tid][:2]) for y, v in a["programs"].items() if d.tid in v}
    played = sum(d.records().get(d.tid, [0, 0]))
    season, career = {}, {}
    for cols, side in ((BAT, "bat"), (PIT, "pit")):
        ours = [x for x in lines if x[4] == side]
        by = {}
        for x in ours:
            by.setdefault(x[0], []).append(x)
        for k, label, rate in cols:
            pool = []
            for uid, name, c, y, _, row in ours:
                s, g = _stats(side, row), wl.get(y, played)
                if not rate or (s["pa"] >= QUAL_PA * g if side == "bat" else s["outs"] >= QUAL_OUTS * g) and g:
                    pool.append([_num(k, s), name, d.tid, c, y, uid])
            season[k] = {"label": label, "rows": [_rec(d, k, r, here) for r in _top(pool, k) if k in ("era", "avg", "ops") or r[0] > 0]}
            pool = []
            for uid, xs in by.items():
                s = _stats(side, _add([x[5] for x in xs]))
                if not rate or (s["pa"] >= CAREER_PA if side == "bat" else s["outs"] >= CAREER_OUTS):
                    ys = sorted(x[3] for x in xs)
                    pool.append([_num(k, s), xs[-1][1], d.tid, f"{ys[0]}–{ys[-1]}" if ys[0] != ys[-1] else str(ys[0]), ys[-1], uid])
            career[k] = {"label": label, "rows": [_rec(d, k, r, here) for r in _top(pool, k) if k in ("era", "avg", "ops") or r[0] > 0]}
    nat = {k: {"label": label, "rows": [_rec(d, k, r, {}) for r in a["national"].get(k, [])]} for k, label, _ in BAT + PIT}
    return {"team": d.tname(d.tid), "since": a["since"], "season": season, "career": career, "national": nat, "order": [k for k, _, _ in BAT + PIT],
            "floors": {"season": "2 plate appearances or 1 inning per team game", "career": f"{CAREER_PA} plate appearances or {CAREER_OUTS // 3} innings"}}


def _rec(d, k: str, r: list, here: dict) -> dict:
    v, name, tid, cls, year, uid = r
    return {"value": _show(k, v), "name": name, "tid": tid, "team": d.tabbr(tid), "cls": cls, "year": year, "pid": here.get(uid), "me": tid == d.tid, "active": uid in here}


def program_json(d, tid: int) -> list:
    """A program year by year: record, RPI rank, postseason, its 20-80 ratings; newest first."""
    label = {None: "", "regional": "Regional", "super": "Super regional", "omaha": "Omaha", "final": "National runner-up", "title": "National champions"}
    out = []
    for y, v in sorted(of(d)["programs"].items(), reverse=True):
        if tid in v:
            w, l, rk, reach, off, de, ov = v[tid]
            out.append({"year": y, "w": w, "l": l, "rpi_rank": rk, "reach": label.get(reach, reach), "off": off, "def": de, "overall": ov})
    return out


def history_json(d) -> dict:
    """The History tab: the program year by year, the former players, awards by year, the champions, the risers and fallers."""
    from app.dynasty import ratings_2080
    a = of(d)
    al = []
    for uid, x in a["alumni"].items():
        rows = [unpack(b) for _, t, _, _, b in x["lines"] if t == d.tid]
        al.append({k: x[k] for k in ("name", "pos", "side", "class", "left", "exit", "round", "pick")} | {"seasons": len(rows), "stats": _stats(x["side"], _add(rows)) if rows else None, "honors": honors(d, uid)})
    al.sort(key=lambda x: (-x["left"], x["round"] or 99, x["name"]))
    yrs = dict(a["awards"])
    now = awards_json(d)
    if now:
        yrs[d.year] = now
    movers = None
    if a["programs"]:
        last = a["programs"][max(a["programs"])]
        cur = ratings_2080(d)
        if max(a["programs"]) < d.year:
            ch = sorted(((cur[t]["overall"] - last[t][6], t) for t in cur if t in last), key=lambda x: (-x[0], x[1]))
            f = lambda x: {"tid": x[1], "name": d.tname(x[1]), "change": x[0], "overall": cur[x[1]]["overall"], "me": x[1] == d.tid}
            movers = {"up": [f(x) for x in ch[:8]], "down": [f(x) for x in ch[::-1][:8]], "mine": next(f(x) for x in ch if x[1] == d.tid)}
    return {"team": d.tname(d.tid), "since": a["since"], "year": d.year, "program": program_json(d, d.tid), "seasons": getattr(d, "history", []), "alumni": al,
            "awards": [yrs[y] for y in sorted(yrs, reverse=True) if yrs[y]], "movers": movers}
