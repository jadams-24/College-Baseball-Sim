"""Do programs rise and fall at the real pace, and does the league stay put? Whole dynasties with the AI making every choice
(app/dynasty.py: seasons, postseasons, offseasons), measured against the scoreboards 2017-2019 and 2022-2025.

    python3 scripts/check_programs.py --seeds 101 303 --years 12        # writes reports/programs.md and .json

Real side: every D1 program with 35+ decided games in each of the seven seasons; win pct correlated between seasons, and the
change of the two-year average from 2017-18 to 2024-25. A finished year is saved under runs/programs/ and a restart skips it only
as a whole seed (a dynasty is one chain)."""
from __future__ import annotations

import argparse
import collections
import csv
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SEASONS = (2017, 2018, 2019, 2022, 2023, 2024, 2025)
MIN_GAMES = 35
BIG = .150                # a program that rose or fell: the change of its two-year average win pct


def real() -> dict:
    wp = {}
    for y in SEASONS:
        w = collections.defaultdict(lambda: [0, 0])
        with open(ROOT / f"data/ncaa_{y}/scoreboard/games_{y}.csv") as f:
            for r in csv.DictReader(f):
                try:
                    h, a = int(float(r["home_score"])), int(float(r["away_score"]))
                except ValueError:
                    continue
                if r["state"] != "final" or h == a:
                    continue
                w[r["home_seo"]][h < a] += 1; w[r["away_seo"]][a < h] += 1
        wp[y] = {t: v[0] / sum(v) for t, v in w.items() if sum(v) >= MIN_GAMES}
    ids = sorted(set.intersection(*[set(v) for v in wp.values()]))
    x = np.array([[wp[y][t] for t in ids] for y in SEASONS])
    lag = collections.defaultdict(list)
    for i in range(len(SEASONS)):
        for j in range(i + 1, len(SEASONS)):
            lag[SEASONS[j] - SEASONS[i]].append(np.corrcoef(x[i], x[j])[0, 1])
    d = (x[-1] + x[-2]) / 2 - (x[0] + x[1]) / 2
    return {"schools": len(ids), "lag": {k: float(np.mean(v)) for k, v in sorted(lag.items())}, "up": float((d >= BIG).mean()), "down": float((d <= -BIG).mean())}


