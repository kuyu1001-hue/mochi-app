# A one-month stock selection method for Taiwan

## What the edge is

Taiwan publishes something most markets do not. After every session, TWSE and
TPEx disclose, **for every single listed security**, the net shares bought by
each of three institutional investor groups:

| Group | Chinese | What it is |
|---|---|---|
| Foreign investors | 外資及陸資 | Global funds, the largest and most informed bloc |
| Investment trusts | 投信 | Domestic mutual funds, benchmarked and momentum-driven |
| Dealers | 自營商 | Broker proprietary books, largely hedging |

In most markets you infer institutional accumulation from price and volume. In
Taiwan it is reported, per name, per day, for free. That is the raw material
this method is built on.

Two structural facts make the disclosure exploitable at a one-month horizon:

1. **Institutions cannot fill in a day.** A foreign fund building a position in
   a mid-cap Taiwanese name trades a fraction of daily volume for weeks. The
   disclosure shows the start of that process, and the rest of the buying is
   still to come. The signal has a mechanical reason to persist.
2. **Taiwan's float is unusually retail-heavy.** Retail participation regularly
   exceeds half of turnover. A persistent institutional bid meets a supply base
   that trades on different horizons, so the price impact is not immediately
   arbitraged away.

The method is therefore not a prediction about any company. It is a bet that
*observed institutional accumulation continues for several more weeks*.

## The five factors

All five are computed from trailing data only and standardized within each
cross-section before being combined.

### 1. Flow intensity (weight 0.30)

```
sum(foreign_net + trust_net, 20d) / (mean(volume, 60d) * 20)
```

Net shares accumulated over the last month, as a fraction of the shares that
normally change hands in a month. This asks "how many days of normal volume did
they take out?", which keeps a NT$2bn large cap and a NT$80m mid cap
comparable — scaling by market cap instead would make the factor a size bet.

Dealers are excluded here: a large share of the dealer book is warrant and
futures hedging, which carries no directional view. Including it adds noise.

### 2. Flow persistence (weight 0.20)

```
share of last 20 sessions with (foreign_net + trust_net) > 0, minus 0.5
```

Separates genuine accumulation from a single large print. A name bought on 15
of 20 days is being worked; a name whose entire monthly total landed on one day
is usually a block placement, an index rebalance, or a dual-listing flow — none
of which predict anything.

### 3. Trust acceleration (weight 0.20)

```
(mean(trust_net, 5d) - mean(trust_net, 20d)) / mean(volume, 60d)
```

Investment trusts are the slowest and most trend-following of the three groups:
they are benchmarked against the local index, their mandates reward chasing
winners, and their position-building runs for weeks. Comparing the recent pace
to the monthly pace catches the *inflection* rather than the tail of a position
that is already complete.

### 4. Ownership confirmation (weight 0.20)

```
foreign_hold_pct(t) - foreign_hold_pct(t-20)
```

The change in the registered foreign shareholding ratio, in percentage points.
Daily flow can be inflated by hedging and by dual-listed arbitrage; the
shareholding register only moves on genuine ownership transfer. This is an
independent confirmation of factor 1 from a different filing, and it is the
factor that most often vetoes a name that looks good on flow alone.

### 5. Flow breadth (weight 0.10)

```
count of {foreign, trust, dealer} with positive 20-day net
```

How many independent mandates are on the same side. Agreement across groups
that answer to different incentives is harder to produce by accident than one
large buyer, and it is the only place dealer flow is used.

### Combining them

Each factor is cross-sectionally z-scored and clipped at ±3 standard
deviations, then averaged with the weights above. Clipping happens *after*
standardizing because flow ratios are heavily right-tailed and a handful of
extreme names would otherwise dominate the composite.

A name missing one factor is **not** dropped. The composite is the weighted
mean over whichever factors are present, rescaled by the weight actually
covered, so a name lacking a shareholding reading is scored on the rest. Names
carrying less than half the total weight are not scored at all, and the
coverage is reported per name so thin reads stay visible.

**On the weights.** They are judgment, not an optimization. They put most of
the emphasis on the size of the bet, then spend the rest on the quality checks
that keep the method out of placements and hedging flow. They were not fitted
to the backtest, which is deliberate: with a sample this short, fitting weights
would produce a better-looking curve and a worse method. Treat them as a prior
to be revised only with substantially more data.

## Eligibility screens

Applied *before* ranking, never as part of the score:

