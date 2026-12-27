"""Assembles the raw exchange feeds into one tidy daily panel."""

from __future__ import annotations

import datetime as dt
import logging
from pathlib import Path

import pandas as pd

from .sources.base import Fetcher
from .sources.tpex import TpexSource
from .sources.twse import TwseSource
from .tradingdays import weekdays

log = logging.getLogger(__name__)

PANEL_DIR = Path("data/panel")

# One row per security per session, after merging every feed.
PANEL_COLUMNS = [
    "date", "code", "name", "market", "open", "high", "low", "close",
    "volume", "turnover", "trades", "foreign_net", "trust_net", "dealer_net",
    "total_net", "shares_outstanding", "foreign_hold_pct", "margin_balance",
    "industry",
]

FEEDS = ("prices", "institutional", "foreign_holding", "margin")


def _sources(markets: tuple[str, ...]) -> dict:
    out = {}
    if "TW" in markets:
        out["TW"] = TwseSource(Fetcher("twse"))
    if "TWO" in markets:
        out["TWO"] = TpexSource(Fetcher("tpex"))
    return out


def fetch_range(
    start: dt.date,
    end: dt.date,
    markets: tuple[str, ...] = ("TW", "TWO"),
    feeds: tuple[str, ...] = FEEDS,
) -> dict[str, pd.DataFrame]:
    """Fetch every feed for every candidate session in [start, end].

    Responses are cached on disk, so re-running this is cheap and incremental.
    Non-trading days come back empty and are simply skipped.
    """
    srcs = _sources(markets)
    days = weekdays(start, end)
    collected: dict[str, list[pd.DataFrame]] = {f: [] for f in feeds}

    for i, day in enumerate(days, 1):
        for market, src in srcs.items():
            for feed in feeds:
                try:
                    df = getattr(src, feed)(day)
                except Exception:
                    log.exception("%s %s %s failed", market, feed, day)
                    continue
                if len(df):
                    collected[feed].append(df)
        if i % 20 == 0:
            log.info("fetched %d/%d sessions (through %s)", i, len(days), day)

    out = {}
    for feed, frames in collected.items():
        out[feed] = (
            pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
        )
    return out


def industry_map(markets: tuple[str, ...] = ("TW", "TWO")) -> pd.DataFrame:
    """Static code -> industry lookup, for the sector cap."""
    frames = []
    for market, src in _sources(markets).items():
        try:
            frames.append(src.industries())
        except Exception:
            log.exception("%s industry fetch failed", market)
    if not frames:
        return pd.DataFrame(columns=["code", "industry"])
    out = pd.concat(frames, ignore_index=True)
    return out[["code", "industry"]].drop_duplicates("code")


def build_panel(
    start: dt.date,
    end: dt.date,
    markets: tuple[str, ...] = ("TW", "TWO"),
    save: bool = True,
) -> pd.DataFrame:
    """Fetch, merge and return the daily panel."""
    feeds = fetch_range(start, end, markets)

    prices = feeds.get("prices", pd.DataFrame())
    if prices.empty:
        raise RuntimeError(
            f"no price data returned for {start}..{end}; check connectivity "
            "to www.twse.com.tw / www.tpex.org.tw"
        )

    panel = prices.copy()
    keys = ["date", "code", "market"]

    for feed, cols in [
        ("institutional", ["foreign_net", "trust_net", "dealer_net", "total_net"]),
        ("foreign_holding", ["shares_outstanding", "foreign_hold_pct"]),
        ("margin", ["margin_balance"]),
    ]:
        df = feeds.get(feed, pd.DataFrame())
        if df.empty:
            for c in cols:
                panel[c] = pd.NA
            continue
        panel = panel.merge(df[keys + cols], on=keys, how="left")

    ind = industry_map(markets)
    panel = panel.merge(ind, on="code", how="left")

    # Institutional net flow is genuinely zero on a day a name saw no
    # institutional trade, so a missing row means zero rather than unknown.
    for c in ["foreign_net", "trust_net", "dealer_net", "total_net"]:
        panel[c] = pd.to_numeric(panel[c], errors="coerce").fillna(0.0)

    for c in ["shares_outstanding", "foreign_hold_pct", "margin_balance"]:
        panel[c] = pd.to_numeric(panel[c], errors="coerce")

    panel["date"] = pd.to_datetime(panel["date"])

    # A company that moves from the OTC board to the listed board (轉上市)
    # reports under both markets around the transfer, which can yield two rows
    # for one session. Keep the listed-market row so the series stays single
    # valued; the rolling factors assume one observation per code per date.
    before = len(panel)
    panel["_mkt_rank"] = (panel["market"] == "TW").astype(int)
    panel = (
        panel.sort_values(["code", "date", "_mkt_rank"])
        .drop_duplicates(["code", "date"], keep="last")
        .drop(columns=["_mkt_rank"])
    )
    if len(panel) != before:
        log.info("dropped %d duplicate code-date rows", before - len(panel))

    panel = panel.sort_values(["code", "date"]).reset_index(drop=True)

    for c in PANEL_COLUMNS:
        if c not in panel.columns:
            panel[c] = pd.NA
    panel = panel[PANEL_COLUMNS]

    if save:
        PANEL_DIR.mkdir(parents=True, exist_ok=True)
        path = PANEL_DIR / f"panel_{start:%Y%m%d}_{end:%Y%m%d}.parquet"
        panel.to_parquet(path, index=False)
        log.info("wrote %s (%d rows)", path, len(panel))

    return panel


def load_panel(path: str | Path) -> pd.DataFrame:
    panel = pd.read_parquet(path)
    panel["date"] = pd.to_datetime(panel["date"])
    return panel.sort_values(["code", "date"]).reset_index(drop=True)
