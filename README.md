# twquant

A quantitative stock-selection method for the Taiwan market (TWSE `.TW` and
TPEx `.TWO`), built around **institutional order flow** — the daily net buy/sell
of foreign investors, domestic investment trusts and dealers that both exchanges
publish for every listed name.

Target horizon is **one month**, long-only, 15-20 liquid names.

The full rationale, factor definitions and known failure modes are in
[`docs/METHOD.md`](docs/METHOD.md). Read that before trusting any number this
produces.

## Install

```bash
pip install -r requirements.txt
```

No API keys and no paid data. Everything comes from the exchanges' own public
endpoints.

## Use

```bash
# 1. Warm the local cache and build a panel (slow the first time, cached after)
python -m twquant panel --start 2025-09-01 --end 2026-12-24 -v

# 2. Does the signal actually predict anything?
python -m twquant ic

# 3. What would it have returned, net of Taiwan costs?
python -m twquant backtest

# 4. What does it want to own right now?
python -m twquant picks --out picks.csv
```

`picks` prints the ranked book with each name's weight, composite score, the
per-factor z-scores behind it, and its liquidity, so a pick can be interrogated
rather than just accepted.

## Fetching data: read this first

The exchange endpoints are public but **rate limited by IP**, and the limit is
not documented. TWSE in particular answers a bodyless `HTTP 307` when it decides
you are going too fast; the client treats that as a throttle signal and backs
off exponentially rather than mistaking it for a redirect or an error.

Practical guidance:

- **Fetch from a normal residential connection.** Cloud and datacenter IPs are
  shared by many clients and hit the limit far sooner. Fetching from a VPS or a
  CI runner may stall for hours on TWSE while working fine on TPEx.
- **Budget time for the first run.** With `TWQUANT_MIN_INTERVAL=3`, a year of
  both markets is roughly 2-4 hours. It is fully incremental: every response is
  cached on disk, and re-running resumes rather than refetching.
- **Fetch each market separately and in parallel.** They are different hosts
  with independent limits:

  ```bash
  python scripts/fetch_market.py --market TW  --start 2025-09-01 --end 2026-12-24 --interval 3 &
  python scripts/fetch_market.py --market TWO --start 2025-09-01 --end 2026-12-24 --interval 3 &
  ```

  `--reverse` fetches newest sessions first, so an interrupted run still covers
  the window `picks` needs. `--feeds prices,institutional` limits it to the two
  feeds the core signal requires.

Tuning knobs, as environment variables:

| Variable | Default | Meaning |
|---|---|---|
| `TWQUANT_CACHE` | `data/raw` | Where raw JSON responses are cached |
| `TWQUANT_MIN_INTERVAL` | `3.0` | Minimum seconds between requests |
| `TWQUANT_THROTTLE_BACKOFF` | `20.0` | Base backoff after a throttle response |

## Data sources

Every endpoint accepts an arbitrary historical date, which is what makes a
backtest possible without paid data.

| Feed | TWSE (`.TW`) | TPEx (`.TWO`) |
|---|---|---|
| Daily OHLCV | `afterTrading/MI_INDEX` | `afterTrading/otc` |
| Institutional net flow | `fund/T86` | `insti/dailyTrade` |
| Foreign shareholding % | `fund/MI_QFIIS` | `insti/qfii` |
| Margin balance | `marginTrading/MI_MARGN` | `margin/balance` |
| Industry classification | `opendata/t187ap03_L` | `mopsfin_t187ap03_O` |

The two adapters return identical schemas so the markets concatenate into one
panel. Column positions were verified against the published field lists, and the
TPEx institutional mapping — whose table repeats an unlabelled
(buy, sell, net) triplet per investor bucket — was checked arithmetically
against the row totals it must reconcile to.

## Layout

```
twquant/
  config.py        costs, screens, factor weights, portfolio constraints
  tradingdays.py   ROC <-> Gregorian dates, session helpers
  sources/
    base.py        cached HTTP with rate limiting and throttle backoff
    twse.py        listed market adapters
    tpex.py        OTC market adapters
  dataset.py       merges the feeds into one tidy daily panel
  universe.py      liquidity, price, history and crowding screens
  factors.py       the five flow factors and the composite score
  rank.py          selection under sector/position caps, weighting
  backtest.py      monthly rebalance, cost model, stats, factor IC
  cli.py           fetch / panel / backtest / ic / picks
scripts/
  fetch_market.py  warm the cache for one market
tests/             42 tests, including a no-lookahead property test and
                   feed-reconciliation checks against a warmed cache
docs/METHOD.md     the method, and what would break it
docs/RESULTS.md    validation output and how to read it
```

## Tests

```bash
python -m pytest tests/ -q
```

The suite deliberately targets the places where a bug would *flatter* the
results rather than crash: that factor values for a date do not change when
later data is appended, that entry happens strictly after formation, that
holding periods are contiguous and non-overlapping, that the sell-side
transaction tax is charged once per round trip, and that a suspended name is
marked at its last close rather than silently dropped.

## Limitations

- **Long-only and beta-one.** It aims to beat the index, not to make money in a
  falling market.
- **Point-in-time universe.** The screens are applied to the panel as fetched.
  Names delisted before the fetch date are absent, so a long backtest carries
  some survivorship bias. The effect is modest at a one-month horizon with a
  liquidity floor, but it is real and it flatters results.
- **No fundamentals.** Valuation and earnings are out of scope by design; see
  the end of `docs/METHOD.md` for the natural second engine.
- **Short validation samples are not evidence.** A dozen monthly formations
  cannot distinguish a Sharpe of 0.3 from 1.0. Treat the backtest as a check
  that the plumbing is sound, not as a performance estimate.
