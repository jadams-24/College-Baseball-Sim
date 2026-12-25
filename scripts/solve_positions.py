"""Solve engine/positions.py's two inputs on fresh leagues: the weights (position x trait) at which the players at each position
differ from their teammates as the 2025 profiles do, and the mean glove at each position the errors are read against.

    python3 scripts/solve_positions.py            # writes data/phase10/position_fit.json"""
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from config import phase2, phase10           # noqa: E402
from engine import positions                   # noqa: E402
from engine.league import build_league          # noqa: E402

CENTER, LEAGUES = 50.0, 6
path = phase10.DATA / "position_fit.json"
cfg = phase2.load()
order = phase10.TRAITS + ("glove",)


def run(weight, gm):
    phase10._P = None
    path.write_text(json.dumps({"center": CENTER, "weight": weight, "glove_mean": gm}, indent=1) + "\n")
    got = {p: [] for p in weight}
    for s in range(LEAGUES):
        L = build_league(cfg, np.random.Generator(np.random.PCG64(9200 + s)))
        positions.shape(cfg, L, np.random.default_rng(s))
        for t in L.teams:
            ps = [p for p in t.batters if p.group == "regular"]
            x = positions.traits(ps, cfg.talent); x = x - x.mean(axis=0)
            for p, row in zip(ps, x):
                got[p.pos].append(row)
    return {p: np.mean(v, axis=0) for p, v in got.items()}


path.write_text(json.dumps({"center": CENTER, "weight": {}, "glove_mean": {}}))
want = phase10.profiles()["want"]
w, gm = {p: {k: want[p][k] for k in order} for p in want}, {}
for it in range(14):
    m = run(w, gm)
    gm = {p: round(float(m[p][-1]), 3) for p in m}
    gap = np.array([[want[p][k] - m[p][i] for i, k in enumerate(order)] for p in m])
    print(it, "rms gap", round(float(np.sqrt((gap ** 2).mean())), 3), "worst", round(float(np.abs(gap).max()), 3), flush=True)
    if it == 13 or np.abs(gap).max() < 0.05:
        break
    for r, p in zip(gap, m):
        for g, k in zip(r, order):
            w[p][k] = round(w[p][k] + 0.9 * float(g), 3)
m = run(w, gm)
print("        " + " ".join(f"{k:>13s}" for k in order))
for p in m:
    print(f"{p:3s}     " + " ".join(f"{m[p][i]:6.2f}/{want[p][k]:5.2f} " for i, k in enumerate(order)))
