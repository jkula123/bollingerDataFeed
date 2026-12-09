#!/usr/bin/env python3
"""One-off backfill for the §§23 + 25 ledger labels (build Sat 2026-12-05,
run Thu 2026-12-03 at John's request).

Adds monthly_trend, monthly_macd_up, cmf_daily, cmf_weekly and
cmf_accumulating to every existing ta_calls.jsonl row, computed as of
each row's own date with NO lookahead:
  - monthly: months completed before the row's date (same rule as
    monthly_trend_from_closes — the current partial month dropped);
  - CMF: the 20 daily / weekly bars ending on the row's as_of, and the
    20-trading-day return from the same truncated daily series.

Fetches each ticker's monthly (max, 1mo), weekly (5y, 1wk) and daily
(2y, 1d) history once and reuses it for all of that ticker's rows.
Idempotent: re-running recomputes and overwrites the five fields.
Prints a per-ticker coverage summary and detail for three sample rows
(NVDA, VZ, SPCX — the hand-verification set) so the values can be
checked against the raw series.

Usage: python3 ta_backfill_20261205.py [--dry-run]
"""
import json
import os
import sys
from datetime import date

import yfinance as yf

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
import ta_watchlist as tw

LEDGER = os.path.join(BASE, "ta_calls.jsonl")
DETAIL = [("NVDA", None), ("VZ", None), ("SPCX", None)]


def fetch(tk, period, interval):
    try:
        df = tw.clean(yf.Ticker(tk).history(period=period,
                                            interval=interval,
                                            auto_adjust=False))
    except Exception as exc:
        print(f"  fetch failed {tk} {interval}: {exc}")
        df = None
    return df


def main():
    dry = "--dry-run" in sys.argv
    rows = tw.load_ledger()
    print(f"ledger rows: {len(rows)}")
    tickers = sorted({r["ticker"] for r in rows})
    frames = {}
    for tk in tickers:
        frames[tk] = {
            "monthly": fetch(tk, "max", "1mo"),
            "weekly": fetch(tk, "5y", "1wk"),
            "daily": fetch(tk, "2y", "1d"),
        }
        m = frames[tk]["monthly"]
        print(f"  {tk}: monthly {0 if m is None else len(m)} bars, "
              f"weekly {0 if frames[tk]['weekly'] is None else len(frames[tk]['weekly'])}, "
              f"daily {0 if frames[tk]['daily'] is None else len(frames[tk]['daily'])}")
    filled = 0
    monthly_split = {"up": 0, "down": 0, "mixed": 0, "null": 0}
    for r in rows:
        tk = r["ticker"]
        f = frames[tk]
        cutoff = date.fromisoformat(r["date"])
        as_of = r.get("as_of")
        # --- monthly (Part 1): months completed before the row date.
        m = f["monthly"]
        trend, macd_up = (None, None)
        if m is not None and len(m):
            trend, macd_up = tw.monthly_trend_from_closes(
                m["Close"], cutoff)
        r["monthly_trend"] = trend
        r["monthly_macd_up"] = macd_up
        monthly_split[trend or "null"] += 1
        # --- CMF (Part 3): bars ending on the row's as_of.
        d = f["daily"]
        w = f["weekly"]
        cd = cw = None
        acc = False
        if d is not None and len(d) and as_of:
            d_trunc = d[d.index.date <= date.fromisoformat(as_of)]
            cd = tw.cmf_value(d_trunc)
            ret20 = tw.ret20_pct(d_trunc)
            acc = bool(cd is not None and cd > 0
                       and ret20 is not None and ret20 <= 0)
        if w is not None and len(w) and as_of:
            w_trunc = w[w.index.date <= date.fromisoformat(as_of)]
            cw = tw.cmf_value(w_trunc)
        r["cmf_daily"] = round(cd, 4) if cd is not None else None
        r["cmf_weekly"] = round(cw, 4) if cw is not None else None
        r["cmf_accumulating"] = acc
        filled += 1
    print(f"backfilled rows: {filled}")
    print(f"monthly split over all rows: {monthly_split}")
    # --- detail for the hand-verification set: the latest row per name.
    for tk, _ in DETAIL:
        cand = [r for r in rows if r["ticker"] == tk]
        if not cand:
            print(f"  {tk}: no rows")
            continue
        r = cand[-1]
        f = frames[tk]
        m = f["monthly"]
        cutoff = date.fromisoformat(r["date"])
        print(f"  DETAIL {tk} row {r['date']} as_of {r['as_of']}: "
              f"monthly_trend={r['monthly_trend']} "
              f"monthly_macd_up={r['monthly_macd_up']} "
              f"cmf_daily={r['cmf_daily']} cmf_weekly={r['cmf_weekly']} "
              f"cmf_accumulating={r['cmf_accumulating']}")
        if m is not None and len(m):
            keep = (m.index.year * 12 + m.index.month) < \
                (cutoff.year * 12 + cutoff.month)
            s = m["Close"].dropna()[keep]
            print(f"    completed months: {len(s)}; last 3 closes: "
                  f"{[round(float(x), 2) for x in s.iloc[-3:]]} "
                  f"({[d.strftime('%Y-%m') for d in s.index[-3:]]})")
            if len(s) >= 50:
                e20 = tw.ema(s, 20)
                e50 = tw.ema(s, 50)
                _l, _s, hist = tw.macd(s)
                print(f"    EMA20={float(e20.iloc[-1]):.2f} "
                      f"EMA50={float(e50.iloc[-1]):.2f} "
                      f"MACD hist={float(hist.iloc[-1]):.4f}")
    if dry:
        print("dry run — ledger NOT written")
        return 0
    with open(LEDGER, "w") as fh:
        for r in rows:
            fh.write(json.dumps(r) + "\n")
    print(f"wrote {LEDGER}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
