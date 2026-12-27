"""Tunable parameters. Everything the method depends on lives here."""

from __future__ import annotations

from dataclasses import dataclass, field


# --- Transaction costs (Taiwan cash equity) ---------------------------------
# Brokerage commission is 0.1425% per side at the published rate; most brokers
# discount it, but we model the full rate to stay conservative.
COMMISSION_RATE = 0.001425
# Securities transaction tax: 0.3% of proceeds, levied on the SELL side only.
SELL_TAX_RATE = 0.003
# Slippage assumption per side, in fraction of price. Mid-cap TW names at the
# liquidity floor below typically clear inside this on a staged entry.
SLIPPAGE_RATE = 0.0010


@dataclass(frozen=True)
class UniverseConfig:
    """Eligibility rules applied before any ranking happens."""

    # Minimum 20-day average daily traded value, in NT dollars.
    min_adv_twd: float = 50_000_000.0
    # Minimum close price; screens out full-cash-delivery and near-penny names.
    min_price: float = 10.0
    # Minimum number of trading days of history required at formation.
    min_history_days: int = 80
    # Drop names that already ran this hard over the past 20 sessions; a
    # blow-off top is where institutional flow signals fail most often.
    max_run_up_20d: float = 0.60
    # Exclude names whose margin balance grew fastest (retail crowding).
    # Expressed as a percentile of the 20-day margin-balance change.
    max_margin_growth_pctile: float = 0.90
    # Only ordinary common shares. TWSE/TPEx codes for these are 4 digits.
    require_four_digit_code: bool = True


@dataclass(frozen=True)
class FactorConfig:
    """Weights of the composite score.

    Each component is winsorized and cross-sectionally z-scored before being
    combined, so the weights are directly comparable.
    """

    weights: dict = field(
        default_factory=lambda: {
            # Size of net institutional buying relative to how much the name
            # normally trades. The core signal.
            "flow_intensity_20": 0.30,
            # Was the buying steady or a single block print? Steady wins.
            "flow_persistence_20": 0.20,
            # Investment trusts (投信) accelerating into the name. They are
            # benchmarked, momentum-driven and slower to finish than foreigns.
            "trust_accel": 0.20,
            # Independent confirmation from the ownership register that the
            # flow was real accumulation rather than hedging.
            "foreign_hold_chg_20": 0.20,
            # How many of the three institution types are on the same side.
            "flow_breadth_20": 0.10,
        }
    )
    # Clip z-scores to this many standard deviations.
    winsor_z: float = 3.0
    # Lookback windows, in trading days.
    short_window: int = 5
    window: int = 20
    long_window: int = 60


@dataclass(frozen=True)
class PortfolioConfig:
    """Long-only construction constraints."""

    n_positions: int = 18
    # Cap on any single position at rebalance.
    max_weight: float = 0.10
    # Cap on any one TWSE/TPEx industry code.
    max_sector_weight: float = 0.30
    # "equal" or "inverse_vol"
    weighting: str = "inverse_vol"
    # Volatility lookback for inverse-vol weighting, in trading days.
    vol_window: int = 60
    # Rebalance cadence in calendar months.
    rebalance_months: int = 1


UNIVERSE = UniverseConfig()
FACTORS = FactorConfig()
PORTFOLIO = PortfolioConfig()
