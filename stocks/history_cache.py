#!/usr/bin/env python3
"""Shared price-history cache (audit item 4, John, 2026-12-09).

The same universe/close was downloaded many times: Saturday US ran
Bottoms (2y weekly), Tops (2y weekly), capitulation (2y weekly),
pullback (3y weekly) and squeeze (max weekly) back to back, CN
mirrored it, and the daily briefing screaming checks repeated the
weekly + monthly downloads every morning.

This cache shares only *identical* requests — same period, same
interval, auto_adjust=False — stored per ticker so consumers with
different chunk sizes (Bollinger 300, capitulation/pullback 100,
score ledgers arbitrary subsets) still hit. Shorter-period slicing
of a longer download is deliberately NOT done: Wilder RSI and EMA
seeding are path-dependent, so a sliced frame is not byte-identical
to a true shorter-period download.

Keying is by last completed market session (America/New_York for
US tickers, Asia/Shanghai for .SS/.SZ), not run date: Saturday
10:30 CST Bottoms and 11:00 Tops share Friday's session, Sunday /
Monday-morning briefing screaming reuses it too, and Wed/Fri
intraweek (Tue/Thu US close) shares with that morning's briefing.
While the market is in session the cache is bypassed entirely
(direct download, nothing stored) so intraday partial bars behave
exactly as before. Holidays are not modelled: on a holiday the
session key advances, the cache misses, and we re-download — the
safe direction.

Sanity gate before anything is stored (NVDA-options-glitch class):
the download must be non-empty, carry a Close field, have data for
>=90% of requested tickers (one miss allowed on small subsets),
and its last bar must be recent relative to the session date.
A failed gate, a corrupt cache file, or any assembly error falls
back to a direct download — worst case behaves exactly like today.
Tickers with no data are never negative-cached; they are assembled
as all-NaN columns (the shape yf.download returns) and re-fetched
next time, so per-ticker daily-bar fallbacks still trigger.

Storage: one pickle per (region, period, interval, session date)
in history_cache/, {ticker: flat OHLCV frame}. Pruned to ~2 weeks.
"""
import os
import pickle
import tempfile
from datetime import datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import yfinance as yf

from state_io import file_lock

BASE = Path(__file__).resolve().parent
CACHE_DIR = BASE / "history_cache"
FIELDS = ["Adj Close", "Close", "High", "Low", "Open", "Volume"]  # yf order
PRUNE_DAYS = 14

_MARKETS = {
    # region: (timezone, session open, session close)
    "us": (ZoneInfo("America/New_York"), time(9, 30), time(16, 0)),
    "cn": (ZoneInfo("Asia/Shanghai"), time(9, 30), time(15, 0)),
}


def _region(tickers):
    return "cn" if tickers and all(
        t.endswith((".SS", ".SZ")) for t in tickers) else "us"


def _session(tickers, now=None):
    """(region, last completed session date, market_open_now)."""
    region = _region(tickers)
    tz, open_t, close_t = _MARKETS[region]
    local = (now or datetime.now(tz)).astimezone(tz)
    market_open = local.weekday() < 5 and open_t <= local.time() < close_t
    day = local.date()
    if not (local.weekday() < 5 and local.time() >= close_t):
        day -= timedelta(days=1)
        while day.weekday() >= 5:
            day -= timedelta(days=1)
    return region, day, market_open


def _cache_path(region, period, interval, session_date):
    return CACHE_DIR / f"{region}_{period}_{interval}_{session_date}.pkl"


def _load(path):
    try:
        with open(path, "rb") as f:
            data = pickle.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save(path, data):
    """Store merged under flock (audit item 1): overlapping scans
    each hold a partial ticker set; merge with disk so neither
    process's tickers are lost. Returns the merged dict."""
    try:
        CACHE_DIR.mkdir(exist_ok=True)
        with file_lock(path):
            merged = {**_load(path), **data}
            fd, tmp = tempfile.mkstemp(dir=CACHE_DIR, prefix=".tmp-",
                                       suffix=".pkl")
            try:
                with os.fdopen(fd, "wb") as f:
                    pickle.dump(merged, f)
                os.replace(tmp, path)
            except BaseException:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                raise
        _prune()
        return merged
    except Exception:
        return data  # cache is an optimization; never break a scan


