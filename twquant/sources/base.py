"""Shared HTTP plumbing: polite rate limiting, retries and an on-disk cache.

The exchange sites are public but not built to be hammered. Every response is
cached to disk keyed by (dataset, date) so a backtest is fetched once and
replayed offline afterwards.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import os
import random
import time
from pathlib import Path
from typing import Any

import requests

log = logging.getLogger(__name__)

DEFAULT_CACHE = Path(os.environ.get("TWQUANT_CACHE", "data/raw"))

# Seconds between requests. The exchanges throttle aggressively; going faster
# than this earns a temporary block that looks like empty data.
MIN_INTERVAL = float(os.environ.get("TWQUANT_MIN_INTERVAL", "3.0"))

# Base sleep after a throttle response, doubled on each further attempt.
THROTTLE_BACKOFF = float(os.environ.get("TWQUANT_THROTTLE_BACKOFF", "20.0"))

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)


class RateLimiter:
    """Spaces requests at least ``min_interval`` apart, with jitter."""

    def __init__(self, min_interval: float = MIN_INTERVAL) -> None:
        self.min_interval = min_interval
        self._last = 0.0

    def wait(self) -> None:
        elapsed = time.monotonic() - self._last
        delay = self.min_interval - elapsed
        if delay > 0:
            time.sleep(delay + random.uniform(0, 0.4))
        self._last = time.monotonic()


class Fetcher:
    """Cached JSON fetcher for one exchange."""

    def __init__(
        self,
        namespace: str,
        cache_dir: Path | str = DEFAULT_CACHE,
        min_interval: float = MIN_INTERVAL,
        session: requests.Session | None = None,
        offline: bool = False,
    ) -> None:
        self.namespace = namespace
        self.cache_dir = Path(cache_dir) / namespace
        self.offline = offline
        self.limiter = RateLimiter(min_interval)
        self.session = session or requests.Session()
        self.session.headers.update({"User-Agent": USER_AGENT, "Accept": "application/json"})

    def _cache_path(self, dataset: str, key: str) -> Path:
        return self.cache_dir / dataset / f"{key}.json"

    def get(
        self,
        dataset: str,
        url: str,
        params: dict[str, Any] | None = None,
        key: str | None = None,
        max_retries: int = 5,
    ) -> Any:
        """Return parsed JSON, from cache when present.

        A cached ``null`` means "we asked and the exchange had nothing for this
        date" (a holiday, or a dataset that did not exist yet). That is a real
        answer and is not re-fetched.
        """
        key = key or "default"
        path = self._cache_path(dataset, key)
        if path.exists():
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                log.warning("corrupt cache entry %s, refetching", path)

        if self.offline:
            # Cache miss in offline mode is "no data", not an error: it lets a
            # partially warmed cache be analyzed without touching the network.
            return None

        payload = None
        for attempt in range(max_retries):
            self.limiter.wait()
            try:
                resp = self.session.get(url, params=params, timeout=30, allow_redirects=True)
            except requests.RequestException as exc:
                log.warning("%s %s attempt %d: %s", dataset, key, attempt + 1, exc)
                time.sleep(2 ** attempt)
                continue

            # TWSE answers a bodyless 307 (no Location) when it is throttling,
            # so a redirect that requests did not follow means "slow down",
            # not "moved". Treat it like a 429.
            throttled = (
                resp.status_code == 429
                # Any 5xx, which on TPEx includes Cloudflare's 520-530 range.
                or resp.status_code >= 500
                or 300 <= resp.status_code < 400
            )
            if throttled:
                backoff = THROTTLE_BACKOFF * (2 ** attempt)
                log.warning(
                    "%s %s HTTP %d, backing off %.0fs",
                    dataset, key, resp.status_code, backoff,
                )
                time.sleep(backoff)
                continue
            if resp.status_code != 200:
                log.warning("%s %s HTTP %d, giving up", dataset, key, resp.status_code)
                break

            text = resp.text.strip()
            if not text:
                payload = None
                break
            try:
                payload = resp.json()
            except ValueError:
                # The sites serve an HTML error page instead of JSON when they
                # are rate limiting. Treat it as retryable, not as "no data".
                log.warning("%s %s non-JSON response, backing off", dataset, key)
                time.sleep(5 * (2 ** attempt))
                continue
            break

        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        return payload

    def get_for_date(
        self, dataset: str, url: str, params: dict[str, Any], day: dt.date
    ) -> Any:
        return self.get(dataset, url, params=params, key=day.isoformat())


def to_float(value: Any) -> float | None:
    """Parse the number formats the exchanges emit.

    Handles thousands separators, the various dashes used for "no data", HTML
    fragments wrapped around values, and parenthesised negatives.
    """
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    s = str(value).strip()
    if not s:
        return None
    # Strip any HTML the quote tables wrap around the change indicator.
    if "<" in s:
        import re

        s = re.sub(r"<[^>]*>", "", s).strip()
    # TPEx renders ratios as "87.79%"; TWSE renders the same field as a bare
    # number. Strip the sign so both parse to the same units.
    s = (
        s.replace(",", "")
        .replace("+", "")
        .replace("%", "")
        .replace("\u3000", "")
        .replace(" ", "")
    )
    if s in {"", "-", "--", "---", "----", "X", "x", "N/A", "null", "除權息", "除息", "除權"}:
        return None
    negative = s.startswith("(") and s.endswith(")")
    if negative:
        s = s[1:-1]
    try:
        out = float(s)
    except ValueError:
        return None
    return -out if negative else out
