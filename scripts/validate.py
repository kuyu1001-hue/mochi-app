"""Build the panel from cache and report the full validation set.

Reads only cached responses when ``--offline`` is passed, so it can be run
against a partially warmed cache without competing with a running fetch.
"""

from __future__ import annotations

import argparse
import datetime as dt
import logging
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from twquant import backtest as bt
from twquant.config import FACTORS, PORTFOLIO, UNIVERSE
from twquant.dataset import build_panel
from twquant.factors import FACTOR_NAMES, score_snapshot
from twquant.rank import select
from twquant.universe import eligible


def section(title: str) -> None:
    print(f"\n{'=' * 78}\n{title}\n{'=' * 78}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", required=True)
    ap.add_argument("--markets", default="TW,TWO")
    ap.add_argument("--step-days", type=int, default=5)
    ap.add_argument("--picks-out", default=None)
    ap.add_argument(
        "--offline",
        action="store_true",
        help="use only cached responses; never issue a request",
    )
    args = ap.parse_args()

    logging.basicConfig(level=logging.ERROR, format="%(message)s")
    pd.set_option("display.width", 220)

    markets = tuple(m.strip() for m in args.markets.split(",") if m.strip())
    panel = build_panel(
        dt.date.fromisoformat(args.start),
        dt.date.fromisoformat(args.end),
        markets=markets,
        save=True,
        offline=args.offline,
    )

    section("PANEL")
    print(f"rows={len(panel):,}  codes={panel['code'].nunique():,}  "
          f"sessions={panel['date'].nunique()}  "
          f"range={panel['date'].min().date()}..{panel['date'].max().date()}")
    by_mkt = panel.groupby("market").agg(rows=("code", "size"), codes=("code", "nunique"))
    print(by_mkt.to_string())

    prepared = bt.prepare(panel)

    section("UNIVERSE AT LAST SESSION")
    last = prepared["date"].max()
    snap = prepared[prepared["date"] == last]
    elig = eligible(snap, UNIVERSE)
    print(f"as of {last.date()}: {len(elig)} eligible of {len(snap)} securities")

    section("FACTOR RANK IC vs FORWARD 1M RETURN (non-overlapping month-ends)")
    ic = bt.factor_ic(prepared, prepared=True)
    cols = [c for c in list(FACTOR_NAMES) + ["score"] if c in ic.columns]
    if ic.empty:
        print("not enough history")
    else:
        shown = ic[["formation_date", "n"] + cols].copy()
        shown["formation_date"] = shown["formation_date"].dt.date
        print(shown.round(3).to_string(index=False))
        print()
        for c in cols:
            s = ic[c].dropna()
            if s.empty:
                continue
            t = (s.mean() / (s.std(ddof=1) / len(s) ** 0.5)) if len(s) > 1 and s.std(ddof=1) > 0 else float("nan")
            print(f"  {c:<22} mean={s.mean():+.4f}  hit={(s > 0).mean():.0%}  t={t:+.2f}  n={len(s)}")

    section(f"FACTOR RANK IC (overlapping, every {args.step_days} sessions - t-stats optimistic)")
    ic2 = bt.factor_ic(prepared, prepared=True, step_days=args.step_days)
    if ic2.empty:
        print("not enough history")
    else:
        for c in [c for c in list(FACTOR_NAMES) + ["score"] if c in ic2.columns]:
            s = ic2[c].dropna()
            if s.empty:
                continue
            t = (s.mean() / (s.std(ddof=1) / len(s) ** 0.5)) if len(s) > 1 and s.std(ddof=1) > 0 else float("nan")
            print(f"  {c:<22} mean={s.mean():+.4f}  hit={(s > 0).mean():.0%}  t={t:+.2f}  n={len(s)}")

    section("MEAN FORWARD RETURN BY SCORE BUCKET (q5 = highest score)")
    buckets = bt.decile_spread(prepared, prepared=True)
    if buckets.empty:
        print("not enough cross-sectional width")
    else:
        means = buckets.drop(columns=["formation_date"]).mean() * 100
        for k, v in means.items():
            print(f"  {k:<18} {v:+.2f}%")
        print(f"\n  periods={len(buckets)}  "
              f"top-bucket win rate={(buckets['top_minus_bottom'] > 0).mean():.0%}")

    section("BACKTEST (monthly rebalance, net of Taiwan costs)")
    res = bt.run(prepared, prepared=True)
    rets = res["returns"]
    if rets.empty:
        print("no completed holding periods")
    else:
        show = rets.copy()
        for c in ("gross_return", "net_return", "cost", "turnover"):
            show[c] = (show[c] * 100).round(2)
        show["formation_date"] = show["formation_date"].dt.date
        show["entry_date"] = show["entry_date"].dt.date
        show["exit_date"] = show["exit_date"].dt.date
        print(show.to_string(index=False))
        print()
        for k, v in res["stats"].items():
            print(f"  {k:<20} {v:,.4f}" if isinstance(v, float) else f"  {k:<20} {v}")

    section(f"CURRENT BOOK as of {last.date()}")
    scored = score_snapshot(elig, FACTORS)
    book = select(scored, PORTFOLIO)
    if book.empty:
        print("nothing passed the screens")
    else:
        out = book[[c for c in [
            "rank", "code", "name", "market", "industry", "close", "weight",
            "score", "weight_covered", "adv_twd",
        ] + [f"z_{f}" for f in FACTOR_NAMES] if c in book.columns]].copy()
        out["adv_twd"] = (out["adv_twd"] / 1e6).round(0)
        out["weight"] = (out["weight"] * 100).round(2)
        out = out.rename(columns={"adv_twd": "adv_mTWD", "weight": "wt%"})
        print(out.round(2).to_string(index=False))
        if args.picks_out:
            out.to_csv(args.picks_out, index=False)
            print(f"\nwrote {args.picks_out}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
