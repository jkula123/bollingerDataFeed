#!/usr/bin/env python3
"""PROTOTYPE — weekly band-walk scan ("the bull run continuing").

John's pattern definition (2026-12-06), given while eye-checking
the pullback prototype: on weekly bars a continuing bull run is
price STICKING TO THE UPPER BAND in SMALL BARS while the MIDDLE
BAND POINTS UP — the classic "walking the band" signature. This
is the opposite read of the same geometry the Tops scan treats as
overvaluation: Tops fires on one stretched week plus valuation;
this requires a persistent, orderly ride.

Gates, all on CLOSED weekly bars, evaluated at bar t:
  1. Middle band rising: SMA20(t) > SMA20(t-3).
  2. Sticking to the upper band: %B >= 0.80 on the latest bar and
     on at least 3 of the last 4 bars.
  3. Small bars: each of the last 3 weekly ranges (High-Low) is
     <= 1.2x the average weekly range of the last 20 weeks — an
     orderly advance, no climax bar.
Nothing is scheduled; prototype for John's eye-check only.
"""
import json
import statistics
import sys
from collections import Counter
from pathlib import Path

import pandas as pd
import yfinance as yf

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
import bollinger_scan as bs  # noqa: E402

PB_MIN = 0.80
PB_BARS, PB_NEED = 4, 3
RANGE_MAX = 1.2
WARMUP = 30


def prep(df):
    if df is None or df.empty:
        return None
    df = df.dropna(subset=["Close"])
    closes = df["Close"].astype(float)
    closes, dropped = bs.drop_incomplete_week(closes)
    highs = df["High"].astype(float)
    lows = df["Low"].astype(float)
    if dropped:
        highs = highs.iloc[:-1]
        lows = lows.iloc[:-1]
    if len(closes) < WARMUP + 5:
        return None
    return closes, highs, lows


def gate_at(c, h, l, t):
    if t < WARMUP:
        return None
    mid = c.rolling(20).mean()
    sd = c.rolling(20).std(ddof=1)
    upper = mid + 2 * sd
    lower = mid - 2 * sd
    if pd.isna(upper.iloc[t]) or pd.isna(mid.iloc[t - 3]):
        return None
    if not float(mid.iloc[t]) > float(mid.iloc[t - 3]):
        return None
    width = (upper - lower).replace(0, pd.NA)
    pb = (c - lower) / width
    recent = [float(pb.iloc[t - k]) for k in range(PB_BARS)]
    if any(pd.isna(x) for x in recent):
        return None
    stuck = sum(1 for x in recent if x >= PB_MIN)
    if recent[0] < PB_MIN or stuck < PB_NEED:
        return None
    rng = (h - l)
    avg_rng = float(rng.iloc[t - 19:t + 1].mean())
    if avg_rng <= 0:
        return None
    last3 = [float(rng.iloc[t - k]) for k in range(3)]
    if any(x > RANGE_MAX * avg_rng for x in last3):
        return None
    return {"close": round(float(c.iloc[t]), 2),
            "pct_b": round(recent[0], 2),
            "stuck_bars": stuck,
            "mid_slope_3w_pct": round(
                (float(mid.iloc[t]) / float(mid.iloc[t - 3]) - 1) * 100, 2),
            "range_ratio": round(max(last3) / avg_rng, 2)}


def main():
    tickers = [t for t in bs.build_universe()
               if t not in bs.EXCLUDE_BROKEN_HISTORY]
    frames = {}
    for i in range(0, len(tickers), 100):
        chunk = tickers[i:i + 100]
        print(f"Downloading {i + 1}-{i + len(chunk)}...", file=sys.stderr)
        try:
            data = yf.download(chunk, period="3y", interval="1wk",
                               auto_adjust=False, progress=False,
                               threads=True)
        except Exception as e:
            print(f"  chunk failed: {e}", file=sys.stderr)
            continue
        for tk in chunk:
            try:
                df = data.xs(tk, axis=1, level=1) if isinstance(
                    data.columns, pd.MultiIndex) else data
            except Exception:
                continue
            p = prep(df)
            if p:
                frames[tk] = p
    print(f"frames: {len(frames)}", file=sys.stderr)

    current = {}
    for tk, (c, h, l) in frames.items():
        d = gate_at(c, h, l, len(c) - 1)
        if d:
            d["as_of"] = str(c.index[-1].date())
            current[tk] = d

    hits_by_week = Counter()
    fwd = {4: [], 8: [], 12: []}
    watch_hits = {}
    for tk, (c, h, l) in frames.items():
        n = len(c)
        dates = [str(d.date()) for d in c.index]
        mine = []
        for t in range(WARMUP, n):
            if dates[t] < "2024-12-01":
                continue
            if gate_at(c, h, l, t):
                hits_by_week[dates[t]] += 1
                mine.append(dates[t])
                for hz in (4, 8, 12):
                    if t + hz < n:
                        fwd[hz].append(
                            (float(c.iloc[t + hz]) / float(c.iloc[t])
                             - 1) * 100)
        if tk in ("NVDA", "AVGO", "PLTR"):
            watch_hits[tk] = mine
    weekly_counts = [hits_by_week[d] for d in sorted(hits_by_week)]
    fwd_stats = {hz: {"n": len(v),
                      "median": round(statistics.median(v), 1) if v else None,
                      "win_rate": round(
                          sum(1 for x in v if x > 0) / len(v) * 100)
                      if v else None}
                 for hz, v in fwd.items()}
    out = {"current": current, "current_count": len(current),
           "history": {
               "median_hits_per_week": (statistics.median(weekly_counts)
                                        if weekly_counts else None),
               "max_hits_one_week": (max(weekly_counts)
                                     if weekly_counts else None),
               "forward": fwd_stats},
           "watch_hits": watch_hits}
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
