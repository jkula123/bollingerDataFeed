#!/usr/bin/env python3
"""Backfill exact quiet-distribution labels (ta_spec §25).

cmf_distributing is the exact mirror of cmf_accumulating: daily
CMF < 0 while the 20-trading-day price return (last close vs the
close 20 bars earlier, ta_watchlist.ret20_pct) is >= 0.

This utility recomputes only that label from daily bars truncated
at each record's own as_of date — no future bars, no TA rerun, and
no other field is changed (scored ledger fields are preserved).
It covers both calls ledgers, both ta_latest files, all editions
in both ta_feed files, and both card-TA files. Re-running is
idempotent: the same history produces the same labels.

Daily history comes through history_cache.cached_download (2y/1d,
the same request shape analyze_ticker's daily frame uses), so
already-cached tickers are reused. Records whose ticker/as_of
cannot be matched to at least 21 daily bars ending exactly on
as_of get null rather than a guessed label; no-data stubs stay
null.

Usage: cmf_distribution_backfill.py [--dry-run]
"""
import json
import os
import statistics
import sys
import tempfile
from collections import Counter
from datetime import date

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)

import history_cache
import ta_watchlist as tw
from state_io import file_lock, load_json, save_json_atomic

LEDGERS = ["ta_calls.jsonl", "ta_calls_cn.jsonl"]
LATEST = ["ta_latest.json", "ta_latest_cn.json"]
FEEDS = ["ta_feed.json", "ta_feed_cn.json"]
CARDS = ["dashboard_data_ta_cards.json",
         "dashboard_data_cn_ta_cards.json"]


def distributing_from_frame(df, as_of):
    """Exact §25 label from bars ending on as_of, or None.

    None (not False) when the label cannot be computed honestly:
    no frame, unparseable/missing as_of, no bar exactly on as_of,
    fewer than 21 bars through as_of, or null CMF/return.
    """
    if df is None or not as_of:
        return None
    try:
        cutoff = date.fromisoformat(str(as_of)[:10])
    except ValueError:
        return None
    try:
        trunc = df[df.index.date <= cutoff]
    except Exception:
        return None
    trunc = tw.clean(trunc)
    if trunc is None or len(trunc) < 21:
        return None
    if trunc.index[-1].date() != cutoff:
        return None
    cmf = tw.cmf_value(trunc)
    ret20 = tw.ret20_pct(trunc)
    if cmf is None or ret20 is None:
        return None
    return tw.cmf_quiet_flags(cmf, ret20)[1]


def _set_label(rec, frames, as_of=None):
    """Set rec['cmf_distributing']; return the value set."""
    if not isinstance(rec, dict):
        return None
    if rec.get("status") in ("no_data", "error") or (
            "call" in rec and rec.get("call") is None
            and rec.get("cmf_daily") is None):
        value = None
    else:
        value = distributing_from_frame(
            frames.get(rec.get("ticker")),
            as_of or rec.get("as_of"))
    rec["cmf_distributing"] = value
    return value


def apply_to_records(records, frames, as_of=None):
    """Label an iterable of record dicts; return value Counter."""
    return Counter(str(_set_label(r, frames, as_of))
                   for r in records)


def fetch_daily_frames(tickers):
    """{ticker: daily frame} via the shared history cache.

    US and CN tickers are fetched separately so each region keys
    its own session cache. Chunked like the scans so one bad
    chunk cannot sink the rest.
    """
    frames = {}
    groups = [[t for t in tickers if not tw.is_cn_ticker(t)],
              [t for t in tickers if tw.is_cn_ticker(t)]]
    for group in groups:
        for i in range(0, len(group), 100):
            chunk = group[i:i + 100]
            try:
                data = history_cache.cached_download(
                    chunk, period="2y", interval="1d")
            except Exception as exc:
                print(f"  download failed {chunk[:3]}...: {exc}")
                continue
            for tk, df in history_cache._split_frame(
                    data, chunk).items():
                frames[tk] = tw.clean(df)
    return frames


def _read_jsonl(path):
    rows = []
    with open(path) as f:
        for line in f:
            if line.strip():
                rows.append(json.loads(line))
    return rows


