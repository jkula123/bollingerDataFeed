"""Same-day cache for Yahoo Ticker.info + insider results (audit
item 7, John approved 2026-12-09).

TA (06:45) and the watchlist dump (07:30) pulled the same ~35 names'
info and insider data Wed/Fri mornings, and lookups repeated both.
This caches per ticker per calendar day (run date, matching
options_cache.json convention): first pull of the day wins, later
same-day consumers read the file. Keys "SYM|YYYY-MM-DD" in
info_cache.json / insider_cache.json, pruned >14 days, atomic writes
via state_io.

mostRecentQuarter: fundamentals_cache.note_info() still receives the
info dict on every fetch_fundamentals call — cached info carries the
same mostRecentQuarter, and the cache expires next day, so new-report
detection is delayed at most intraday (a report landing after the
day's first pull is picked up next day; statements TTL is the
backstop).

Price-derived info fields (trailingPE, marketCap, ...) freeze at the
day's first pull. No consumer reads info price fields for display
(checked 2026-12-09: no currentPrice/regularMarketPrice use; card
prices come from bars), so nothing visibly regresses intraday.

Failures are never cached: producer returning None/empty, or raising,
leaves no entry and the next caller retries live. Corrupt cache file
degrades to direct pulls.
"""
import atexit
import math
import os
import threading
from datetime import date

import yfinance as yf

from state_io import DatedCacheFile

BASE = os.path.dirname(os.path.abspath(__file__))
_INFO_FILE = DatedCacheFile(os.path.join(BASE, "info_cache.json"))
_INSIDER_FILE = DatedCacheFile(os.path.join(BASE, "insider_cache.json"))
_EST_REV_FILE = DatedCacheFile(os.path.join(BASE, "est_rev_cache.json"))
_lock = threading.RLock()
_dirty = {"info": 0, "insider": 0, "est_rev": 0}
_FLUSH_EVERY = 20  # dirty entries before an interim save


def _sanitize(value):
    """JSON-safe copy: scalars/lists/dicts only, NaN/inf -> None,
    numpy scalars via .item()."""
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {str(k): _sanitize(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_sanitize(v) for v in value]
    item = getattr(value, "item", None)
    if callable(item):
        try:
            return _sanitize(item())
        except Exception:
            return None
    return None


def _cached(cache_file, bucket, sym, kind, producer):
    """producer() -> dict to cache, or None/{} for don't-cache.
    Returns the dict, or None when producer produced nothing."""
    key = f"{sym}|{date.today().isoformat()}"
    with _lock:
        entry = cache_file.load().get(key)
        if isinstance(entry, dict) and isinstance(entry.get(kind), dict) \
                and entry[kind]:
            return dict(entry[kind])
    value = producer()  # outside lock: network pull, may raise
    if not isinstance(value, dict) or not value:
        return None
    value = _sanitize(value)
    with _lock:
        data = cache_file.load()
        entry = data.get(key)
        if not isinstance(entry, dict):
            entry = {}
            data[key] = entry
        entry[kind] = value
        _dirty[bucket] += 1
        if _dirty[bucket] >= _FLUSH_EVERY:
            _flush_locked(bucket)
    return dict(value)


def _flush_locked(bucket):
    if _dirty.get(bucket):
        try:
            {"info": _INFO_FILE, "insider": _INSIDER_FILE,
             "est_rev": _EST_REV_FILE}[bucket].save()
        except Exception:
            pass
        _dirty[bucket] = 0


def flush():
    with _lock:
        _flush_locked("info")
        _flush_locked("insider")
        _flush_locked("est_rev")


atexit.register(flush)


def fetch_info(sym):
    """Ticker.info, same-day cached. Raises on pull failure / empty
    info, matching callers' existing try/except -> {} handling."""
    info = _cached(_INFO_FILE, "info", sym, "info",
                   lambda: yf.Ticker(sym).info or None)
    if not info:
        raise ValueError(f"no info for {sym}")
    return info


def cached_insider(sym, kind, producer):
    """Insider result dict (kind: "activity" | "dollars"), same-day
    cached. producer returns the dict, or None to not cache
    (failure / indistinguishable empty). Returns dict or None."""
    return _cached(_INSIDER_FILE, "insider", sym, kind, producer)


def cached_estimate_revisions(sym, producer):
    """Estimate-revision fields dict, same-day cached (revisions move
    slowly; several dumps + lookups share one pull per day). producer
    returns the fields dict — explicit nulls for no-data are cached
    (CN coverage is thin; don't re-pull known-empty names all day),
    None/{} means failure and is not cached."""
    return _cached(_EST_REV_FILE, "est_rev", sym, "est_rev", producer)
