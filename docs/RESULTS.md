# Validation results

Produced by `scripts/validate.py` on 2026-12-27, against data fetched from the
exchanges' own endpoints. Reproduce with the commands in each section.

**Read the caveats before the numbers.** The usable sample is 11 monthly
periods on one of the two markets. That is enough to tell whether the plumbing
is sound and whether the ranking is monotonic. It is not enough to estimate a
Sharpe ratio, and nothing here should be read as a performance forecast.

## Why the backtest covers TPEx only

Both exchanges serve arbitrary historical dates, and both adapters were
exercised against live data. But TWSE rate limits by IP and answers a bodyless
`HTTP 307` once it decides a client is going too fast. From this cloud
environment that limit was reached repeatedly even at a 10-15 second request
interval, so only 99 sessions of TWSE history could be assembled against 320
for TPEx. Ninety-nine sessions, with an 80-session history requirement, leaves
a single formation date — too few for even one completed holding period.

The backtest and IC below therefore run on TPEx (`.TWO`). The current book runs
on both markets, since that needs only the recent window. Re-running the fetch
from a residential connection should assemble full TWSE history; see the
fetching notes in the README.

## Factor and composite rank IC, TPEx, 2025-09 to 2026-12

```
FACTOR RANK IC vs FORWARD 1M RETURN (non-overlapping month-ends)
==============================================================================
formation_date   n  flow_intensity_20  flow_persistence_20  trust_accel  foreign_hold_chg_20  flow_breadth_20  score
    2025-12-31 146             -0.080               -0.088       -0.134               -0.022           -0.117 -0.087
    2026-01-30 189              0.022               -0.087        0.040                0.014           -0.031 -0.011
    2026-02-26 169              0.083                0.044       -0.078                0.156            0.131  0.098
    2026-03-31 168              0.223                0.173       -0.102                0.175            0.238  0.241
    2026-04-30 184              0.027                0.054        0.094                0.036            0.030  0.074
    2026-05-29 218              0.021               -0.069        0.074                0.070            0.119  0.056
    2026-06-30 245             -0.035               -0.079        0.074                0.089           -0.028 -0.035
    2026-07-31 197              0.093                0.074       -0.060                0.253            0.034  0.130
    2026-08-31 164             -0.103               -0.125       -0.010               -0.085           -0.121 -0.136
    2026-09-30 165              0.017                0.026       -0.087               -0.017           -0.021 -0.013
    2026-10-30 192              0.093                0.111       -0.024                0.092            0.137  0.103

  flow_intensity_20      mean=+0.0329  hit=73%  t=+1.20  n=11
  flow_persistence_20    mean=+0.0033  hit=55%  t=+0.11  n=11
  trust_accel            mean=-0.0192  hit=36%  t=-0.80  n=11
  foreign_hold_chg_20    mean=+0.0694  hit=73%  t=+2.34  n=11
  flow_breadth_20        mean=+0.0340  hit=55%  t=+1.00  n=11
  score                  mean=+0.0382  hit=55%  t=+1.18  n=11

==============================================================================
FACTOR RANK IC (overlapping, every 5 sessions - t-stats optimistic)
==============================================================================
  flow_intensity_20      mean=+0.0278  hit=66%  t=+1.91  n=44
  flow_persistence_20    mean=+0.0018  hit=50%  t=+0.14  n=44
  trust_accel            mean=+0.0074  hit=48%  t=+0.56  n=44
  foreign_hold_chg_20    mean=+0.0282  hit=64%  t=+1.59  n=44
  flow_breadth_20        mean=+0.0457  hit=75%  t=+3.08  n=44
```

```
FACTOR RANK IC (overlapping, every 5 sessions - t-stats optimistic)
==============================================================================
  flow_intensity_20      mean=+0.0278  hit=66%  t=+1.91  n=44
  flow_persistence_20    mean=+0.0018  hit=50%  t=+0.14  n=44
  trust_accel            mean=+0.0074  hit=48%  t=+0.56  n=44
  foreign_hold_chg_20    mean=+0.0282  hit=64%  t=+1.59  n=44
  flow_breadth_20        mean=+0.0457  hit=75%  t=+3.08  n=44
  score                  mean=+0.0267  hit=57%  t=+1.75  n=44

==============================================================================
MEAN FORWARD RETURN BY SCORE BUCKET (q5 = highest score)
```

## Forward return by score bucket

```
MEAN FORWARD RETURN BY SCORE BUCKET (q5 = highest score)
==============================================================================
  q1                 +0.25%
  q2                 +0.86%
  q3                 +2.14%
  q4                 +3.56%
  q5                 +3.70%
  top_minus_bottom   +3.46%

  periods=11  top-bucket win rate=73%

==============================================================================
BACKTEST (monthly rebalance, net of Taiwan costs)
```

## Backtest, monthly rebalance, net of Taiwan costs