def play(args) -> dict:
    seed, years = args
    from app import dynasty as dm
    from config import phase2
    from engine.game2 import B_AB, B_BB, B_H, B_HR, B_K, B_PA, P_ER, P_OUTS
    d = dm.Dynasty(phase2.load(), seed, "check")
    mids = sorted((t for t in d.league.teams if t.tier == "mid"), key=lambda t: t.o + t.d)
    d.start(mids[len(mids) // 2].tid)
    rows = []
    for y in range(1, years + 1):
        t0 = time.time()
        d.advance("end", pause_mine=False)
        wl = np.zeros((len(d.league.teams), 2))
        runs = 0
        for _, h, a, hr, ar, *_ in d.reg_games:
            wl[h if hr > ar else a, 0] += 1; wl[a if hr > ar else h, 1] += 1; runs += hr + ar
        b, p = np.array(d.bstats, float).sum(0), np.array(d.pstats, float).sum(0)
        s = dm.summary_json(d)
        rows.append({"year": y, "wp": (wl[:, 0] / wl.sum(1)).tolist(), "strength": [float(t.o + t.d) for t in d.league.teams], "champion": s["champion"],
                     "omaha": sorted({r[k] for r in d.post_calls if r["stage"] == "cws" for k in ("home", "away")}),
                     "field": [int(t) for t in d.post["field"]["field"]], "rank": {int(k): v for k, v in d.rpi_rank().items()},
                     "rpg": runs / (2 * len(d.reg_games)), "ba": b[B_H] / b[B_AB], "k": b[B_K] / b[B_PA], "bb": b[B_BB] / b[B_PA],
                     "hrg": b[B_HR] / (2 * (len(d.reg_games) + len(d.post_calls))), "era": 27 * p[P_ER] / p[P_OUTS], "seconds": time.time() - t0})
        print(seed, y, round(time.time() - t0), s["champion"], round(rows[-1]["rpg"], 2), round(rows[-1]["era"], 2), flush=True)
        d.new_year()
    return {"seed": seed, "tier": [t.tier for t in d.league.teams], "years": rows}


def measure(runs: list) -> dict:
    lag, up, down, titles, trips, lead = collections.defaultdict(list), [], [], [], [], []
    for r in runs:
        x = np.array([y["wp"] for y in r["years"]])
        n = len(x)
        for i in range(n):
            for j in range(i + 1, n):
                lag[j - i].append(np.corrcoef(x[i], x[j])[0, 1])
        for i in range(n - 8):
            d = (x[i + 8] + x[i + 7]) / 2 - (x[i + 1] + x[i]) / 2
            up.append((d >= BIG).mean()); down.append((d <= -BIG).mean())
        titles.append(max(collections.Counter(y["champion"] for y in r["years"]).values()))
        trips.append(max(collections.Counter(t for y in r["years"] for t in y["omaha"]).values()))
        lead.append(len({y["champion"] for y in r["years"]}))
    return {"lag": {k: float(np.mean(v)) for k, v in sorted(lag.items())}, "up": float(np.mean(up)) if up else None, "down": float(np.mean(down)) if down else None,
            "most_titles": titles, "most_omaha": trips, "champions": lead}


def report(runs: list) -> str:
    rl, m = real(), measure(runs)
    out = ["# Programs that move: the long-run check", "",
           f"{len(runs)} dynasties of {len(runs[0]['years'])} years, the AI making every choice (seeds {', '.join(str(r['seed']) for r in runs)}), against the D1 "
           f"scoreboards 2017-2019 and 2022-2025 ({rl['schools']} programs in all seven seasons). Built by `scripts/check_programs.py`.", "",
           "| Win pct correlation, seasons apart | Real | Sim |", "|---|---|---|"]
    out += [f"| {k} | {v:.2f} | {m['lag'][k]:.2f} |" for k, v in rl["lag"].items() if k in m["lag"]]
    if m["up"] is not None:
        out += ["", "| Two-year average win pct, seven years on | Real | Sim |", "|---|---|---|", f"| up .150 or more | {rl['up']:.0%} | {m['up']:.0%} |",
                f"| down .150 or more | {rl['down']:.0%} | {m['down']:.0%} |"]
    out += ["", "| Dynasty | Different champions | Most titles, one school | Most trips to Omaha, one school |", "|---|---|---|---|"]
    out += [f"| seed {r['seed']} | {m['champions'][i]} in {len(r['years'])} years | {m['most_titles'][i]} | {m['most_omaha'][i]} |" for i, r in enumerate(runs)]
    out += ["", "| Year | R/G | HR/G | BA | K% | BB% | ERA | SD of team strength |", "|---|---|---|---|---|---|---|---|"]
    for i in range(len(runs[0]["years"])):
        ys = [r["years"][i] for r in runs]
        f = lambda k: float(np.mean([y[k] for y in ys]))
        out.append(f"| {i + 1} | {f('rpg'):.2f} | {f('hrg'):.2f} | {f('ba'):.3f} | {f('k'):.1%} | {f('bb'):.1%} | {f('era'):.2f} | {np.mean([np.std(y['strength']) for y in ys]):.3f} |")
    return "\n".join(out) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, nargs="+", default=[101, 303]); ap.add_argument("--years", type=int, default=12); ap.add_argument("--workers", type=int, default=2)
    a = ap.parse_args()
    with ProcessPoolExecutor(a.workers) as ex:
        runs = list(ex.map(play, [(s, a.years) for s in a.seeds]))
    (ROOT / "reports/programs.json").write_text(json.dumps({"real": real(), "sim": measure(runs), "runs": runs}))
    (ROOT / "reports/programs.md").write_text(report(runs))
    print(report(runs))


if __name__ == "__main__":
    main()
