"""Monthly-rebalance backtest with Taiwan cash-equity costs."""

from __future__ import annotations

import datetime as dt
import logging

import numpy as np
import pandas as pd

from .config import (
    COMMISSION_RATE,
    FACTORS,
    PORTFOLIO,
    SELL_TAX_RATE,
    SLIPPAGE_RATE,
    UNIVERSE,
    FactorConfig,
    PortfolioConfig,
    UniverseConfig,
)
from .factors import FACTOR_NAMES, compute_factors, score_snapshot
from .rank import select
from .universe import add_liquidity_metrics, eligible

log = logging.getLogger(__name__)

TRADING_DAYS_PER_YEAR = 252


def formation_dates(dates: pd.DatetimeIndex, months: int = 1) -> list[pd.Timestamp]:
    """Last available session of every ``months``-th calendar month."""
    s = pd.Series(dates, index=dates).sort_index()
    last = s.groupby([s.index.year, s.index.month]).max().sort_values()
    return list(last.values[:: max(1, months)])


def prepare(panel: pd.DataFrame, fcfg: FactorConfig = FACTORS) -> pd.DataFrame:
    """Attach factors and liquidity metrics once, for the whole panel."""
    df = add_liquidity_metrics(panel, window=fcfg.window)
    return compute_factors(df, fcfg)


def run(
    panel: pd.DataFrame,
    ucfg: UniverseConfig = UNIVERSE,
    fcfg: FactorConfig = FACTORS,
    pcfg: PortfolioConfig = PORTFOLIO,
    prepared: bool = False,
) -> dict:
    """Backtest the method and return holdings, returns and summary stats.

    Positions are formed on the last session of each month using only data up
    to that session, and are entered at the NEXT session's close. That one-day
    gap is deliberate: the institutional flow figures for a session are
    published after the close, so a portfolio that traded at the formation
    close would be using data that did not exist yet.
    """
    df = panel if prepared else prepare(panel, fcfg)
    df = df.sort_values(["code", "date"])

    all_dates = pd.DatetimeIndex(sorted(df["date"].unique()))
    forms = formation_dates(all_dates, pcfg.rebalance_months)

    # close price lookup, used for entry, exit and the holding-period return
    px = df.pivot_table(index="date", columns="code", values="close", aggfunc="last")
    px = px.sort_index()

    holdings: list[pd.DataFrame] = []
    periods: list[dict] = []
    prev_weights: pd.Series = pd.Series(dtype=float)

    for i, form in enumerate(forms):
        # Entry is the session after formation; exit is the session after the
        # next formation date, so the two line up with no gap or overlap.
        later = all_dates[all_dates > form]
        if len(later) == 0:
            break
        entry = later[0]

        if i + 1 < len(forms):
            nxt = all_dates[all_dates > forms[i + 1]]
            if len(nxt) == 0:
                break
            exit_date = nxt[0]
        else:
            # Final period is still open: no exit, so it is reported as the
            # current book rather than as a return.
            exit_date = None

        snap = df[df["date"] == form].copy()
        elig = eligible(snap, ucfg)
        if elig.empty:
            log.warning("%s: no eligible names", form)
            continue

        scored = score_snapshot(elig, fcfg)
        book = select(scored, pcfg)
        if book.empty:
            log.warning("%s: nothing selected", form)
            continue

        book["formation_date"] = form
        book["entry_date"] = entry
        book["exit_date"] = exit_date
        holdings.append(book)

        if exit_date is None:
            continue

        codes = book["code"].tolist()
        w = pd.Series(book["weight"].values, index=codes)

        entry_px = px.reindex(index=[entry], columns=codes).iloc[0]
        exit_px = px.reindex(index=[exit_date], columns=codes).iloc[0]

        # A name that stops printing mid-period (suspension, delisting) is
        # marked at its last observed close rather than dropped, which would
        # quietly remove the loss.
        last_px = (
            px.loc[(px.index > entry) & (px.index <= exit_date), codes]
            .ffill()
            .iloc[-1]
            if len(px.loc[(px.index > entry) & (px.index <= exit_date)])
            else entry_px
        )
        exit_px = exit_px.fillna(last_px)

        gross = (exit_px / entry_px - 1.0)
        valid = gross.notna()
        if not valid.any():
            continue
        w_valid = w[valid] / w[valid].sum()
        gross_ret = float((gross[valid] * w_valid).sum())

        cost = _turnover_cost(prev_weights, w_valid)
        periods.append(
            {
                "formation_date": form,
                "entry_date": entry,
                "exit_date": exit_date,
                "n_positions": int(valid.sum()),
                "gross_return": gross_ret,
                "cost": cost,
                "net_return": gross_ret - cost,
                "turnover": _turnover(prev_weights, w_valid),
            }
        )
        prev_weights = w_valid

    holdings_df = pd.concat(holdings, ignore_index=True) if holdings else pd.DataFrame()
    returns_df = pd.DataFrame(periods)
    return {
        "holdings": holdings_df,
        "returns": returns_df,
        "stats": summarize(returns_df),
    }


