"""Date helpers. TWSE and TPEx publish dates in the ROC calendar."""

from __future__ import annotations

import datetime as dt
import re

ROC_OFFSET = 1911


def roc_to_date(value: str) -> dt.date | None:
    """Parse a ROC date string into a date.

    Accepts the forms the exchanges actually emit: ``1151224``, ``115/12/24``
    and ``115年12月24日``. Returns None when the value is blank or malformed.
    """
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    digits = re.findall(r"\d+", s)
    if len(digits) == 1 and len(digits[0]) in (6, 7):
        # Packed form: last 4 chars are MMDD, the rest is the ROC year.
        packed = digits[0]
        year, month, day = int(packed[:-4]), int(packed[-4:-2]), int(packed[-2:])
    elif len(digits) >= 3:
        year, month, day = int(digits[0]), int(digits[1]), int(digits[2])
    else:
        return None
    try:
        return dt.date(year + ROC_OFFSET, month, day)
    except ValueError:
        return None


def date_to_roc(d: dt.date) -> str:
    """Render a date in the packed ROC form, e.g. 2026-12-24 -> '1151224'."""
    return f"{d.year - ROC_OFFSET}{d.month:02d}{d.day:02d}"


def twse_param(d: dt.date) -> str:
    """Date parameter format used by www.twse.com.tw endpoints."""
    return d.strftime("%Y%m%d")


def tpex_param(d: dt.date) -> str:
    """Date parameter format used by www.tpex.org.tw endpoints."""
    return d.strftime("%Y/%m/%d")


def weekdays(start: dt.date, end: dt.date) -> list[dt.date]:
    """Every Mon-Fri date in [start, end].

    This is a candidate list, not a trading calendar: Taiwan market holidays
    and typhoon closures still land in it. The fetchers treat an empty payload
    as "not a trading day" and cache that fact, which derives the real calendar
    from the data itself rather than from a hardcoded holiday table.
    """
    if end < start:
        return []
    out = []
    cur = start
    while cur <= end:
        if cur.weekday() < 5:
            out.append(cur)
        cur += dt.timedelta(days=1)
    return out


def month_ends(dates: list[dt.date]) -> list[dt.date]:
    """The last available date within each calendar month of ``dates``."""
    by_month: dict[tuple[int, int], dt.date] = {}
    for d in sorted(dates):
        by_month[(d.year, d.month)] = d
    return [by_month[k] for k in sorted(by_month)]
