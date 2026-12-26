# Recruiting: does talent keep its shape, and does good recruiting pay?

## The league (`scripts/check_recruiting.py --years 12 --seeds 1 2`)
Offseasons only, with seasons decided by team strength. `s` is team strength (log runs), `sd` its spread, `ind_sd` the spread of players' talent, `m_` a role group's mean talent, `Fr` and `up` the shares of freshmen and of fourth- and fifth-years. The win pct correlation runs below the full sim's here because these coin-flip seasons are noisier; `reports/programs.md` has the full sim's.

```
measure            fresh league   recruited (later years)
sd_o               0.255 (0.016)     0.256
o_p4               0.306 (0.025)     0.263
sd_o_p4            0.101 (0.005)     0.136
o_mid              0.015 (0.015)    -0.027
sd_o_mid           0.156 (0.009)     0.213
o_low             -0.232 (0.051)    -0.211
sd_o_low           0.223 (0.028)     0.197
sd_d               0.280 (0.022)     0.248
d_p4               0.260 (0.047)     0.301
sd_d_p4            0.173 (0.008)     0.141
d_mid              0.007 (0.027)     0.006
sd_d_mid           0.194 (0.012)     0.205
d_low             -0.219 (0.042)    -0.171
sd_d_low           0.287 (0.044)     0.176
sd_s               0.492 (0.038)     0.493
s_p4               0.566 (0.063)     0.563
sd_s_p4            0.232 (0.012)     0.260
s_mid              0.021 (0.029)    -0.022
sd_s_mid           0.288 (0.015)     0.406
s_low             -0.451 (0.080)    -0.382
sd_s_low           0.455 (0.078)     0.357
ind_sd_bat         0.132 (0.004)     0.130
m_regular          0.004 (0.007)    -0.008
sd_regular         0.114 (0.004)     0.118
m_bench           -0.127 (0.006)    -0.118
sd_bench           0.115 (0.005)     0.117
ind_sd_pit         0.793 (0.041)     0.814
m_sp_weekend       0.228 (0.053)     0.403
sd_sp_weekend      0.755 (0.041)     0.738
m_sp_midweek      -0.165 (0.056)    -0.386
sd_sp_midweek      0.832 (0.042)     0.836
m_rp              -0.081 (0.051)    -0.047
sd_rp              0.782 (0.042)     0.788
Fr_p4              0.282 (0.009)     0.273
up_p4              0.213 (0.006)     0.230
Fr_mid             0.262 (0.004)     0.256
up_mid             0.242 (0.008)     0.238
Fr_low             0.224 (0.008)     0.227
up_low             0.274 (0.008)     0.257
win pct correlation, real .59 .52 .46 .40 .42 .41 .41 .37: 0.57 0.46 0.39 0.35 0.33 0.29 0.26 0.27
```

## The user (2026-12-24)
A scripted coach who works from the screens (rankings, rating ranges, the race, the hours) against the same school left to its staff; same seeds, nine years, three schools, two or three seeds each. 0.1 of strength is worth 1.2 wins in 56 games (`reports/programs.json`).

| | Years 2-4 | Years 7-9 |
|---|---|---|
| Extra strength | about .28 | about .47 |
| Extra wins a season | about 3 | about 5 to 6 |

The script does not have to respect the scholarship budget, which a user does. With action points a quarter higher the edge was about 9 wins and Memphis sat at No. 1 for years, so the values shipped are the ones that gave this table. With the wider development added the same day, two schools on one seed gave edges of .33 (years 2-4) and about .4 (years 7-8).

With recruiting depth (2026-12-25), three schools on two seeds (Little Rock, Memphis, Michigan), the script now held to its budget and not using juniors, showcases, visits on home weekends or flips: .25 extra strength in years 2-4 (about 3 wins a season) and .45 in years 7-10 (about 5).
