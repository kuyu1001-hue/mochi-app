"""Parsers for the formats the exchanges actually emit."""

import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from twquant.sources.base import to_float
from twquant.tradingdays import date_to_roc, month_ends, roc_to_date, weekdays


def test_roc_packed_and_slashed():
    assert roc_to_date("1151224") == dt.date(2026, 12, 24)
    assert roc_to_date("115/04/10") == dt.date(2026, 4, 10)
    assert roc_to_date("115年12月24日") == dt.date(2026, 12, 24)
    # Three-digit ROC years and the 6-char form both appear in older files.
    assert roc_to_date("990105") == dt.date(2010, 1, 5)


def test_roc_rejects_junk():
    for bad in ["", None, "   ", "abc", "1159999"]:
        assert roc_to_date(bad) is None


def test_roc_round_trip():
    assert date_to_roc(dt.date(2026, 12, 24)) == "1151224"


def test_to_float_formats():
    assert to_float("19,579,190") == 19579190.0
    assert to_float("10.31") == 10.31
    assert to_float(97.9) == 97.9
    # TPEx renders ratios with a percent sign, TWSE does not.
    assert to_float("87.79%") == 87.79
    # Parenthesised negatives and explicit signs.
    assert to_float("(1,234)") == -1234.0
    assert to_float("+0.30") == 0.30


def test_to_float_missing_markers():
    for blank in [None, "", "--", "---", "X", "N/A", "除權息"]:
        assert to_float(blank) is None


def test_to_float_strips_html():
    # The quote tables wrap the change indicator in markup.
    assert to_float("<p style= color:red>+</p>") is None
    assert to_float("<p>12.5</p>") == 12.5


def test_weekdays_excludes_weekends():
    days = weekdays(dt.date(2026, 12, 21), dt.date(2026, 12, 27))
    assert days == [dt.date(2026, 12, d) for d in (21, 22, 23, 24, 25)]
    assert weekdays(dt.date(2026, 12, 27), dt.date(2026, 12, 21)) == []


def test_month_ends_picks_last_available():
    days = [dt.date(2026, 11, 27), dt.date(2026, 11, 30), dt.date(2026, 12, 24)]
    assert month_ends(days) == [dt.date(2026, 11, 30), dt.date(2026, 12, 24)]
