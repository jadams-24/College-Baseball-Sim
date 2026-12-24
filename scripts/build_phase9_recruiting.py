"""The recruited offseason's fixed inputs (engine.roster recruited_fit), from fresh draws of the calibrated league:
the usage-weighted mean talent by side and tool, the linear value of a player, and the regression of a team's drawn
(o, d) on its roster's worth. The pools' first shift is iterated by scripts/check_recruiting.py --fit.

    python3 scripts/build_phase9_recruiting.py            # writes data/phase9/recruited_fit.json"""
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
LEAGUES = 24


def main():
    from config import phase2, phase8
    from engine import roster
    from engine.league import build_league
    from program import recruiting as rc
    cfg = phase2.load()
    value = {"bat": rc._bat_weights(), "pit": rc.ARM_WEIGHTS}
    m, tools, x, y = {"bat": [], "pit": []}, [], [], []
    for s in range(LEAGUES):
        L = build_league(cfg, np.random.Generator(np.random.PCG64(9000 + s)))
        t = roster.talent_means(L)
        m["bat"].append(t["bat"]); m["pit"].append(t["pit"]); tools.append(t["tools"])
        for q in L.teams:
            x.append(roster.roster_worth(q, value)); y.append((q.o, q.d))
    x, y = np.array(x), np.array(y)
    fit = [np.polyfit(x[:, k], y[:, k], 1) for k in (0, 1)]
    path = ROOT / "data" / "phase9" / "recruited_fit.json"
    old = json.loads(path.read_text()) if path.exists() else {}
    out = {"source": f"{LEAGUES} fresh leagues (seeds 9000-{9000 + LEAGUES - 1}), scripts/build_phase9_recruiting.py",
           "mean": {k: np.mean(v, axis=0).round(5).tolist() for k, v in m.items()},
           "tools": {k: round(float(np.mean([t[k] for t in tools])), 3) for k in tools[0]},
           "value": {k: np.round(v, 6).tolist() for k, v in value.items()},
           "o": [round(float(fit[0][1]), 5), round(float(fit[0][0]), 5)], "d": [round(float(fit[1][1]), 5), round(float(fit[1][0]), 5)],
           "r": [round(float(np.corrcoef(x[:, k], y[:, k])[0, 1]), 3) for k in (0, 1)],
           "first_shift": old.get("first_shift") or {"bat": [0.0] * 6, "pit": [0.0] * 6, "tools": {}}}
    path.write_text(json.dumps(out, indent=1) + "\n")
    print(out)


if __name__ == "__main__":
    main()
