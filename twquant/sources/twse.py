"""TWSE (listed market, RIC suffix .TW) adapters.

Endpoints used, all of which accept an arbitrary historical ``date``:
  MI_INDEX   daily OHLCV for every listed security
  T86        daily net buy/sell by the three institutional investor types
  MI_QFIIS   foreign + mainland shareholding ratio per security
  MI_MARGN   margin (融資) and short (融券) balances per security
"""

from __future__ import annotations

import datetime as dt

import pandas as pd

from ..tradingdays import roc_to_date, twse_param
from .base import Fetcher, to_float

BASE = "https://www.twse.com.tw/rwd/zh"
OPENAPI = "https://openapi.twse.com.tw/v1"

MARKET = "TW"


def _rows(payload, table_index: int | None = None) -> tuple[list, list]:
    """Pull (fields, data) out of either response shape TWSE uses."""
    if not isinstance(payload, dict) or payload.get("stat") not in ("OK", "ok"):
        return [], []
    if table_index is not None:
        tables = payload.get("tables") or []
        if table_index >= len(tables):
            return [], []
        t = tables[table_index]
        return t.get("fields") or [], t.get("data") or []
    return payload.get("fields") or [], payload.get("data") or []


def _find_table(payload, needle: str) -> tuple[list, list]:
    """Locate a table by a substring of its title.

    MI_INDEX and MI_MARGN return a list of tables whose order has changed
    across site revisions, so match on the title rather than trusting an index.
    """
    if not isinstance(payload, dict):
        return [], []
    for t in payload.get("tables") or []:
        if needle in (t.get("title") or ""):
            return t.get("fields") or [], t.get("data") or []
    return [], []


class TwseSource:
    def __init__(self, fetcher: Fetcher | None = None) -> None:
        self.f = fetcher or Fetcher("twse")

    # --- prices ------------------------------------------------------------
    def prices(self, day: dt.date) -> pd.DataFrame:
        """Daily OHLCV for every listed security on ``day``."""
        payload = self.f.get_for_date(
            "MI_INDEX",
            f"{BASE}/afterTrading/MI_INDEX",
            {"date": twse_param(day), "type": "ALLBUT0999", "response": "json"},
            day,
        )
        _, data = _find_table(payload, "每日收盤行情")
        out = []
        for r in data:
            if len(r) < 9:
                continue
            close = to_float(r[8])
            if close is None:
                continue
            out.append(
                {
                    "date": day,
                    "code": str(r[0]).strip(),
                    "name": str(r[1]).strip(),
                    "volume": to_float(r[2]),      # shares
                    "trades": to_float(r[3]),
                    "turnover": to_float(r[4]),    # NT dollars
                    "open": to_float(r[5]),
                    "high": to_float(r[6]),
                    "low": to_float(r[7]),
                    "close": close,
                    "market": MARKET,
                }
            )
        return pd.DataFrame(out)

    # --- institutional flow -------------------------------------------------
    def institutional(self, day: dt.date) -> pd.DataFrame:
        """Net shares bought by each institution type on ``day``.

        Column meanings in T86 (see the published field list):
          4  foreign ex-dealer net        10 investment trust net
          18 three-investor total net     11 dealer net (self + hedge)
        """
        payload = self.f.get_for_date(
            "T86",
            f"{BASE}/fund/T86",
            {"date": twse_param(day), "selectType": "ALLBUT0999", "response": "json"},
            day,
        )
        _, data = _rows(payload)
        out = []
        for r in data:
            if len(r) < 19:
                continue
            foreign = to_float(r[4])
            foreign_dealer = to_float(r[7])
            out.append(
                {
                    "date": day,
                    "code": str(r[0]).strip(),
                    # Include the foreign dealer book so "foreign" means the
                    # whole foreign bucket, matching TPEx's definition.
                    "foreign_net": (foreign or 0.0) + (foreign_dealer or 0.0),
                    "trust_net": to_float(r[10]) or 0.0,
                    "dealer_net": to_float(r[11]) or 0.0,
                    "total_net": to_float(r[18]) or 0.0,
                    "market": MARKET,
                }
            )
        return pd.DataFrame(out)

    # --- ownership ----------------------------------------------------------
    def foreign_holding(self, day: dt.date) -> pd.DataFrame:
        """Foreign + mainland shareholding ratio per security, in percent."""
        payload = self.f.get_for_date(
            "MI_QFIIS",
            f"{BASE}/fund/MI_QFIIS",
            {"date": twse_param(day), "selectType": "ALLBUT0999", "response": "json"},
            day,
        )
        _, data = _rows(payload)
        out = []
        for r in data:
            if len(r) < 8:
                continue
            ratio = to_float(r[7])
            if ratio is None:
                continue
            out.append(
                {
                    "date": day,
                    "code": str(r[0]).strip(),
                    "shares_outstanding": to_float(r[3]),
                    "foreign_hold_pct": ratio,
                    "market": MARKET,
                }
            )
        return pd.DataFrame(out)

    # --- margin --------------------------------------------------------------
    def margin(self, day: dt.date) -> pd.DataFrame:
        """Margin-financing balance per security, in trading units (張)."""
        payload = self.f.get_for_date(
            "MI_MARGN",
            f"{BASE}/marginTrading/MI_MARGN",
            {"date": twse_param(day), "selectType": "ALL", "response": "json"},
            day,
        )
        _, data = _find_table(payload, "融資融券彙總")
        out = []
        for r in data:
            if len(r) < 7:
                continue
            bal = to_float(r[6])
            if bal is None:
                continue
            out.append(
                {
                    "date": day,
                    "code": str(r[0]).strip(),
                    "margin_balance": bal,
                    "margin_balance_prev": to_float(r[5]),
                    "market": MARKET,
                }
            )
        return pd.DataFrame(out)

    # --- static metadata ------------------------------------------------------
    def industries(self) -> pd.DataFrame:
        """Industry code per listed company (static reference data)."""
        payload = self.f.get("t187ap03_L", f"{OPENAPI}/opendata/t187ap03_L", key="latest")
        if not isinstance(payload, list):
            return pd.DataFrame(columns=["code", "short_name", "industry", "market"])
        out = [
            {
                "code": str(r.get("公司代號", "")).strip(),
                "short_name": str(r.get("公司簡稱", "")).strip(),
                "industry": str(r.get("產業別", "")).strip(),
                "market": MARKET,
            }
            for r in payload
            if r.get("公司代號")
        ]
        return pd.DataFrame(out)

    @staticmethod
    def last_trading_day() -> dt.date | None:
        """Most recent session date, read from the always-current snapshot."""
        f = Fetcher("twse", min_interval=0.0)
        # Deliberately uncached: this is a liveness probe.
        path = f._cache_path("STOCK_DAY_ALL", "probe")
        if path.exists():
            path.unlink()
        payload = f.get("STOCK_DAY_ALL", f"{OPENAPI}/exchangeReport/STOCK_DAY_ALL", key="probe")
        if isinstance(payload, list) and payload:
            return roc_to_date(payload[0].get("Date"))
        return None