def _turnover(prev: pd.Series, new: pd.Series) -> float:
    """One-way turnover between two weight vectors."""
    if prev.empty:
        return 1.0
    idx = prev.index.union(new.index)
    a = prev.reindex(idx).fillna(0.0)
    b = new.reindex(idx).fillna(0.0)
    return float((b - a).abs().sum() / 2.0)


def _turnover_cost(prev: pd.Series, new: pd.Series) -> float:
    """Round-trip cost of moving from ``prev`` to ``new``.

    Buys pay commission and slippage; sells pay commission, slippage and the
    0.3% securities transaction tax. Turnover is one-way, so each unit of it is
    one sale and one purchase.
    """
    t = _turnover(prev, new)
    buy_cost = COMMISSION_RATE + SLIPPAGE_RATE
    sell_cost = COMMISSION_RATE + SLIPPAGE_RATE + SELL_TAX_RATE
    return t * (buy_cost + sell_cost)


def summarize(returns: pd.DataFrame) -> dict:
    """Headline performance statistics for a series of monthly returns."""
    if returns.empty or "net_return" not in returns:
        return {}
    r = returns["net_return"].dropna()
    if r.empty:
        return {}

    n = len(r)
    periods_per_year = 12.0
    growth = float((1.0 + r).prod())
    years = n / periods_per_year

    cagr = growth ** (1.0 / years) - 1.0 if years > 0 and growth > 0 else np.nan
    vol = float(r.std(ddof=1) * np.sqrt(periods_per_year)) if n > 1 else np.nan
    sharpe = (
        float(r.mean() * periods_per_year / vol) if vol and np.isfinite(vol) and vol > 0 else np.nan
    )

    curve = (1.0 + r).cumprod()
    drawdown = float((curve / curve.cummax() - 1.0).min())

    downside = r[r < 0]
    sortino = (
        float(r.mean() * periods_per_year / (downside.std(ddof=1) * np.sqrt(periods_per_year)))
        if len(downside) > 1 and downside.std(ddof=1) > 0
        else np.nan
    )

    return {
        "n_periods": n,
        "total_return": growth - 1.0,
        "cagr": cagr,
        "vol_annual": vol,
        "sharpe": sharpe,
        "sortino": sortino,
        "max_drawdown": drawdown,
        "hit_rate": float((r > 0).mean()),
        "avg_monthly": float(r.mean()),
        "best_month": float(r.max()),
        "worst_month": float(r.min()),
        "avg_turnover": float(returns["turnover"].mean()),
        "avg_cost_drag": float(returns["cost"].mean()),
        "gross_avg_monthly": float(returns["gross_return"].mean()),
    }


def factor_ic(
    panel: pd.DataFrame,
    fcfg: FactorConfig = FACTORS,
    ucfg: UniverseConfig = UNIVERSE,
    prepared: bool = False,
    horizon_months: int = 1,
) -> pd.DataFrame:
    """Rank information coefficient of each factor against forward return.

    This is the diagnostic that says whether the signal works at all, measured
    independently of portfolio construction. Spearman correlation is used
    because the factors are heavily tailed and the ranking, not the level, is
    what the method consumes.
    """
    df = panel if prepared else prepare(panel, fcfg)
    all_dates = pd.DatetimeIndex(sorted(df["date"].unique()))
    forms = formation_dates(all_dates, horizon_months)
    px = df.pivot_table(index="date", columns="code", values="close", aggfunc="last").sort_index()

    rows = []
    for i, form in enumerate(forms[:-1]):
        later = all_dates[all_dates > form]
        nxt = all_dates[all_dates > forms[i + 1]]
        if len(later) == 0 or len(nxt) == 0:
            continue
        entry, exit_date = later[0], nxt[0]

        snap = eligible(df[df["date"] == form].copy(), ucfg)
        if len(snap) < 30:
            continue

        codes = snap["code"].tolist()
        fwd = px.reindex(index=[exit_date], columns=codes).iloc[0] / px.reindex(
            index=[entry], columns=codes
        ).iloc[0] - 1.0
        snap = snap.set_index("code")
        snap["fwd_return"] = fwd

        row = {"formation_date": form, "n": len(snap)}
        for f in list(FACTOR_NAMES) + ["score"]:
            if f == "score":
                vals = score_snapshot(snap.reset_index(), fcfg).set_index("code")["score"]
            elif f in snap.columns:
                vals = snap[f]
            else:
                continue
            pair = pd.concat([vals.rename("f"), snap["fwd_return"]], axis=1).dropna()
            row[f] = pair["f"].corr(pair["fwd_return"], method="spearman") if len(pair) > 20 else np.nan
        rows.append(row)

    return pd.DataFrame(rows)
