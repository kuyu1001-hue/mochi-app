"""Factor construction, standardization and the no-lookahead guarantee."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from twquant.config import FactorConfig
from twquant.factors import compute_factors, score_snapshot, winsorized_zscore
from twquant.universe import add_liquidity_metrics


def _panel(n_days=90, codes=("1111", "2222", "3333")):
    rng = np.random.default_rng(0)
    dates = pd.bdate_range("2026-01-01", periods=n_days)
    rows = []
    for c in codes:
        price = 100.0
        hold = 20.0
        for d in dates:
            price *= 1 + rng.normal(0, 0.015)
            hold += rng.normal(0, 0.02)
            rows.append(
                {
                    "date": d, "code": c, "name": c, "market": "TW",
                    "open": price, "high": price, "low": price, "close": price,
                    "volume": 1_000_000.0, "turnover": price * 1_000_000.0,
                    "trades": 1000.0,
                    "foreign_net": rng.normal(10_000, 50_000),
                    "trust_net": rng.normal(5_000, 20_000),
                    "dealer_net": rng.normal(0, 10_000),
                    "total_net": 0.0,
                    "shares_outstanding": 1e9,
                    "foreign_hold_pct": hold,
                    "margin_balance": 10_000.0,
                    "industry": "24",
                }
            )
    return pd.DataFrame(rows)


def test_winsorized_zscore_clips_outlier():
    # With n points the largest attainable |z| is sqrt(n-1), so the cap can
    # only bind on a cross-section big enough to exceed it. A 5-name sample
    # tops out at 2.0 no matter how extreme the outlier.
    s = pd.Series([1.0] * 19 + [1000.0])
    z = winsorized_zscore(s, 2.0)
    assert z.max() == 2.0
    assert z.min() >= -2.0
    assert z.notna().all()


def test_winsorized_zscore_constant_series_is_na():
    # A column with no dispersion carries no cross-sectional information.
    assert winsorized_zscore(pd.Series([5.0] * 4), 3.0).isna().all()


def test_factors_present_and_finite():
    df = compute_factors(add_liquidity_metrics(_panel()))
    tail = df[df["date"] == df["date"].max()]
    for col in ("flow_intensity_20", "flow_persistence_20", "trust_accel",
                "foreign_hold_chg_20", "flow_breadth_20"):
        assert col in df.columns
        assert tail[col].notna().all(), col


def test_persistence_is_centred():
    df = compute_factors(add_liquidity_metrics(_panel()))
    v = df["flow_persistence_20"].dropna()
    assert (v >= -0.5).all() and (v <= 0.5).all()


def test_breadth_counts_three_buckets():
    df = compute_factors(add_liquidity_metrics(_panel()))
    v = df["flow_breadth_20"].dropna()
    assert v.isin([0, 1, 2, 3]).all()


def test_no_lookahead():
    """Factors on date t must not change when later data is appended.

    This is the property that makes the backtest meaningful, so it is asserted
    directly rather than assumed from the use of trailing windows.
    """
    full = _panel(n_days=90)
    cutoff = sorted(full["date"].unique())[70]
    truncated = full[full["date"] <= cutoff]

    a = compute_factors(add_liquidity_metrics(full))
    b = compute_factors(add_liquidity_metrics(truncated))

    cols = ["flow_intensity_20", "flow_persistence_20", "trust_accel",
            "foreign_hold_chg_20", "flow_breadth_20", "vol_60d"]
    a_cut = a[a["date"] == cutoff].set_index("code")[cols].sort_index()
    b_cut = b[b["date"] == cutoff].set_index("code")[cols].sort_index()
    pd.testing.assert_frame_equal(a_cut, b_cut, check_exact=False, rtol=1e-12)


def test_score_handles_partial_coverage():
    df = pd.DataFrame({
        "flow_intensity_20": [1.0, 2.0, 3.0, np.nan],
        "flow_persistence_20": [0.1, 0.2, 0.3, 0.4],
        "trust_accel": [1.0, 0.0, -1.0, 2.0],
        "foreign_hold_chg_20": [0.5, 0.1, 0.0, np.nan],
        "flow_breadth_20": [3.0, 2.0, 1.0, 0.0],
    })
    out = score_snapshot(df)
    # Exactly half the weight is still scored; the rule is "at least half".
    # Summing the default weights for this row gives 0.5000000000000001, which
    # is why the rule carries a tolerance rather than comparing exactly.
    assert out.loc[3, "weight_covered"] == pytest.approx(0.5)
    assert np.isfinite(out.loc[3, "score"])


def test_score_drops_thin_coverage():
    df = pd.DataFrame({
        "flow_intensity_20": [1.0, 2.0, np.nan],
        "flow_persistence_20": [0.1, 0.2, np.nan],
        "trust_accel": [1.0, 0.0, np.nan],
        "foreign_hold_chg_20": [0.5, 0.1, np.nan],
        "flow_breadth_20": [3.0, 2.0, 1.0],
    })
    out = score_snapshot(df)
    assert np.isnan(out.loc[2, "score"])


def test_weights_sum_to_one():
    assert abs(sum(FactorConfig().weights.values()) - 1.0) < 1e-9
