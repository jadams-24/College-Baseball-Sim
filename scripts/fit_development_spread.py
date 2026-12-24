"""How much do players really change from one season to the next, beyond their class's mean? From the consecutive-season pairs of
data/wmt_player_seasons/aging_curves.csv (delta_sd, mean PA or BF of the pairs) and survivor_selection.csv (the year-to-year
correlation), two estimates of the SD of the change in true talent, in rating points (10 = one SD of individual talent):

  A  observed variance of the change less the binomial noise of both seasons
  B  from the correlation: talent variance x 2 (1 - corr / reliability)

Pairs run from 50 PA up, so the mean of 1/PA is above 1/mean PA: NOISE_X multiplies the noise for it (GUESS).
    python3 scripts/fit_development_spread.py            # prints the table; config.phase8 DEV_SD_POINTS cites it"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from config import phase2      # noqa: E402

NOISE_X = 1.25
RATE = {"batter": {"k_pct": "K", "bb_pct": "BB", "hr_pct": "HR"}, "pitcher": {"k_pct": "K", "bb_pct": "BB", "hr_pct": "HR"}}
a = pd.read_csv(ROOT / "data/wmt_player_seasons/aging_curves.csv")
s = pd.read_csv(ROOT / "data/wmt_player_seasons/survivor_selection.csv")
cfg = phase2.load()
rows = []
for role, m in RATE.items():
    for rate, r in m.items():
        g = cfg.talent[role][r]["groups"]
        ind = g["regular" if role == "batter" else "rp"]["sd_ind_logit"]
        q = a[(a.scope == "class") & (a.role == role) & (a.rate == rate) & a["class"].isin(["Fr", "So", "Jr"]) & (a.group == "all")]
        for _, x in q.iterrows():
            p = (x.level_t + x.level_t1) / 2
            noise = NOISE_X / (x.pairs_pa_mean * p * (1 - p))
            A = x.delta_sd ** 2 - 2 * noise
            corr = s[(s.role == role) & (s["class"] == x["class"]) & (s.rate == rate)].yoy_corr_survivors.iloc[0]
            tv = ind ** 2
            B = 2 * tv * (1 - corr * (tv + noise) / tv)
            f = lambda v: 10 * np.sqrt(max(v, 0)) / ind
            rows.append((role, r, x["class"], int(x.players), round(x.pairs_pa_mean), round(f(A), 1), round(f(B), 1)))
t = pd.DataFrame(rows, columns=["role", "rate", "class", "pairs", "PA", "A points", "B points"])
print(t.to_string(index=False))
w = t.pairs
for k in ("A points", "B points"):
    print(k, "pooled (root mean square, weighted by pairs):", round(float(np.sqrt((t[k] ** 2 * w).sum() / w.sum())), 1))
