#!/usr/bin/env python3
"""Fetch-layer cache for Yahoo financial statements (US + China).

Why: the Saturday weekly/monthly dumps, the Watchlist dump and ticker
lookups used to re-fetch the full financial statements (annual income,
quarterly income, quarterly cash flow, earnings-dates table) from Yahoo
for every list row, on every run — interest coverage and share change
each fetched the annual income statement separately, so one ticker
could cost ~6 statement fetches per dump. Statement data only changes
when a company reports (quarterly), so the raw statements are cached
here, at the fetch layer: every downstream computation (P/E history
inputs are separate, R40, FCF growth, margin trend, interest coverage,
share change, earnings surprises, Sankey) runs exactly as before on
cached-or-fresh frames. Only raw statement frames are cached — never
computed row fields, several of which are price-mixed and must stay
fresh.

Refresh rule (per ticker, per statement kind): re-fetch only when
  (a) a newer report period is signalled — fetch_fundamentals already
      pulls Ticker.info (same-day cached since audit item 7;
      mostRecentQuarter still noted every call, detection delay
      at most intraday), and
      note_info() records its mostRecentQuarter here; when that date
      moves past the period the cached statements were fetched under,
      the statements are stale, or
  (b) the cache entry is older than TTL_DAYS (45) — the safety net for
      tickers whose info carries no mostRecentQuarter (ETFs etc.) and
      for consumers that run without an info fetch first.
Otherwise the cached frame is served. Within a process, frames are
memoized, so the three annual-income consumers share one fetch.

Failure handling: a failed fetch falls back to the cached payload when
one exists (stale beats empty) and to an empty DataFrame otherwise —
exactly what yfinance hands the consumers today. A corrupt cache file
or entry degrades to a normal fresh fetch, never a crash.

China tickers (.SS / .SZ) joined the cache 2026-12-09 (audit item 9):
a probe of 8 A-shares showed info.mostRecentQuarter present and
matching the latest quarterly statement column, so the same refresh
rule works; cn_scan.fetch_fundamentals_cn notes it like the US path.

Cache file: fundamentals_cache.json next to this module —
{ticker: {"period": latest statement period (ISO date) at fetch time,
          "kinds": {kind: {"fetched_at": iso, "period_seen": iso|None,
                           "payload": {...}}}}}
Statement payloads are {cols: [ISO dates], index: [row labels],
data: [[float|None, ...], ...]}; the earnings-dates payload keeps its
tz-aware index as epoch-ns + tz name so reconstruction is exact.
"""
import atexit
import json
import threading
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import yfinance as yf

from state_io import file_lock, load_json, merge_dicts, save_json_atomic

HERE = Path(__file__).resolve().parent
CACHE_FILE = HERE / "fundamentals_cache.json"
TTL_DAYS = 45

ANNUAL = "annual_income"
Q_INCOME = "quarterly_income"
Q_CASHFLOW = "quarterly_cashflow"
EARNINGS = "earnings_dates"
STATEMENT_KINDS = (ANNUAL, Q_INCOME, Q_CASHFLOW)
ALL_KINDS = STATEMENT_KINDS + (EARNINGS,)

_lock = threading.RLock()
_memo = {}           # (sym, kind) -> DataFrame
_noted_period = {}   # sym -> date: mostRecentQuarter seen via note_info
_file_cache = None   # loaded fundamentals_cache.json dict
_dirty = False
_last_save = 0.0
_stats = {"fetches": {k: 0 for k in ALL_KINDS}, "hits": 0,
          "stale_serves": 0}


def stats():
    """In-process counters: real Yahoo fetches per kind, cache hits."""
    with _lock:
        return {"fetches": dict(_stats["fetches"]),
                "fetch_total": sum(_stats["fetches"].values()),
                "hits": _stats["hits"],
                "stale_serves": _stats["stale_serves"]}


def note_info(sym, info):
    """Record the latest reported quarter from a fresh Ticker.info dict.

    Called by bollinger_scan.fetch_fundamentals and
    cn_scan.fetch_fundamentals_cn on every call
    (info is same-day cached; see info_cache). mostRecentQuarter is the period end of the most recent
    reported quarter — the signal that new statements exist.
    """
    try:
        mrq = info.get("mostRecentQuarter")
        if isinstance(mrq, (int, float)) and mrq > 0:
            d = datetime.fromtimestamp(mrq, tz=timezone.utc).date()
            with _lock:
                prev = _noted_period.get(sym)
                if prev is None or d > prev:
                    _noted_period[sym] = d
                    # A (newer) period signal: drop any frames memoized
                    # this process so the next access re-checks the
                    # on-disk entry's staleness against it. In the dump
                    # pipeline the note lands (via enrich_fundamentals)
                    # before any statement access, so this is a no-op
                    # there; it only bites in unusual call orderings.
                    for key in [k for k in _memo if k[0] == sym]:
                        del _memo[key]
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Cache file handling
# ---------------------------------------------------------------------------