| Screen | Threshold | Why |
|---|---|---|
| Common stock only | 4-digit code | Excludes ETFs, ETNs, warrants, active-ETF classes |
| Liquidity | ADV20 ≥ NT$50m | The book must be enterable and exitable within days |
| Price floor | ≥ NT$10 | Avoids full-cash-delivery and near-penny names |
| History | ≥ 80 sessions | Factors need populated 60-day windows |
| Parabolic filter | 20-day run-up ≤ 60% | Flow signals fail most often at blow-off tops |
| Margin crowding | bottom 90% of 20-day margin growth | Retail leverage chasing the same name is the main way this signal reverses |

The margin screen is ranked *within* the surviving names rather than set at a
fixed level, so the cut adapts to the market's overall leverage instead of
drifting out of relevance as conditions change.

## Portfolio construction

- **Long only, 18 names.** Enough to diversify the idiosyncratic noise that
  dominates a one-month horizon; small enough that the ranking still matters.
- **Inverse-volatility weights**, capped at 10% per name and renormalized
  iteratively (capping one name pushes weight onto others, which can breach the
  cap in turn).
- **30% cap per industry.** Selection walks *down* the ranking and skips a name
  whose industry is full, rather than taking the top 18 and trimming. Trimming
  would leave the book short of names whenever one industry sweeps the ranking,
  which in Taiwan is the normal case — semiconductors regularly occupy most of
  the top of any flow screen.
- **Monthly rebalance**, matching the horizon the signal is built for.

## Timing, and why it matters

Positions are formed on the last session of each month using only data up to
that session, and entered at the **next** session's close.

That one-day gap is not conservatism for its own sake. The institutional flow
figures for a session are published *after* that session closes. A backtest
that formed and entered at the same close would be trading on data that did not
exist yet, and would overstate returns by capturing part of the very
announcement effect the signal is trying to anticipate. `tests/test_backtest.py`
asserts the gap, and a separate test asserts that factor values for a date do
not change when later data is appended.

## Costs

Modelled per side, on turnover:

| Component | Rate | Notes |
|---|---|---|
| Brokerage commission | 0.1425% | Published rate; most brokers discount it |
| Securities transaction tax | 0.300% | **Sell side only** — the dominant cost |
| Slippage | 0.100% | Assumption, per side |

A full rotation therefore costs about 0.79% round trip (0.24% to buy, 0.54% to
sell). At monthly rebalancing that is a material drag — about 9.4% a year at
full turnover, and the backtest reports realized turnover per period so the
actual drag is visible rather than assumed. It is the single strongest argument
against running this signal weekly.

## How to judge whether it works

Run `python -m twquant ic`. It reports the Spearman rank correlation between
each factor and forward one-month return, per formation date, with a
t-statistic on the mean.

What to look for:

- **Mean rank IC of 0.02-0.05** on the composite is a normal, usable result for
  a cross-sectional equity signal. Much above that on a short sample is more
  likely a data problem than an edge.
- **Consistency matters more than size.** A hit rate near 60% across formation
  dates is worth more than one spectacular month.
- **|t| > 2** before treating any of it as real.

Be aware of what the IC test cannot tell you. With a sample of a dozen or two
monthly formations, the standard error on mean IC is large enough that an
honest reading is "this is or is not grossly broken", not "this has a Sharpe of
X". Overlapping formation windows inflate t-statistics through
autocorrelation; non-overlapping monthly periods are the honest count.

## What would break this

- **A market-wide drawdown.** This is a long-only, beta-one book. Stock selection
  does not save it in a down month; it is designed to outperform the index, not
  to make money in all conditions. If you need the latter, hedge with TAIEX
  futures — the config supports running the selection independently of the
  hedge.
- **Crowding.** Institutional flow is the most-watched signal in this market.
  It is published free, and local brokers screen on it daily. Expect the raw
  version to be partly arbitraged; the quality checks in factors 2-5 are what
  distinguish it from the naive screen everyone runs.
- **Regime change in who the marginal buyer is.** The method assumes
  institutions are informed and retail supplies liquidity. In a retail mania
  that relationship inverts for months at a time.
- **Month-end window dressing.** Investment trusts mark positions at quarter
  and year end. Forming on the last session of a month will sometimes capture
  cosmetic buying that reverses in the first days of the next month. This is a
  known weakness of the formation date, not of the factor; forming mid-month is
  a reasonable robustness check and the CLI supports an arbitrary `--as-of`.

## What this method is not

It has no view on valuation, earnings, or business quality. A name can top this
ranking while being expensive and deteriorating — if institutions are buying
it, it scores. Pairing the flow composite with a fundamental screen is the
obvious extension, and the monthly revenue disclosure (every Taiwanese listed
company reports revenue by the 10th of the following month) is the natural
second engine. It is deliberately out of scope here.
