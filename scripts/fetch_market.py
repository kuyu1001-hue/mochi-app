"""Warm the on-disk cache for one market over a date range.

Run per market so the two exchanges, which are separate hosts with separate
rate limits, can be fetched concurrently.
"""

from __future__ import annotations

import argparse
import datetime as dt
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from twquant.sources.base import Fetcher
from twquant.sources.tpex import TpexSource
from twquant.sources.twse import TwseSource
from twquant.tradingdays import weekdays


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--market", choices=["TW", "TWO"], required=True)
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", required=True)
    ap.add_argument("--interval", type=float, default=2.5)
    ap.add_argument(
        "--feeds",
        default="prices,institutional,foreign_holding,margin",
        help="comma-separated subset of feeds to warm",
    )
    ap.add_argument(
        "--reverse",
        action="store_true",
        help="fetch newest sessions first, so a partial run still covers the "
        "window the current picks need",
    )
    args = ap.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        stream=sys.stdout,
    )

    start = dt.date.fromisoformat(args.start)
    end = dt.date.fromisoformat(args.end)
    days = weekdays(start, end)
    if args.reverse:
        days = list(reversed(days))

    if args.market == "TW":
        src = TwseSource(Fetcher("twse", min_interval=args.interval))
    else:
        src = TpexSource(Fetcher("tpex", min_interval=args.interval))

    src.industries()

    feeds = [f.strip() for f in args.feeds.split(",") if f.strip()]
    rows = 0
    for i, day in enumerate(days, 1):
        for feed in feeds:
            try:
                rows += len(getattr(src, feed)(day))
            except Exception:
                logging.exception("%s %s %s", args.market, feed, day)
        if i % 10 == 0 or i == len(days):
            logging.info("%s %d/%d sessions done (%s), %d rows", args.market, i, len(days), day, rows)
    logging.info("%s COMPLETE %d sessions, %d rows", args.market, len(days), rows)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
