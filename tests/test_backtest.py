"""Portfolio construction, cost accounting and backtest mechanics."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from twquant import backtest as bt
from twquant.config import (
    COMMISSION_RATE,
    SELL_TAX_RATE,
    SLIPPAGE_RATE,
    PortfolioConfig,
    UniverseConfig,
)
from twquant.backtest import _turnover, _turnover_cost
from twquant.rank import select
from twquant.universe import add_liquidity_metrics, eligible, is_common_stock


# --- universe screens -------------------------------------------------------

def test_common_stock_codes():
    assert is_common_stock("2330")
    assert is_common_stock("8455")
    # ETFs, ETNs, warrants and active-ETF share classes all carry longer codes.
    for code in ["00400A", "00679B", "006201", "030123", "2330A"]:
        assert not is_common_stock(code)


def _snapshot(**overrides):
    base = {
        "code": ["2330", "2317", "1101", "00632R"],
        "close": [1000.0, 200.0, 40.0, 15.0],
        "adv_twd": [5e9, 1e9, 2e8, 9e9],
        "n_obs": [300, 300, 300, 300],
        "run_up_20d": [0.05, 0.02, 0.01, 0.0],
        "margin_chg_20d": [0.01, 0.02, 0.0, 0.0],
    }
    base.update(overrides)
    return pd.DataFrame(base)


def test_eligible_drops_non_common_stock():
    out = eligible(_snapshot())
    assert "00632R" not in set(out["code"])


def test_eligible_drops_illiquid_and_cheap():
    snap = _snapshot(adv_twd=[5e9, 1e6, 2e8, 9e9], close=[1000.0, 200.0, 5.0, 15.0])
    out = eligible(snap)
    assert set(out["code"]) == {"2330"}


def test_eligible_rejects_unmeasurable_names():
    """A missing screen value must fail the screen, not pass it.

    A comparison against NaN is False, so before this was explicit a name with
    no liquidity reading sailed through the liquidity floor.
    """
    snap = _snapshot(adv_twd=[5e9, np.nan, 2e8, 9e9])
    out = eligible(snap)
    assert "2317" not in set(out["code"])

    snap = _snapshot(close=[1000.0, np.nan, 40.0, 15.0])
    assert "2317" not in set(eligible(snap)["code"])


def test_eligible_tolerates_missing_margin_data():
    """Margin is a secondary screen; absent data must not empty the universe.

    The listed-market margin feed is fetched separately from prices and flow,
    so a panel can legitimately carry prices and institutional flow with no
    margin reading at all. That must degrade to "no margin screen", not to
    "no eligible names".
    """
    snap = _snapshot(margin_chg_20d=[np.nan] * 4)
    out = eligible(snap)
    assert set(out["code"]) == {"2330", "2317", "1101"}


def test_eligible_drops_parabolic():
    snap = _snapshot(run_up_20d=[0.05, 0.90, 0.01, 0.0])
    out = eligible(snap)
    assert "2317" not in set(out["code"])


def test_eligible_drops_short_history():
    snap = _snapshot(n_obs=[300, 10, 300, 300])
    assert "2317" not in set(eligible(snap)["code"])


# --- construction -----------------------------------------------------------

def test_sector_cap_binds():
    cfg = PortfolioConfig(n_positions=5, max_weight=1.0, max_sector_weight=0.40)
    df = pd.DataFrame({
        "code": list("abcde"),
        "score": [5.0, 4.0, 3.0, 2.0, 1.0],
        "vol_60d": [0.2] * 5,
        "industry": ["24", "24", "24", "14", "14"],
    })
    out = select(df, cfg)
    # floor(0.40 * 5) = 2 names per industry, so the third "24" is skipped.
    assert list(out["code"]) == ["a", "b", "d", "e"]


def test_unknown_industry_not_pooled():
    """Names with no industry must not cap each other out."""
    cfg = PortfolioConfig(n_positions=4, max_weight=1.0, max_sector_weight=0.25)
    df = pd.DataFrame({
        "code": list("abcd"),
        "score": [4.0, 3.0, 2.0, 1.0],
        "vol_60d": [0.2] * 4,
        "industry": [None, None, None, None],
    })
    out = select(df, cfg)
    assert len(out) == 4


def test_weight_cap_and_normalization():
    cfg = PortfolioConfig(n_positions=4, max_weight=0.30, max_sector_weight=1.0)
    df = pd.DataFrame({
        "code": list("abcd"),
        "score": [4.0, 3.0, 2.0, 1.0],
        # One near-zero vol name would otherwise take almost the whole book.
        "vol_60d": [0.001, 0.30, 0.30, 0.30],
        "industry": ["24"] * 4,
    })
    out = select(df, cfg)
    assert out["weight"].sum() == pytest.approx(1.0)
    assert out["weight"].max() <= 0.30 + 1e-9


def test_weighting_handles_missing_vol():
    cfg = PortfolioConfig(n_positions=3, max_weight=1.0, max_sector_weight=1.0)
    df = pd.DataFrame({
        "code": list("abc"),
        "score": [3.0, 2.0, 1.0],
        "vol_60d": [0.2, np.nan, 0.2],
        "industry": ["24"] * 3,
    })
    out = select(df, cfg)
    assert out["weight"].sum() == pytest.approx(1.0)
    assert out["weight"].notna().all()


# --- costs ------------------------------------------------------------------

def test_turnover_full_on_first_rebalance():
    new = pd.Series({"a": 0.5, "b": 0.5})
    assert _turnover(pd.Series(dtype=float), new) == 1.0


def test_turnover_identical_books_is_zero():
    w = pd.Series({"a": 0.5, "b": 0.5})
    assert _turnover(w, w) == pytest.approx(0.0)


def test_turnover_half_rotation():
    prev = pd.Series({"a": 0.5, "b": 0.5})
    new = pd.Series({"a": 0.5, "c": 0.5})
    # Sell all of b, buy all of c: one-way turnover is 0.5.
    assert _turnover(prev, new) == pytest.approx(0.5)


def test_cost_includes_sell_tax_once_per_round_trip():
    prev = pd.Series({"a": 1.0})
    new = pd.Series({"b": 1.0})
    expected = 1.0 * (
        (COMMISSION_RATE + SLIPPAGE_RATE)
        + (COMMISSION_RATE + SLIPPAGE_RATE + SELL_TAX_RATE)
    )
    assert _turnover_cost(prev, new) == pytest.approx(expected)
    # Sanity: a full rotation should cost well under 1%, and over 0.5%.
    assert 0.005 < expected < 0.01


# --- mechanics ---------------------------------------------------------------

def _price_panel(n_days=140, codes=("1111", "2222", "3333", "4444")):
    rng = np.random.default_rng(7)
    dates = pd.bdate_range("2026-01-01", periods=n_days)
    rows = []
    for i, c in enumerate(codes):
        price = 100.0
        for d in dates:
            price *= 1 + rng.normal(0.0003, 0.015)
            rows.append({
                "date": d, "code": c, "name": c, "market": "TW",
                "open": price, "high": price, "low": price, "close": price,
                "volume": 2_000_000.0, "turnover": price * 2_000_000.0,
                "trades": 2000.0,
                "foreign_net": rng.normal(20_000 * (i + 1), 40_000),
                "trust_net": rng.normal(5_000 * (i + 1), 15_000),
                "dealer_net": rng.normal(0, 8_000),
                "total_net": 0.0,
                "shares_outstanding": 1e9,
                "foreign_hold_pct": 20.0 + 0.01 * i * len(rows) / 1000,
                "margin_balance": 10_000.0,
                "industry": str(10 + i),
            })
    return pd.DataFrame(rows)


def test_entry_is_after_formation():
    """Flow data for a session is published after the close.

    A book formed on date t must therefore be entered at t+1, never at t.
    """
    panel = _price_panel()
    ucfg = UniverseConfig(min_adv_twd=0.0, min_price=0.0, min_history_days=20,
                          max_run_up_20d=10.0)
    res = bt.run(panel, ucfg=ucfg,
                 pcfg=PortfolioConfig(n_positions=2, max_sector_weight=1.0))
    h = res["holdings"]
    assert len(h)
    assert (h["entry_date"] > h["formation_date"]).all()


def test_periods_do_not_overlap():
    panel = _price_panel()
    ucfg = UniverseConfig(min_adv_twd=0.0, min_price=0.0, min_history_days=20,
                          max_run_up_20d=10.0)
    res = bt.run(panel, ucfg=ucfg,
                 pcfg=PortfolioConfig(n_positions=2, max_sector_weight=1.0))
    r = res["returns"].sort_values("entry_date")
    assert len(r) >= 2
    # Each period's exit is the next period's entry: contiguous, not overlapping.
    assert (r["exit_date"].values[:-1] == r["entry_date"].values[1:]).all()


def test_net_return_is_gross_minus_cost():
    panel = _price_panel()
    ucfg = UniverseConfig(min_adv_twd=0.0, min_price=0.0, min_history_days=20,
                          max_run_up_20d=10.0)
    res = bt.run(panel, ucfg=ucfg,
                 pcfg=PortfolioConfig(n_positions=2, max_sector_weight=1.0))
    r = res["returns"]
    assert np.allclose(r["net_return"], r["gross_return"] - r["cost"])
    # Costs are always a drag, never a benefit.
    assert (r["cost"] >= 0).all()


def test_summarize_empty_is_empty():
    assert bt.summarize(pd.DataFrame()) == {}


def test_suspended_name_is_marked_not_dropped():
    """A name that goes silent right after entry must stay in the book.

    Dropping it renormalizes the surviving weights and quietly erases whatever
    the position did -- which flatters results exactly in the cases that hurt.
    The name is marked at its last observed close instead, so the position is
    still counted. This only bites when the name is silent for the entire
    holding window: with any print inside the window there is something to
    carry forward either way, so the test silences it from the entry session on.
    """
    panel = _price_panel(codes=("1111", "2222"))
    ucfg = UniverseConfig(min_adv_twd=0.0, min_price=0.0, min_history_days=20,
                          max_run_up_20d=10.0)
    pcfg = PortfolioConfig(n_positions=2, max_sector_weight=1.0, max_weight=1.0)

    base = bt.run(panel, ucfg=ucfg, pcfg=pcfg)["returns"]
    assert len(base) and (base["n_positions"] == 2).all()

    entry = base.iloc[-1]["entry_date"]
    trimmed = panel[~((panel["code"] == "1111") & (panel["date"] > entry))]
    res = bt.run(trimmed, ucfg=ucfg, pcfg=pcfg)["returns"]

    assert res.iloc[-1]["n_positions"] == 2, "suspended name was dropped"
    assert np.isfinite(res["gross_return"]).all()


def test_weight_cap_never_exceeded_when_feasible():
    """With a feasible cap, no position may exceed it after renormalization."""
    cfg = PortfolioConfig(n_positions=20, max_weight=0.10, max_sector_weight=1.0)
    rng = np.random.default_rng(3)
    df = pd.DataFrame({
        "code": [f"{i:04d}" for i in range(1000, 1030)],
        "score": rng.normal(size=30),
        "vol_60d": rng.uniform(0.005, 0.5, size=30),
        "industry": ["24"] * 30,
    })
    out = select(df, cfg)
    assert len(out) == 20
    assert out["weight"].sum() == pytest.approx(1.0)
    assert out["weight"].max() <= 0.10 + 1e-9


def test_infeasible_cap_falls_back_to_equal_weight():
    """A cap below 1/n cannot be met; the book must stay fully invested.

    Capping to it and renormalizing would push weights back above the stated
    cap, so the tightest feasible cap (1/n) is used instead.
    """
    cfg = PortfolioConfig(n_positions=3, max_weight=0.10, max_sector_weight=1.0)
    df = pd.DataFrame({
        "code": list("abc"),
        "score": [3.0, 2.0, 1.0],
        "vol_60d": [0.01, 0.20, 0.30],
        "industry": ["24", "25", "26"],
    })
    out = select(df, cfg)
    assert out["weight"].sum() == pytest.approx(1.0)
    assert out["weight"].max() == pytest.approx(1.0 / 3)