def _load():
    global _file_cache
    if _file_cache is None:
        try:
            _file_cache = json.loads(CACHE_FILE.read_text())
            if not isinstance(_file_cache, dict):
                _file_cache = {}
        except Exception:
            _file_cache = {}
    return _file_cache


def _save_locked():
    global _dirty, _last_save, _file_cache
    if not _dirty or _file_cache is None:
        return
    try:
        # Merge under flock (audit item 1): overlapping dumps each
        # hold a full in-memory copy; last-writer-wins lost entries.
        with file_lock(CACHE_FILE):
            disk = load_json(CACHE_FILE, {})
            _file_cache = merge_dicts(disk, _file_cache)
            save_json_atomic(CACHE_FILE, _file_cache,
                             separators=(",", ":"))
        _dirty = False
        _last_save = time.time()
    except Exception:
        pass  # a failed save only costs a refetch next run


def _maybe_save():
    global _dirty
    with _lock:
        if _dirty and time.time() - _last_save > 20:
            _save_locked()


def flush():
    with _lock:
        _save_locked()


atexit.register(flush)


# ---------------------------------------------------------------------------
# Frame <-> payload
# ---------------------------------------------------------------------------

def _frame_to_payload(df, kind):
    if kind == EARNINGS:
        idx = df.index
        if not isinstance(idx, pd.DatetimeIndex):
            # yfinance hands back a RangeIndex frame when a ticker has
            # no earnings table at all; only the (empty) shape matters.
            return {"idx_ns": [], "tz": None,
                    "cols": [str(c) for c in df.columns], "data": []}
        ns = idx.as_unit("ns").asi8 if len(idx) else []
        return {"idx_ns": [int(v) for v in ns],
                "tz": str(idx.tz) if idx.tz is not None else None,
                "cols": [str(c) for c in df.columns],
                "data": [[None if pd.isna(v) else float(v) for v in row]
                         for row in df.to_numpy()]}
    return {"cols": [pd.Timestamp(c).strftime("%Y-%m-%d") for c in df.columns],
            "index": [str(i) for i in df.index],
            "data": [[None if pd.isna(v) else float(v) for v in row]
                     for row in df.to_numpy()]}


def _payload_to_frame(payload, kind):
    if kind == EARNINGS:
        idx = pd.DatetimeIndex(payload.get("idx_ns") or [])
        if payload.get("tz"):
            idx = idx.tz_localize("UTC").tz_convert(payload["tz"])
        return pd.DataFrame(payload.get("data") or [],
                            index=idx, columns=payload.get("cols") or [])
    cols = pd.to_datetime(payload.get("cols") or [])
    return pd.DataFrame(payload.get("data") or [],
                        index=payload.get("index") or [], columns=cols)


# ---------------------------------------------------------------------------
# Raw Yahoo fetches (the only network calls this module makes)
# ---------------------------------------------------------------------------

def _fetch_raw(sym, kind):
    """One real Yahoo fetch; None on failure, DataFrame otherwise."""
    try:
        tk = yf.Ticker(sym)
        if kind == ANNUAL:
            df = tk.income_stmt
        elif kind == Q_INCOME:
            df = tk.quarterly_income_stmt
        elif kind == Q_CASHFLOW:
            df = tk.quarterly_cashflow
        else:
            df = tk.get_earnings_dates(limit=6)
    except Exception:
        return None
    if df is None:
        return pd.DataFrame()
    return df


def _safe_frame(payload, kind):
    """Reconstruct a frame, or None when the payload is unusable.

    A payload missing its structural keys is corrupt (a legitimately
    empty statement still carries them), so it degrades to a refetch
    rather than serving an empty frame."""
    if not isinstance(payload, dict):
        return None
    need = ("idx_ns", "tz", "cols", "data") if kind == EARNINGS else (
        "cols", "index", "data")
    if any(k not in payload for k in need):
        return None
    try:
        return _payload_to_frame(payload, kind)
    except Exception:
        return None


def _latest_period(frames):
    """Newest statement column date across the statement frames."""
    latest = None
    for df in frames:
        if df is None or df.empty or len(df.columns) == 0:
            continue
        try:
            d = pd.Timestamp(df.columns[0]).date()
        except Exception:
            continue
        if latest is None or d > latest:
            latest = d
    return latest


