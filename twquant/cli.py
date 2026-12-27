"""Command line entry point.

    python -m twquant fetch   --start 2025-09-01 --end 2026-12-24
    python -m twquant panel   --start 2025-09-01 --end 2026-12-24
    python -m twquant backtest --panel data/panel/panel_*.parquet
    python -m twquant ic       --panel data/panel/panel_*.parquet
    python -m twquant picks    --panel data/panel/panel_*.parquet
"""

from __future__ import annotations

import argparse
import datetime as dt
import glob
import logging
import sys

import pandas as pd

from . import backtest as bt
from .config import FACTORS, PORTFOLIO, UNIVERSE
from .dataset import build_panel, load_panel
from .factors import FACTOR_NAMES, score_snapshot
from .rank import select
from .universe import eligible


def _resolve_panel(pattern: str) -> str:
    matches = sorted(glob.glob(pattern))
    if not matches:
        raise SystemExit(f"no panel file matches {pattern!r}; run `panel` first")
    return matches[-1]


def _markets(arg: str) -> tuple[str, ...]:
    return tuple(m.strip() for m in arg.split(",") if m.strip())


def cmd_panel(args) -> int:
    panel = build_panel(
        dt.date.fromisoformat(args.start),
        dt.date.fromisoformat(args.end),
        markets=_markets(args.markets),
    )
    print(f"panel rows={len(panel)} codes={panel['code'].nunique()} "
          f"dates={panel['date'].nunique()}")
    return 0


def cmd_backtest(args) -> int:
    panel = load_panel(_resolve_panel(args.panel))
    result = bt.run(panel)
    rets, stats = result["returns"], result["stats"]

    if rets.empty:
        print("no completed holding periods in this panel")
        return 1

    pd.set_option("display.width", 200)
    print("\n--- monthly periods ---")
    show = rets.copy()
    for c in ("gross_return", "net_return", "cost", "turnover"):
        show[c] = (show[c] * 100).round(2)
    print(show.to_string(index=False))

    print("\n--- summary (net of costs) ---")
    for k, v in stats.items():
        print(f"  {k:<20} {v:,.4f}" if isinstance(v, float) else f"  {k:<20} {v}")

    if args.out:
        rets.to_csv(args.out, index=False)
        print(f"\nwrote {args.out}")
    return 0


def cmd_ic(args) -> int:
    panel = load_panel(_resolve_panel(args.panel))
    ic = bt.factor_ic(panel, step_days=args.step_days)
    if ic.empty:
        print("not enough history for an IC estimate")
        return 1

    cols = [c for c in list(FACTOR_NAMES) + ["score"] if c in ic.columns]
    print("\n--- rank IC by formation date ---")
    print(ic[["formation_date", "n"] + cols].round(3).to_string(index=False))

    if args.step_days:
        print("  (overlapping windows: t-statistics below are optimistic)")

    print("\n--- mean rank IC ---")
    for c in cols:
        s = ic[c].dropna()
        if s.empty:
            continue
        # t-statistic of the mean IC; |t| > 2 over a decent sample is the
        # usual bar for treating a signal as real rather than noise.
        t = s.mean() / (s.std(ddof=1) / len(s) ** 0.5) if len(s) > 1 and s.std(ddof=1) > 0 else float("nan")
        print(f"  {c:<22} mean={s.mean():+.4f}  hit={(s > 0).mean():.2%}  t={t:+.2f}  n={len(s)}")

    if args.deciles:
        buckets = bt.decile_spread(panel)
        if buckets.empty:
            print("\nnot enough cross-sectional width for bucket returns")
        else:
            print("\n--- mean forward return by score bucket (q5 = best) ---")
            means = buckets.drop(columns=["formation_date"]).mean() * 100
            for k, v in means.items():
                print(f"  {k:<18} {v:+.2f}%")
    return 0


def cmd_picks(args) -> int:
    panel = load_panel(_resolve_panel(args.panel))
    prepared = bt.prepare(panel)

    as_of = (
        pd.Timestamp(args.as_of)
        if args.as_of
        else prepared["date"].max()
    )
    snap = prepared[prepared["date"] == as_of].copy()
    if snap.empty:
        raise SystemExit(f"no data for {as_of.date()}")

    elig = eligible(snap, UNIVERSE)
    scored = score_snapshot(elig, FACTORS)
    book = select(scored, PORTFOLIO)

    if book.empty:
        print(f"no names passed the screens on {as_of.date()}")
        return 1

    cols = [
        "rank", "code", "name", "market", "industry", "close", "weight",
        "score", "weight_covered", "adv_twd",
    ] + [f"z_{f}" for f in FACTOR_NAMES]
    out = book[[c for c in cols if c in book.columns]].copy()
    out["adv_twd"] = (out["adv_twd"] / 1e6).round(1)
    out["weight"] = (out["weight"] * 100).round(2)
    out = out.rename(columns={"adv_twd": "adv_m_twd", "weight": "weight_pct"})

    pd.set_option("display.width", 250)
    print(f"\n--- picks as of {as_of.date()} "
          f"(universe {len(elig)} of {len(snap)} names) ---")
    print(out.round(3).to_string(index=False))

    if args.out:
        out.to_csv(args.out, index=False)
        print(f"\nwrote {args.out}")
    return 0


def cmd_fetch(args) -> int:
    from .dataset import fetch_range

    feeds = fetch_range(
        dt.date.fromisoformat(args.start),
        dt.date.fromisoformat(args.end),
        markets=_markets(args.markets),
    )
    for name, df in feeds.items():
        print(f"  {name:<18} {len(df):>8,} rows")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="twquant")
    ap.add_argument("-v", "--verbose", action="store_true")
    sub = ap.add_subparsers(dest="cmd", required=True)

    for name, fn, needs_dates in [
        ("fetch", cmd_fetch, True),
        ("panel", cmd_panel, True),
        ("backtest", cmd_backtest, False),
        ("ic", cmd_ic, False),
        ("picks", cmd_picks, False),
    ]:
        p = sub.add_parser(name)
        p.set_defaults(func=fn)
        if needs_dates:
            p.add_argument("--start", required=True)
            p.add_argument("--end", required=True)
            p.add_argument("--markets", default="TW,TWO")
        else:
            p.add_argument("--panel", default="data/panel/panel_*.parquet")
            p.add_argument("--out")
            if name == "picks":
                p.add_argument("--as-of", default=None)
            if name == "ic":
                p.add_argument(
                    "--step-days",
                    type=int,
                    default=None,
                    help="form every N sessions instead of at month-ends; "
                    "more observations, but overlapping windows",
                )
                p.add_argument(
                    "--deciles",
                    action="store_true",
                    help="also report mean forward return by score bucket",
                )

    args = ap.parse_args(argv)
    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(asctime)s %(levelname)s %(message)s",
        stream=sys.stdout,
    )
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
