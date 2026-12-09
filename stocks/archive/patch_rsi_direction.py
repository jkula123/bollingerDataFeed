#!/usr/bin/env python3
"""Backfill RSI direction (rsi_prev, rsi_dir) into the dashboard JSONs.

Computes the 14-bar Wilder's RSI series with the identical formula used by
bollinger_scan.wilder_rsi, on the same closed bars the dumps used (current
in-progress week/month dropped), and stores the previous bar's RSI plus a
direction flag: 'up' if RSI rose >= 1pt vs the prior bar, 'down' if it fell
>= 1pt, else 'flat'. Does NOT touch any other field (in particular it does
not re-run the dumps, so NEW flags are preserved).

Usage: patch_rsi_direction.py
"""
import json
import sys
from datetime import date

import pandas as pd
import yfinance as yf

sys.path.insert(0, "/home/hatch/workspace/stocks")
from bollinger_scan import drop_incomplete_week, wilder_rsi  # noqa: E402

STOCKS = "/home/hatch/workspace/stocks"


def rsi_series(closes, period=14):
    """Full Wilder's RSI series, same formula as wilder_rsi (which returns
    only the last value)."""
    d = closes.diff()
    gain = d.clip(lower=0)
    loss = -d.clip(upper=0)
    avg_gain = gain.ewm(alpha=1 / period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1 / period, adjust=False).mean()
    return 100 - 100 / (1 + avg_gain / avg_loss)


def rsi_direction(closes):
    """(rsi_now, rsi_prev, direction) from a closed-bar closes Series."""
    r = rsi_series(closes).dropna()
    if len(r) < 2:
        return None, None, None
    now, prev = float(r.iloc[-1]), float(r.iloc[-2])
    delta = now - prev
    direction = "up" if delta >= 1.0 else ("down" if delta <= -1.0 else "flat")
    return round(now, 1), round(prev, 1), direction


def patch_weekly():
    path = f"{STOCKS}/dashboard_data.json"
    data = json.load(open(path))
    tickers = [r["ticker"] for r in data["stocks"]]
    d = yf.download(tickers, period="2y", interval="1wk",
                    auto_adjust=False, progress=False, threads=True)
    closes = d["Close"]
    if isinstance(closes, pd.Series):
        closes = closes.to_frame()
    closes, _ = drop_incomplete_week(closes)
    n_ok = n_mismatch = n_missing = 0
    for row in data["stocks"]:
        sym = row["ticker"]
        if sym not in closes.columns:
            n_missing += 1
            continue
        s = closes[sym].dropna()
        if len(s) < 16:
            n_missing += 1
            continue
        now, prev, direction = rsi_direction(s)
        if now is None:
            n_missing += 1
            continue
        stored = row.get("rsi")
        if stored is not None and abs(stored - now) > 0.05:
            print(f"  MISMATCH {sym}: stored rsi {stored} vs recomputed {now}")
            n_mismatch += 1
        row["rsi_prev"] = prev
        row["rsi_dir"] = direction
        n_ok += 1
    json.dump(data, open(path, "w"), indent=1)
    print(f"weekly: {n_ok} patched, {n_mismatch} mismatches, {n_missing} missing")


def patch_monthly():
    path = f"{STOCKS}/dashboard_data_monthly.json"
    data = json.load(open(path))
    tickers = [r["ticker"] for r in data["stocks"]]
    today = date.today()
    d = yf.download(tickers, period="5y", interval="1mo",
                    auto_adjust=False, progress=False, threads=True)
    closes = d["Close"]
    if isinstance(closes, pd.Series):
        closes = closes.to_frame()
    if closes.index[-1].year == today.year and closes.index[-1].month == today.month:
        closes = closes.iloc[:-1]  # drop in-progress month
    n_ok = n_mismatch = n_missing = 0
    for row in data["stocks"]:
        sym = row["ticker"]
        if sym not in closes.columns:
            n_missing += 1
            continue
        s = closes[sym].dropna()
        if len(s) < 16:
            n_missing += 1
            continue
        now, prev, direction = rsi_direction(s)
        if now is None:
            n_missing += 1
            continue
        stored = row.get("rsi")
        if stored is not None and abs(stored - now) > 0.05:
            print(f"  MISMATCH {sym}: stored rsi {stored} vs recomputed {now}")
            n_mismatch += 1
        row["rsi_prev"] = prev
        row["rsi_dir"] = direction
        n_ok += 1
    json.dump(data, open(path, "w"), indent=1)
    print(f"monthly: {n_ok} patched, {n_mismatch} mismatches, {n_missing} missing")


if __name__ == "__main__":
    patch_weekly()
    patch_monthly()
