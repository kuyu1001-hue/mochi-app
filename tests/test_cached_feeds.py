"""Checks that run against a warmed cache, skipped when there is none.

These verify the part no unit test can: that the column positions the adapters
read are the columns the exchanges actually publish. Both institutional feeds
expose unlabelled (buy, sell, net) triplets per investor bucket, so the mapping
is confirmed by reconciling the buckets against the row total the exchange
publishes alongside them. A silent off-by-one here would not crash anything --
it would just quietly compute the wrong factor.
"""

import glob
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from twquant.sources.base import to_float

CACHE = Path("data/raw")


def _files(pattern: str) -> list[str]:
    return sorted(glob.glob(str(CACHE / pattern)))


@pytest.mark.skipif(not _files("twse/T86/*.json"), reason="no TWSE cache")
def test_twse_investor_buckets_reconcile():
    """foreign ex-dealer + foreign dealer + trust + dealer == published total."""
    checked = mismatches = 0
    for f in _files("twse/T86/*.json")[:20]:
        payload = json.load(open(f, encoding="utf-8"))
        if not isinstance(payload, dict) or payload.get("stat") != "OK":
            continue
        for r in payload.get("data", []):
            if len(r) < 19:
                continue
            parts = sum(to_float(r[i]) or 0.0 for i in (4, 7, 10, 11))
            if abs(parts - (to_float(r[18]) or 0.0)) > 1:
                mismatches += 1
            checked += 1
    assert checked > 100, "cache too thin to be a meaningful check"
    assert mismatches == 0, f"{mismatches} of {checked} rows do not reconcile"


@pytest.mark.skipif(not _files("tpex/insti_daily/*.json"), reason="no TPEx cache")
def test_tpex_investor_buckets_reconcile():
    """foreign total + trust + dealer total == published grand total."""
    checked = mismatches = 0
    for f in _files("tpex/insti_daily/*.json")[:20]:
        payload = json.load(open(f, encoding="utf-8"))
        if not isinstance(payload, dict) or str(payload.get("stat", "")).lower() != "ok":
            continue
        tables = payload.get("tables") or []
        for r in (tables[0].get("data") or []) if tables else []:
            if len(r) < 24:
                continue
            parts = sum(to_float(r[i]) or 0.0 for i in (10, 13, 22))
            if abs(parts - (to_float(r[23]) or 0.0)) > 1:
                mismatches += 1
            checked += 1
    assert checked > 100, "cache too thin to be a meaningful check"
    assert mismatches == 0, f"{mismatches} of {checked} rows do not reconcile"


@pytest.mark.skipif(not _files("twse/MI_INDEX/*.json"), reason="no TWSE cache")
def test_twse_quote_table_located_by_title():
    """The per-security quote table must be found by title, not by index.

    MI_INDEX returns a list of tables whose order has shifted across site
    revisions, which is why the adapter matches on the title instead.
    """
    from twquant.sources.twse import _find_table

    found = 0
    for f in _files("twse/MI_INDEX/*.json")[:10]:
        payload = json.load(open(f, encoding="utf-8"))
        fields, data = _find_table(payload, "每日收盤行情")
        if data:
            # A session should list on the order of a thousand securities.
            assert len(data) > 500, f"{f}: only {len(data)} rows"
            assert fields[0].strip() == "證券代號"
            found += 1
    assert found > 0, "no session yielded a quote table"