def _write_jsonl_atomic(path, rows):
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path),
                               prefix=".tmp-", suffix=".jsonl")
    try:
        with os.fdopen(fd, "w") as f:
            for r in rows:
                f.write(json.dumps(r) + "\n")
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _collect_tickers():
    tickers = set()
    for name in LEDGERS:
        path = os.path.join(BASE, name)
        if os.path.exists(path):
            tickers.update(r.get("ticker")
                           for r in _read_jsonl(path))
    for name in LATEST + CARDS:
        data = load_json(os.path.join(BASE, name), {}) or {}
        stocks = data.get("stocks") or {}
        if isinstance(stocks, dict):
            tickers.update(stocks)
        else:
            tickers.update(r.get("ticker") for r in stocks
                           if isinstance(r, dict))
    for name in FEEDS:
        data = load_json(os.path.join(BASE, name), {}) or {}
        for ed in data.get("editions") or []:
            tickers.update(r.get("ticker")
                           for r in ed.get("stocks") or []
                           if isinstance(r, dict))
    return sorted(t for t in tickers if t)


def _stats(rows):
    """Scored quiet-distribution early-evidence stats."""
    sub = [r for r in rows if r.get("cmf_distributing") is True
           and r.get("scored") and r.get("move_5d_pct") is not None]
    if not sub:
        return {"n": 0, "dates": 0}
    moves = [float(r["move_5d_pct"]) for r in sub]
    excess = [float(r["rel_excess_pct"]) for r in sub
              if r.get("rel_excess_pct") is not None]
    return {
        "n": len(sub),
        "dates": len({r.get("as_of") for r in sub}),
        "mean_5d_pct": round(statistics.mean(moves), 2),
        "median_5d_pct": round(statistics.median(moves), 2),
        "pct_down": round(
            100.0 * sum(m < 0 for m in moves) / len(moves), 1),
        "excess_n": len(excess),
        "mean_excess_pct": (round(statistics.mean(excess), 2)
                            if excess else None),
        "pct_lagged_benchmark": (
            round(100.0 * sum(e < 0 for e in excess) / len(excess), 1)
            if excess else None),
    }


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    dry = "--dry-run" in argv
    tickers = _collect_tickers()
    print(f"tickers: {len(tickers)}")
    frames = fetch_daily_frames(tickers)
    print(f"daily frames: {len(frames)}")

    summary = {}

    for name in LEDGERS:
        path = os.path.join(BASE, name)
        if not os.path.exists(path):
            continue
        with file_lock(path):
            rows = _read_jsonl(path)
            counts = apply_to_records(rows, frames)
            if not dry:
                _write_jsonl_atomic(path, rows)
        summary[name] = {"counts": dict(counts),
                         "scored_distributing": _stats(rows)}
        print(name, dict(counts), summary[name]["scored_distributing"])

    for name in LATEST:
        path = os.path.join(BASE, name)
        data = load_json(path, None)
        if not isinstance(data, dict):
            continue
        stocks = data.get("stocks") or {}
        records = (list(stocks.values()) if isinstance(stocks, dict)
                   else stocks)
        counts = apply_to_records(records, frames,
                                  as_of=data.get("as_of"))
        if not dry:
            save_json_atomic(path, data, indent=1, default=str)
        summary[name] = dict(counts)
        print(name, dict(counts))

    for name in FEEDS:
        path = os.path.join(BASE, name)
        data = load_json(path, None)
        if not isinstance(data, dict):
            continue
        counts = Counter()
        for ed in data.get("editions") or []:
            counts.update(apply_to_records(
                ed.get("stocks") or [], frames,
                as_of=ed.get("as_of")))
        if not dry:
            save_json_atomic(path, data, indent=1, default=str)
        summary[name] = dict(counts)
        print(name, dict(counts))

    for name in CARDS:
        path = os.path.join(BASE, name)
        data = load_json(path, None)
        if not isinstance(data, dict):
            continue
        stocks = data.get("stocks") or {}
        records = (list(stocks.values()) if isinstance(stocks, dict)
                   else stocks)
        counts = apply_to_records(records, frames)
        if not dry:
            save_json_atomic(path, data, indent=1, default=str)
        summary[name] = dict(counts)
        print(name, dict(counts))

    if dry:
        print("dry run — nothing written")
    return summary


if __name__ == "__main__":
    main()
