"""TPEx (over-the-counter market, RIC suffix .TWO) adapters.

Mirrors TwseSource field-for-field so the two markets can be concatenated into
one panel. Endpoints all accept an arbitrary historical ``date``:
  afterTrading/otc    daily OHLCV for every OTC security
  insti/dailyTrade    daily net buy/sell by institution type
  insti/qfii          foreign + mainland shareholding ratio
  margin/balance      margin and short balances
"""

from __future__ import annotations

import datetime as dt

import pandas as pd

from ..tradingdays import tpex_param
from .base import Fetcher, to_float

BASE = "https://www.tpex.org.tw/www/zh-tw"
OPENAPI = "https://www.tpex.org.tw/openapi/v1"

MARKET = "TWO"


def _table(payload, index: int = 0) -> list:
    if not isinstance(payload, dict) or str(payload.get("stat", "")).lower() != "ok":
        return []
    tables = payload.get("tables") or []
    if index >= len(tables):
        return []
    return tables[index].get("data") or []


class TpexSource:
    def __init__(self, fetcher: Fetcher | None = None) -> None:
        self.f = fetcher or Fetcher("tpex")

    # --- prices ------------------------------------------------------------
    def prices(self, day: dt.date) -> pd.DataFrame:
        payload = self.f.get_for_date(
            "otc_quotes",
            f"{BASE}/afterTrading/otc",
            {"date": tpex_param(day), "type": "EW", "response": "json"},
            day,
        )
        out = []
        for r in _table(payload):
            if len(r) < 10:
                continue
            close = to_float(r[2])
            if close is None:
                continue
            out.append(
                {
                    "date": day,
                    "code": str(r[0]).strip(),
                    "name": str(r[1]).strip(),
                    "volume": to_float(r[7]),
                    "trades": to_float(r[9]),
                    "turnover": to_float(r[8]),
                    "open": to_float(r[4]),
                    "high": to_float(r[5]),
                    "low": to_float(r[6]),
                    "close": close,
                    "market": MARKET,
                }
            )
        return pd.DataFrame(out)

    # --- institutional flow -------------------------------------------------
    def institutional(self, day: dt.date) -> pd.DataFrame:
        """Net shares bought by each institution type.

        The TPEx detail table repeats a (buy, sell, net) triplet per investor
        bucket, in this order: foreign ex-dealer, foreign dealer, foreign
        total, investment trust, dealer self, dealer hedge, dealer total, then
        the grand total. So net columns land at 4, 7, 10, 13, 16, 19, 22, 23.
        """
        payload = self.f.get_for_date(
            "insti_daily",
            f"{BASE}/insti/dailyTrade",
            {"type": "Daily", "sect": "EW", "date": tpex_param(day), "response": "json"},
            day,
        )
        out = []
        for r in _table(payload):
            if len(r) < 24:
                continue
            out.append(
                {
                    "date": day,
                    "code": str(r[0]).strip(),
                    "foreign_net": to_float(r[10]) or 0.0,   # foreign total
                    "trust_net": to_float(r[13]) or 0.0,
                    "dealer_net": to_float(r[22]) or 0.0,    # dealer total
                    "total_net": to_float(r[23]) or 0.0,
                    "market": MARKET,
                }
            )
        return pd.DataFrame(out)

    # --- ownership ----------------------------------------------------------
    def foreign_holding(self, day: dt.date) -> pd.DataFrame:
        payload = self.f.get_for_date(
            "insti_qfii",
            f"{BASE}/insti/qfii",
            {"date": tpex_param(day), "response": "json"},
            day,
        )
        out = []
        for r in _table(payload):
            if len(r) < 8:
                continue
            ratio = to_float(r[7])
            if ratio is None:
                continue
            out.append(
                {
                    "date": day,
                    "code": str(r[1]).strip(),
                    "shares_outstanding": to_float(r[3]),
                    "foreign_hold_pct": ratio,
                    "market": MARKET,
                }
            )
        return pd.DataFrame(out)

    # --- margin --------------------------------------------------------------
    def margin(self, day: dt.date) -> pd.DataFrame:
        payload = self.f.get_for_date(
            "margin_balance",
            f"{BASE}/margin/balance",
            {"date": tpex_param(day), "response": "json"},
            day,
        )
        out = []
        for r in _table(payload):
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
                    "margin_balance_prev": to_float(r[2]),
                    "market": MARKET,
                }
            )
        return pd.DataFrame(out)

    # --- static metadata ------------------------------------------------------
    def industries(self) -> pd.DataFrame:
        payload = self.f.get("t187ap03_O", f"{OPENAPI}/mopsfin_t187ap03_O", key="latest")
        if not isinstance(payload, list):
            return pd.DataFrame(columns=["code", "short_name", "industry", "market"])
        out = [
            {
                "code": str(r.get("SecuritiesCompanyCode", "")).strip(),
                "short_name": str(r.get("CompanyAbbreviation", "")).strip(),
                "industry": str(r.get("SecuritiesIndustryCode", "")).strip(),
                "market": MARKET,
            }
            for r in payload
            if r.get("SecuritiesCompanyCode")
        ]
        return pd.DataFrame(out)
