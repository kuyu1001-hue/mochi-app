"""Institutional-flow factors.

Taiwan publishes, for every listed name and every session, the net shares
bought by foreign investors, domestic investment trusts and dealers. That is an
unusually direct read on who is accumulating: in most markets this is inferred
from price and volume, here it is reported.

The five factors below decompose that flow along the dimensions that matter at
a one-month horizon:

  flow_intensity_20     how big the net buying is relative to normal turnover
  flow_persistence_20   whether it was steady accumulation or one block print
  trust_accel           whether investment trusts are speeding up
  foreign_hold_chg_20   whether the ownership register confirms it
  flow_breadth_20       how many institution types agree

Intensity is the size of the bet; the other four are the quality checks on it.
All are computed from trailing data only, so a factor read on date t uses
nothing after t.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .config import FACTORS, FactorConfig

# A name must carry at least this share of the composite's total weight to be
# scored at all; below it the read is too thin to rank on.
MIN_WEIGHT_COVERED = 0.5

FACTOR_NAMES = (
    "flow_intensity_20",
    "flow_persistence_20",
    "trust_accel",
    "foreign_hold_chg_20",
    "flow_breadth_20",
)


def compute_factors(
    panel: pd.DataFrame, cfg: FactorConfig = FACTORS
) -> pd.DataFrame:
    """Add raw (not yet standardized) factor columns to the daily panel."""
    df = panel.sort_values(["code", "date"]).copy()

    w, sw, lw = cfg.window, cfg.short_window, cfg.long_window
    min_w = max(5, w // 2)

    # Smart money = foreign + investment trust. Dealers are excluded from the
    # headline measure because a large share of their book is warrant and
    # futures hedging, which carries no directional view; dealer flow enters
    # only through breadth below.
    df["smart_net"] = df["foreign_net"] + df["trust_net"]

    # Group after every input column exists: a GroupBy is not required to pick
    # up columns added to its frame afterwards.
    g = df.groupby("code", sort=False)

    # --- 1. Intensity ------------------------------------------------------
    # Net shares accumulated over the window, as a fraction of the shares that
    # normally change hands over a window of that length. Scaling by turnover
    # rather than by market cap keeps large and mid caps comparable: it asks
    # "how many days of normal volume did they take out?".
    smart_sum = g["smart_net"].transform(
        lambda s: s.rolling(w, min_periods=min_w).sum()
    )
    adv_shares = g["volume"].transform(
        lambda s: s.rolling(lw, min_periods=min_w).mean()
    )
    denom = (adv_shares * w).replace(0, np.nan)
    df["flow_intensity_20"] = smart_sum / denom

    # --- 2. Persistence ----------------------------------------------------
    # Share of sessions in the window with net institutional buying, centred on
    # zero. A name bought on 15 of 20 days is being accumulated; one bought
    # once in size is often a placement or an index trade.
    df["flow_persistence_20"] = g["smart_net"].transform(
        lambda s: (s > 0).rolling(w, min_periods=min_w).mean()
    ) - 0.5

    # --- 3. Trust acceleration ---------------------------------------------
    # Investment trusts are benchmarked, slower and more momentum-driven than
    # foreign investors, and their buying tends to continue for weeks. Compare
    # the recent pace against the window pace to catch the inflection rather
    # than the tail of a position that is already built.
    trust_recent = g["trust_net"].transform(
        lambda s: s.rolling(sw, min_periods=2).mean()
    )
    trust_base = g["trust_net"].transform(
        lambda s: s.rolling(w, min_periods=min_w).mean()
    )
    df["trust_accel"] = (trust_recent - trust_base) / adv_shares.replace(0, np.nan)

    # --- 4. Ownership confirmation -----------------------------------------
    # Change in the registered foreign shareholding ratio, in percentage
    # points. Daily flow can be inflated by hedging and by dual-listed
    # arbitrage; the register only moves on genuine ownership change, so this
    # is the independent confirmation of factor 1.
    df["foreign_hold_chg_20"] = g["foreign_hold_pct"].transform(
        lambda s: s.diff(w)
    )

    # --- 5. Breadth ---------------------------------------------------------
    # How many of the three investor types were net buyers over the window.
    # Agreement across independent mandates is harder to fake than one large
    # buyer, and is where dealer flow earns its place.
    for col in ("foreign_net", "trust_net", "dealer_net"):
        df[f"_{col}_sum"] = g[col].transform(
            lambda s: s.rolling(w, min_periods=min_w).sum()
        )
    df["flow_breadth_20"] = (
        (df["_foreign_net_sum"] > 0).astype(float)
        + (df["_trust_net_sum"] > 0).astype(float)
        + (df["_dealer_net_sum"] > 0).astype(float)
    )
    # Breadth is only meaningful once the window is actually populated.
    df.loc[df["_foreign_net_sum"].isna(), "flow_breadth_20"] = np.nan
    df = df.drop(columns=[c for c in df.columns if c.startswith("_")])

    # Realized volatility, for inverse-vol weighting at construction time.
    df["vol_60d"] = g["close"].transform(
        lambda s: s.pct_change().rolling(lw, min_periods=20).std()
    )

    return df


def winsorized_zscore(s: pd.Series, limit: float) -> pd.Series:
    """Cross-sectional z-score, clipped at +/- ``limit`` standard deviations.

    Clipping happens after standardizing so that a handful of extreme names
    cannot dominate the composite, which matters here because flow ratios are
    heavily right-tailed.
    """
    s = pd.to_numeric(s, errors="coerce")
    mu, sd = s.mean(), s.std(ddof=0)
    if not np.isfinite(sd) or sd == 0:
        return pd.Series(np.nan, index=s.index)
    return ((s - mu) / sd).clip(-limit, limit)


def score_snapshot(
    snapshot: pd.DataFrame, cfg: FactorConfig = FACTORS
) -> pd.DataFrame:
    """Standardize and combine the factors within one cross-section.

    Names missing a factor are not dropped: the composite is the weighted mean
    over whichever factors are present, so a name lacking (say) a shareholding
    reading is scored on the rest rather than discarded. The weight actually
    used is reported in ``weight_covered`` so thin coverage stays visible, and
    a name is scored only if it carries at least half the available weight.
    """
    df = snapshot.copy()
    weights = cfg.weights

    total = 0.0
    covered = pd.Series(0.0, index=df.index)
    for name, w in weights.items():
        if name not in df.columns:
            continue
        z = winsorized_zscore(df[name], cfg.winsor_z)
        df[f"z_{name}"] = z
        total += abs(w)
        contrib = (z * w).fillna(0.0)
        df["_acc"] = df.get("_acc", pd.Series(0.0, index=df.index)) + contrib
        covered += z.notna().astype(float) * abs(w)

    if total == 0:
        df["score"] = np.nan
        df["weight_covered"] = 0.0
        return df

    df["weight_covered"] = covered / total
    # Rescale by the weight actually present, so a partially covered name is
    # comparable to a fully covered one instead of being penalised to zero.
    # The tolerance keeps the "at least half" rule from turning on floating
    # point: summing the default weights for a half-covered name yields
    # 0.5000000000000001, and a strict comparison would decide such cases by
    # rounding error rather than by coverage.
    df["score"] = np.where(
        df["weight_covered"] >= MIN_WEIGHT_COVERED - 1e-9,
        df["_acc"] / covered.replace(0, np.nan),
        np.nan,
    )
    return df.drop(columns=["_acc"])
