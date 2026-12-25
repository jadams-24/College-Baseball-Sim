"""How hitters differ by position, 2025 play-by-play (Division I games of the WMT sample): each position's rates against the
rest of the same team's bats, as log-odds, and in SDs of individual talent. A player's position is the one he fields most
(the fielder with the most credits at a position in a team-game); a hitter with 30+ PA who is never that fielder is a DH.

    python3 scripts/build_position_profiles.py            # writes data/phase10/position_profiles.json"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
from config import phase2, phase6                        # noqa: E402
from lib.players import _toks, SUFFIX, load_pa, name_map       # noqa: E402

P = ROOT / "data/ncaa_2025/pbp/parsed"
POS = ("c", "1b", "2b", "3b", "ss", "lf", "cf", "rf")
MIN_PA = 30          # GUESS (statistical threshold)
RIDGE = 20.0         # GUESS: pseudo-trials at the team's rate, so a thin team does not dominate


def main():
    pa = load_pa()
    meta = pd.read_csv(P / "games_meta_2025.csv")
    pa = pa[pa.game_id.isin(meta.game_id)]
    f = pd.read_csv(P / "fielding_2025.csv.gz")
    f = f[f.game_id.isin(meta.game_id) & f.position.isin(POS)].copy()
    fm = name_map(f, "team_id", "name")
    f["key"] = [fm[(t, n)] for t, n in zip(f.team_id, f.name)]
    modal = f.groupby(["game_id", "team_id", "position", "key"]).size().rename("n").reset_index().sort_values("n").drop_duplicates(["game_id", "team_id", "position"], keep="last")
    main_pos = modal.groupby(["team_id", "key", "position"]).size().rename("g").reset_index().sort_values("g").drop_duplicates(["team_id", "key"], keep="last").set_index(["team_id", "key"]).position
    pa = pa.rename(columns={"bat_team_id": "team", "bkey": "key"})
    r = pa.result
    d = pd.DataFrame({"team": pa.team, "key": pa.key, "pa": 1, "K": r == "K", "BB": r.isin(["BB", "IBB"]), "HBP": r == "HBP", "HR": r == "HR",
                      "bip": ~r.isin(["K", "BB", "IBB", "HBP"]), "1B": r == "1B", "XB": r.isin(["2B", "3B"])})
    g = d.groupby(["team", "key"]).sum(numeric_only=False).astype(float)
    g["hit"] = g["1B"] + g["XB"]
    g["inplay"] = g.bip - g.HR
    # steal attempts: runner on first, second open
    run = pd.read_csv(P / "runners_2025.csv.gz")
    run = run[run.game_id.isin(meta.game_id) & (run.kind != "out")].copy()
    rm = name_map(run, "team_id", "name")
    run["key"] = [rm[(t, n)] for t, n in zip(run.team_id, run.name)]
    ob = run[run.kind == "onbase"]
    occ2 = set(ob[ob.on_base == 2].play_by_play_id)
    opp = ob[(ob.on_base == 1) & ~ob.play_by_play_id.isin(occ2)].groupby(["team_id", "key"]).size()
    att = run[run.kind.isin(["stolen base", "caught stealing"]) & (run.on_base == 1)].groupby(["team_id", "key"]).size()
    opp.index.names = att.index.names = main_pos.index.names = ["team", "key"]
    g["opp"], g["att"] = opp.reindex(g.index).fillna(0), att.reindex(g.index).fillna(0)
    g["att"] = np.minimum(g.att, g.opp)
    g["pos"] = main_pos.reindex(g.index)
    # a DH only when the name can be trusted: at least 30 PA and a team whose fielders were matched
    known = g.pos.notna()
    g.loc[~known & (g.pa >= MIN_PA), "pos"] = "dh"
    g = g[g.pos.notna()]
    print("matched share of PA with a fielding position", round(float(g[g.pos != "dh"].pa.sum() / g.pa.sum()), 3))
    rates = {"K": ("K", "pa"), "BB": ("BB", "pa"), "HBP": ("HBP", "pa"), "HR": ("HR", "bip"), "BABIP": ("hit", "inplay"), "XBH": ("XB", "hit"), "speed": ("att", "opp")}
    tal = phase2.load().talent["batter"]
    sp = phase6.load()["fielding6"]["speed"]["attempt"]
    sd = {k: tal[k]["groups"]["regular"]["sd_ind_logit"] for k in rates if k != "speed"}
    sd["speed"] = sp.get("sd_logit_within_tier", sp["sd_logit"])
    out, z = {}, {}
    team = g.groupby(level="team").sum(numeric_only=True)
    lo = lambda p: np.log(p / (1 - p))
    for pos in POS + ("dh",):
        m = g[g.pos == pos]
        out[pos], z[pos] = {"players": int(len(m)), "pa": int(m.pa.sum())}, {}
        for k, (x, n) in rates.items():
            league = g[x].sum() / g[n].sum()
            t = team.loc[m.index.get_level_values("team")]
            base = (t[x].values - m[x].values + RIDGE * league) / (t[n].values - m[n].values + RIDGE)      # the rest of his team
            exp = float((base * m[n].values).sum())
            v = float(lo(m[x].sum() / m[n].sum()) - lo(exp / m[n].sum()))
            # against the rest of the team: an eighth of the team is the position itself, so the gap to the whole team is 8/9 of it
            out[pos][k] = round(v * 8 / 9, 4)
            z[pos][k] = round(v * 8 / 9 / sd[k], 3)
            out[pos][k + "_se"] = round(float(np.sqrt(1 / (m[n].sum() * league * (1 - league)) + sd[k] ** 2 / max(len(m), 1))), 4)
    # center: the nine positions weigh the same in a lineup
    for k in rates:
        c = np.mean([z[p][k] for p in z])
        for p in z:
            z[p][k] = round(z[p][k] - c, 3)
    j = {"source": "2025 play-by-play (WMT sample), scripts/build_position_profiles.py", "log_odds": out, "sd": z, "conf": "B"}
    (ROOT / "data/phase10/position_profiles.json").write_text(json.dumps(j, indent=1) + "\n")
    print(pd.DataFrame(z).T.to_string()); print(pd.DataFrame(out).T[["players", "pa"]].T.to_string()); print({k: out["cf"][k + "_se"] / sd[k] for k in rates})


main()