def _entry_stale(entry, kind, signal):
    """(stale, reason) for one kind of one ticker's cache entry."""
    if entry is None:
        return True
    kinds = entry.get("kinds")
    if not isinstance(kinds, dict):
        return True
    k = kinds.get(kind)
    if not k or not isinstance(k, dict) or "payload" not in k:
        return True
    try:
        fetched = datetime.fromisoformat(k["fetched_at"])
        if fetched.tzinfo is None:
            fetched = fetched.replace(tzinfo=timezone.utc)
        if datetime.now(timezone.utc) - fetched > timedelta(days=TTL_DAYS):
            return True
    except Exception:
        return True
    if signal is not None:
        seen = k.get("period_seen")
        if seen:
            try:
                if signal > date.fromisoformat(seen):
                    return True
            except Exception:
                return True
    return False


def _get(sym, kind):
    global _dirty
    key = (sym, kind)
    if key in _memo:
        return _memo[key]
    with _lock:
        signal = _noted_period.get(sym)
        cache = _load()
        entry = cache.get(sym)
        if not isinstance(entry, dict):
            entry = None
        group = STATEMENT_KINDS if kind in STATEMENT_KINDS else (kind,)
        stale = {k: _entry_stale(entry, k, signal) for k in group}
        if not stale[kind]:
            df = _safe_frame(entry["kinds"][kind]["payload"], kind)
            if df is not None:
                _stats["hits"] += 1
                _memo[key] = df
                return df
            stale[kind] = True  # corrupt payload: fall through to fetch
    # Fetch outside the lock (network); the group refreshes together —
    # a new report period moves all three statements at once, and the
    # earnings table with it when its own trigger has fired.
    fetched = {}
    for k in group:
        if stale[k]:
            df = _fetch_raw(sym, k)
            with _lock:
                _stats["fetches"][k] += 1
            fetched[k] = df
    with _lock:
        cache = _load()
        entry = cache.get(sym)
        if not isinstance(entry, dict):
            entry = {"period": None, "kinds": {}}
            cache[sym] = entry
        if not isinstance(entry.get("kinds"), dict):
            entry["kinds"] = {}
        kinds = entry["kinds"]
        now = datetime.now(timezone.utc).isoformat()
        if kind in STATEMENT_KINDS:
            frames = []
            for k in STATEMENT_KINDS:
                if fetched.get(k) is not None:
                    frames.append(fetched[k])
                elif k in kinds:
                    old = _safe_frame(kinds[k].get("payload"), k)
                    if old is not None:
                        frames.append(old)
            latest = _latest_period(frames)
            if latest is not None:
                entry["period"] = latest.isoformat()
            period_seen = signal or latest
            for k in STATEMENT_KINDS:
                if fetched.get(k) is not None:
                    try:
                        payload = _frame_to_payload(fetched[k], k)
                    except Exception:
                        continue  # unserializable: serve fresh, cache nothing
                    kinds[k] = {
                        "fetched_at": now,
                        "period_seen": period_seen.isoformat() if period_seen else None,
                        "payload": payload,
                    }
        else:
            period_seen = signal
            if period_seen is None and entry.get("period"):
                try:
                    period_seen = date.fromisoformat(entry["period"])
                except Exception:
                    period_seen = None
            if fetched.get(kind) is not None:
                try:
                    kinds[kind] = {
                        "fetched_at": now,
                        "period_seen": period_seen.isoformat() if period_seen else None,
                        "payload": _frame_to_payload(fetched[kind], kind),
                    }
                except Exception:
                    pass  # unserializable: serve fresh, cache nothing
        _dirty = True
        # Serve: fresh fetch wins, else the cached payload (stale beats
        # empty), else an empty frame — yfinance's failure shape today.
        if fetched.get(kind) is not None:
            df = fetched[kind]
        elif kind in kinds and _safe_frame(kinds[kind].get("payload"), kind) is not None:
            _stats["stale_serves"] += 1
            df = _safe_frame(kinds[kind]["payload"], kind)
        else:
            df = pd.DataFrame()
        _memo[key] = df
    _maybe_save()
    return df


# ---------------------------------------------------------------------------
# Public accessors — drop-in replacements for the yfinance attributes
# ---------------------------------------------------------------------------

def annual_income(sym):
    """Annual income statement (yf .financials / .income_stmt)."""
    return _get(sym, ANNUAL)


def quarterly_income(sym):
    """Quarterly income statement (yf .quarterly_financials)."""
    return _get(sym, Q_INCOME)


def quarterly_cashflow(sym):
    """Quarterly cash-flow statement (yf .quarterly_cashflow)."""
    return _get(sym, Q_CASHFLOW)


def earnings_dates(sym):
    """Earnings-dates table (yf .get_earnings_dates(limit=6))."""
    return _get(sym, EARNINGS)
