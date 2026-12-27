"""Turns a scored cross-section into a long-only portfolio."""

from __future__ import annotations

import numpy as np
import pandas as pd

from .config import PORTFOLIO, PortfolioConfig


def select(
    scored: pd.DataFrame, cfg: PortfolioConfig = PORTFOLIO
) -> pd.DataFrame:
    """Pick the top names subject to the sector cap, then weight them.

    Selection walks down the ranking and skips a name whose industry is already
    at its cap, rather than taking the top N and rescaling afterwards. Taking
    the top N blindly then trimming would leave the portfolio short of names
    whenever one industry dominates the signal, which in Taiwan is the normal
    case: semiconductors regularly sweep the top of any flow ranking.
    """
    df = scored.dropna(subset=["score"]).sort_values("score", ascending=False)
    if df.empty:
        return df.assign(weight=[])

    max_per_sector = max(1, int(np.floor(cfg.max_sector_weight * cfg.n_positions)))
    picked: list[int] = []
    sector_count: dict[str, int] = {}

    for idx, row in df.iterrows():
        if len(picked) >= cfg.n_positions:
            break
        sector = str(row.get("industry") or "unknown")
        # An unknown industry is not pooled with other unknowns: doing so would
        # cap unrelated names against each other.
        if sector != "unknown" and sector_count.get(sector, 0) >= max_per_sector:
            continue
        picked.append(idx)
        sector_count[sector] = sector_count.get(sector, 0) + 1

    out = df.loc[picked].copy()
    out["weight"] = _weights(out, cfg)
    out["rank"] = range(1, len(out) + 1)
    return out


def _weights(df: pd.DataFrame, cfg: PortfolioConfig) -> pd.Series:
    """Position weights, capped and renormalized."""
    n = len(df)
    if n == 0:
        return pd.Series(dtype=float)

    if cfg.weighting == "inverse_vol" and "vol_60d" in df.columns:
        vol = pd.to_numeric(df["vol_60d"], errors="coerce")
        # Fall back to the cross-sectional median for names missing a vol read,
        # so one gap does not hand them an outsized or zero weight.
        vol = vol.replace(0, np.nan).fillna(vol.median())
        raw = 1.0 / vol if vol.notna().any() else pd.Series(1.0, index=df.index)
        raw = raw.fillna(raw.median())
    else:
        raw = pd.Series(1.0, index=df.index)

    w = raw / raw.sum()

    # A cap below 1/n cannot be met by any fully invested book: n names each
    # held at under 1/n do not sum to one. Capping to it anyway would leave the
    # weights short, and the final renormalization would then push them back
    # above the cap -- quietly violating the constraint it was asked to
    # enforce. Hold the cap at the tightest feasible level instead, which for
    # n names is 1/n and yields equal weights.
    cap = max(cfg.max_weight, 1.0 / n)

    # Apply the single-name cap iteratively: capping one name pushes weight to
    # the others, which can in turn breach the cap.
    for _ in range(50):
        over = w > cap + 1e-12
        if not over.any():
            break
        excess = (w[over] - cap).sum()
        w[over] = cap
        under = ~over
        if not under.any() or w[under].sum() == 0:
            break
        w[under] += excess * w[under] / w[under].sum()

    return w / w.sum()