```
BACKTEST (monthly rebalance, net of Taiwan costs)
==============================================================================
formation_date entry_date  exit_date  n_positions  gross_return  cost  net_return  turnover
    2025-12-31 2026-01-02 2026-02-02           18         -5.52  0.78       -6.31    100.00
    2026-01-30 2026-02-02 2026-03-02           18         10.08  0.78        9.30    100.00
    2026-02-26 2026-03-02 2026-04-01           18          5.42  0.59        4.83     74.99
    2026-03-31 2026-04-01 2026-05-04           17         21.18  0.68       20.50     86.23
    2026-04-30 2026-05-04 2026-06-01           18         24.23  0.64       23.59     81.76
    2026-05-29 2026-06-01 2026-07-01           18         -4.06  0.71       -4.77     90.40
    2026-06-30 2026-07-01 2026-08-03           18         -8.12  0.58       -8.70     73.96
    2026-07-31 2026-08-03 2026-09-01           18          9.73  0.68        9.05     86.38
    2026-08-31 2026-09-01 2026-10-01           18         -3.97  0.67       -4.65     85.74
    2026-09-30 2026-10-01 2026-11-02           18         -5.70  0.72       -6.42     91.12
    2026-10-30 2026-11-02 2026-12-01           18        -10.85  0.65      -11.50     83.08

  n_periods            11
  total_return         0.1970
  cagr                 0.2167
  vol_annual           0.4164
  sharpe               0.6528
  sortino              2.9889
  max_drawdown         -0.2512
  hit_rate             0.4545
  avg_monthly          0.0227
  best_month           0.2359
  worst_month          -0.1150
  avg_turnover         0.8670
  avg_cost_drag        0.0068
  gross_avg_monthly    0.0295

==============================================================================
CURRENT BOOK as of 2026-12-24
```

## What these numbers say

**The ranking is monotonic, and that is the strongest result here.** Mean
forward return rises across every bucket — +0.25%, +0.86%, +2.14%, +3.56%,
+3.70% — with the top bucket beating the bottom by 3.46% a month in 73% of
periods. Monotonicity across all five buckets is harder to produce by chance
than a good top bucket alone, and it is the result least sensitive to the
portfolio rules layered on top. Note though that most of the separation happens
between q1 and q4; q5 barely improves on q4, which argues for holding a wider
slice of the top than a very concentrated one.

**Composite IC is in the normal range for a usable equity signal.** Mean rank IC
of +0.038 at month-ends (t = +1.18, n = 11) and +0.027 on overlapping windows
(t = +1.75, n = 44). This is the range a cross-sectional signal should sit in;
numbers far above it on a sample this short usually mean a data problem rather
than an edge. Neither t-statistic clears the conventional bar of 2, and with 11
periods neither could be expected to.

**Returns are driven by a minority of months.** Net total return of +19.7% over
11 months came with a 45% hit rate: two months made +23.6% and +20.5%, and the
rest roughly cancelled. A Sharpe of 0.65 computed on 11 observations has error
bars wide enough to include both zero and 1.5. Treat the distribution, not the
average, as the finding — a signal that pays off in bursts needs position
sizing and patience that a smoother one does not.

**The last three months were negative** (-4.65%, -6.42%, -11.50%), against a
-25.1% peak-to-trough drawdown. Whether that is ordinary variance or the signal
decaying cannot be told from this sample. It does mean the method is being
handed over mid-drawdown, which is worth knowing before sizing into it.

### One factor did not work

`trust_accel` — investment-trust acceleration, weighted 0.20 — had a **negative**
mean rank IC of -0.019 at month-ends, positive in only 36% of periods. On this
sample it subtracted from the composite rather than adding to it.

The weights have deliberately **not** been refitted in response. Dropping or
reweighting a factor on 11 observations is exactly the overfitting the method
doc warns against, and would produce a better-looking curve and a worse method.
Two things are worth knowing before acting on it:

- The test was on TPEx only. Investment trusts are benchmarked against indices
  dominated by listed large caps, so the OTC board is where their behaviour
  should look *least* like the thesis behind the factor. The factor deserves a
  TWSE test before any verdict.
- `foreign_hold_chg_20`, by contrast, was the strongest single factor
  (mean IC +0.069, t = +2.34, positive in 73% of periods). The ownership-register
  confirmation is doing real work, which is the part of the thesis most worth
  keeping.

If a TWSE test reproduces the negative reading, the honest response is to drop
the factor and redistribute its weight across the remaining four — not to tune
it.

## Reproducing

```bash
# TPEx validation (backtest, IC, buckets)
python scripts/validate.py --start 2025-09-01 --end 2026-12-24 \
    --markets TWO --offline --step-days 5

# Current book across both markets
python scripts/validate.py --start 2026-08-01 --end 2026-12-24 \
    --markets TW,TWO --offline --picks-out picks.csv
```

Drop `--offline` to fetch anything missing from the cache.
