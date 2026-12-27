"""Eligibility screens. Applied before ranking, never as part of the score."""

from __future__ import annotations

import re

import pandas as pd

from .config import UNIVERSE, UniverseConfig

# Ordinary common shares carry a bare 4-digit code on both exchanges. ETFs
# (00xxx), warrants (0xxxxx / 7xxxxx), ETNs and preferred/special lines all
# carry a longer code or a trailing letter.
COMMON_CODE = re.compile(r"^\d{4}$")


def is_common_stock(code: str) -> bool:
    return bool(COMMON_CODE.match(str(code).strip()))


def add_liquidity_metrics(panel: pd.DataFrame, window: int = 20) -> pd.DataFrame:
    """Attach rolling liquidity and risk metrics used by the screens.

    Every column here is computed from data available up to and including the
    row's own date, so reading it at formation introduces no lookahead.
    """
    out = panel.sort_values(["code", "date"]).copy()
    g = out.groupby("code", sort=False)

    out["adv_twd"] = g["turnover"].transform(
        lambda s: s.rolling(window, min_periods=max(5, window // 2)).mean()
    )
    out["adv_shares"] = g["volume"].transform(
        lambda s: s.rolling(window, min_periods=max(5, window // 2)).mean()
    )
    out["ret_1d"] = g["close"].transform(lambda s: s.pct_change())
    out["run_up_20d"] = g["close"].transform(lambda s: s.pct_change(window))
    out["margin_chg_20d"] = g["margin_balance"].transform(
        lambda s: s.pct_change(window)
    )
    out["n_obs"] = g["close"].transform("cumcount") + 1
    return out


def eligible(
    snapshot: pd.DataFrame, cfg: UniverseConfig = UNIVERSE
) -> pd.DataFrame:
    """Filter a single-date snapshot down to the tradable universe.

    Returns the eligible rows with a ``reject_reason`` column kept on the
    excluded ones, so a screen can be audited rather than just trusted.
    """
    df = snapshot.copy()
    reasons = pd.Series("", index=df.index)

    def mark(mask: pd.Series, label: str) -> None:
        """Record ``label`` for rows matching ``mask`` that are not yet cut."""
        hit = mask.fillna(False).astype(bool) & (reasons == "")
        reasons[hit] = label

    def mark_numeric(column: str, bad: pd.Series, label: str) -> None:
        """Cut on a numeric screen, treating a missing value as a failure.

        A comparison against NaN evaluates to False, so a missing reading would
        otherwise pass the screen silently. A name we cannot measure is not a
        name we can size, so it is excluded rather than waved through.
        """
        mark(df[column].isna() | bad, label)

    if cfg.require_four_digit_code:
        mark(~df["code"].map(is_common_stock), "not_common_stock")
    mark_numeric("close", df["close"] < cfg.min_price, "price_below_floor")
    mark_numeric("adv_twd", df["adv_twd"] < cfg.min_adv_twd, "illiquid")
    mark_numeric("n_obs", df["n_obs"] < cfg.min_history_days, "insufficient_history")
    mark_numeric("run_up_20d", df["run_up_20d"] > cfg.max_run_up_20d, "parabolic_run_up")

    # Margin crowding is ranked within the surviving names, so the cut adapts
    # to the market's overall leverage rather than to a fixed threshold.
    surviving = reasons == ""
    if surviving.sum() > 20:
        growth = df.loc[surviving, "margin_chg_20d"]
        if growth.notna().sum() > 10:
            cutoff = growth.quantile(cfg.max_margin_growth_pctile)
            crowded = surviving & (df["margin_chg_20d"] > cutoff)
            reasons[crowded] = "margin_crowded"

    df["reject_reason"] = reasons
    return df[df["reject_reason"] == ""].copy()