def _prune():
    try:
        cutoff = datetime.now().timestamp() - PRUNE_DAYS * 86400
        for p in CACHE_DIR.glob("*.pkl"):
            if p.stat().st_mtime < cutoff:
                p.unlink()
    except Exception:
        pass


def _split_frame(data, tickers):
    """{ticker: flat frame} for tickers with any Close data."""
    out = {}
    if data is None or getattr(data, "empty", True):
        return out
    for tk in tickers:
        try:
            if isinstance(data.columns, pd.MultiIndex):
                df = data.xs(tk, axis=1, level=1)
            else:
                df = data
        except Exception:
            continue
        if "Close" not in df.columns or df["Close"].notna().sum() == 0:
            continue
        out[tk] = df[[c for c in FIELDS if c in df.columns]].copy()
    return out


def _gate_ok(data, tickers, interval, session_date):
    """Sanity gate: refuse to cache a glitched/truncated download."""
    if data is None or getattr(data, "empty", True) or len(data.index) == 0:
        return False
    present = _split_frame(data, tickers)
    allowed_missing = max(1, int(len(tickers) * 0.1 + 0.999))
    if len(tickers) - len(present) > allowed_missing:
        return False
    last_bar = data.index[-1].date()
    max_age = 45 if interval == "1mo" else 10
    if (session_date - last_bar).days > max_age:
        return False
    if (last_bar - session_date).days > 1:
        return False
    return True


def _assemble(frames, tickers):
    """Rebuild the yf.download shape: MultiIndex (field, ticker)
    columns in request order, all-NaN columns for missing tickers,
    flat frame for a single ticker."""
    if len(tickers) == 1:
        df = frames.get(tickers[0])
        if df is None:
            return pd.DataFrame(columns=FIELDS)
        return df.copy()
    parts = {}
    for tk in tickers:
        df = frames.get(tk)
        parts[tk] = df if df is not None else pd.DataFrame(columns=FIELDS)
    data = pd.concat(parts, axis=1)  # columns: (ticker, field)
    data = data.swaplevel(axis=1)
    cols = pd.MultiIndex.from_product([FIELDS, tickers],
                                      names=["Price", "Ticker"])
    return data.reindex(columns=cols)


def cached_download(tickers, period, interval, auto_adjust=False,
                    download_fn=None, _now=None):
    """yf.download(tickers, period, interval, auto_adjust=False,
    progress=False, threads=True) with session-keyed sharing.

    Only exact-parameter, unadjusted requests are cached; anything
    else (auto_adjust=True sparkline, period='max' squeeze) goes
    straight through. Raises whatever the download raises, like
    yf.download, so existing consumer try/except blocks still work.
    """
    tickers = list(tickers)
    fn = download_fn or (lambda t: yf.download(
        t, period=period, interval=interval, auto_adjust=False,
        progress=False, threads=True))
    if auto_adjust or period == "max" or not tickers:
        return fn(tickers)
    region, session_date, market_open = _session(tickers, _now)
    if market_open:
        return fn(tickers)
    path = _cache_path(region, period, interval, session_date)
    cached = _load(path)
    missing = [t for t in tickers if t not in cached]
    if missing:
        data = fn(missing)
        if not _gate_ok(data, missing, interval, session_date):
            # Glitched pull: cache nothing, serve this consumer a
            # direct full download exactly as before the cache.
            return fn(tickers) if len(missing) < len(tickers) else data
        cached.update(_split_frame(data, missing))
        cached = _save(path, cached)
    try:
        return _assemble(cached, tickers)
    except Exception:
        return fn(tickers)
