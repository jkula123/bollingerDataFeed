#!/usr/bin/env python3
"""Independent hand-verification for the §§23–25 build (2026-12-03).

Recomputes the new fields from the RAW bars with explicit loops
(no pandas ewm, no engine helpers) and compares against the values
the engine wrote into ta_latest.json / ta_calls.jsonl:

  Part 1 — NVDA, VZ, SPCX: monthly EMA20/EMA50 + MACD histogram by
           explicit recursion over completed months; trend + macd_up.
  Part 2 — NVDA weekly + SPY daily fib levels: swing anchors found
           by scanning the raw bars, level arithmetic shown.
  Part 3 — NVDA daily CMF(20): per-bar MFM/MFV shown, sums shown;
           SHOP cmf_accumulating checked against the 20-day return.
"""
import json
import os
import sys
from datetime import date

import yfinance as yf

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE)
import ta_watchlist as tw

LATEST = json.load(open(os.path.join(BASE, "ta_latest.json")))
ROWS = [json.loads(l) for l in open(os.path.join(BASE, "ta_calls.jsonl"))]


def fetch(tk, period, interval):
    return tw.clean(yf.Ticker(tk).history(period=period, interval=interval,
                                          auto_adjust=False))


def ema_loop(vals, n):
    """Explicit EMA recursion (alpha = 2/(n+1)), seeded at vals[0]."""
    a = 2.0 / (n + 1)
    out = [vals[0]]
    for v in vals[1:]:
        out.append(a * v + (1 - a) * out[-1])
    return out


def check(cond, label):
    print(("  PASS " if cond else "  FAIL ") + label)
    return cond


ok = True

# ---------------------------------------------------------------- Part 1
print("PART 1 — monthly trend (explicit-loop EMA/MACD)")
for tk in ("NVDA", "VZ", "SPCX"):
    rec = LATEST["stocks"][tk]
    row = [r for r in ROWS if r["ticker"] == tk][-1]
    m = fetch(tk, "max", "1mo")
    closes = m["Close"].dropna()
    cutoff = date.fromisoformat(row["date"])
    keep = (closes.index.year * 12 + closes.index.month) < \
        (cutoff.year * 12 + cutoff.month)
    s = closes[keep]
    print(f" {tk}: completed months={len(s)} last close="
          f"{float(s.iloc[-1]):.2f} ({s.index[-1].strftime('%Y-%m')})")
    if len(s) < 50:
        ok &= check(rec["monthly_trend"] is None
                    and row["monthly_trend"] is None
                    and rec["monthly_macd_up"] is None,
                    f"{tk}: <50 months -> null (record {rec['monthly_trend']}, "
                    f"ledger {row['monthly_trend']})")
        continue
    vals = [float(x) for x in s]
    e20 = ema_loop(vals, 20)
    e50 = ema_loop(vals, 50)
    macd_line = [a - b for a, b in zip(ema_loop(vals, 12), ema_loop(vals, 26))]
    sig = ema_loop(macd_line, 9)
    hist = macd_line[-1] - sig[-1]
    trend = ("up" if vals[-1] > e50[-1] and e20[-1] > e50[-1] else
             "down" if vals[-1] < e50[-1] and e20[-1] < e50[-1] else "mixed")
    print(f"   EMA20={e20[-1]:.2f} EMA50={e50[-1]:.2f} "
          f"close={vals[-1]:.2f} MACD hist={hist:.4f} -> {trend}, "
          f"macd_up={hist > 0}")
    ok &= check(rec["monthly_trend"] == trend,
                f"{tk}: record trend {rec['monthly_trend']} == hand {trend}")
    ok &= check(row["monthly_trend"] == trend,
                f"{tk}: ledger trend {row['monthly_trend']} == hand {trend}")
    ok &= check(rec["monthly_macd_up"] == (hist > 0),
                f"{tk}: record macd_up {rec['monthly_macd_up']} == hand {hist > 0}")
    ok &= check(row["monthly_macd_up"] == (hist > 0),
                f"{tk}: ledger macd_up {row['monthly_macd_up']} == hand {hist > 0}")

# ---------------------------------------------------------------- Part 2
print("PART 2 — Fib 61.8% (scan raw bars, show arithmetic)")


def hand_fib(df, lookback):
    w = df.tail(lookback)
    highs = [float(x) for x in w["High"]]
    lows = [float(x) for x in w["Low"]]
    dates = list(w.index)
    hi, lo = max(highs), min(lows)
    hi_i = len(highs) - 1 - highs[::-1].index(hi)
    lo_i = len(lows) - 1 - lows[::-1].index(lo)
    if hi_i > lo_i:
        low_before = min(lows[:hi_i + 1])
        lvl = hi - 0.618 * (hi - low_before)
        return {"level": lvl, "kind": "support", "swing_high": hi,
                "swing_low": low_before,
                "hi_date": dates[hi_i].strftime("%Y-%m-%d"),
                "lo_date": dates[lo_i].strftime("%Y-%m-%d")}
    high_before = max(highs[:lo_i + 1])
    lvl = lo + 0.618 * (high_before - lo)
    return {"level": lvl, "kind": "resistance", "swing_high": high_before,
            "swing_low": lo,
            "hi_date": dates[hi_i].strftime("%Y-%m-%d"),
            "lo_date": dates[lo_i].strftime("%Y-%m-%d")}


for tk, tfk, lookback in (("NVDA", "weekly", 52), ("SPY", "daily", 126)):
    rec = LATEST["stocks"][tk]
    df = fetch(tk, "5y", "1wk") if tfk == "weekly" else fetch(tk, "2y", "1d")
    h = hand_fib(df, lookback)
    e = rec["fib"][tfk]
    print(f" {tk} {tfk}: high {h['swing_high']:.2f} on {h['hi_date']}, "
          f"low {h['swing_low']:.2f} on {h['lo_date']}")
    if h["kind"] == "support":
        print(f"   level = {h['swing_high']:.2f} - 0.618 x "
              f"({h['swing_high']:.2f} - {h['swing_low']:.2f}) = {h['level']:.4f}")
    else:
        print(f"   level = {h['swing_low']:.2f} + 0.618 x "
              f"({h['swing_high']:.2f} - {h['swing_low']:.2f}) = {h['level']:.4f}")
    ok &= check(abs(e["level"] - h["level"]) < 0.01,
                f"{tk} {tfk}: record level {e['level']} == hand {h['level']:.4f}")
    ok &= check(e["kind"] == h["kind"],
                f"{tk} {tfk}: record kind {e['kind']} == hand {h['kind']}")
    ok &= check(abs(e["swing_high"] - h["swing_high"]) < 0.01
                and abs(e["swing_low"] - h["swing_low"]) < 0.01,
                f"{tk} {tfk}: anchors match "
                f"({e['swing_high']}/{e['swing_low']})")
    # near / confluent flags against the record's own other levels
    atr = (rec["timeframes"]["daily"] or {}).get("atr")
    near_hand = (abs(h["level"] - rec["price"]) <= 0.5 * atr
                 if atr else False)
    ok &= check(e["near"] == near_hand,
                f"{tk} {tfk}: near {e['near']} == hand {near_hand} "
                f"(price {rec['price']:.2f}, daily ATR {atr:.2f})")
    print(f"   record near={e['near']} confluent={e['confluent']} "
          f"confluent_with={e.get('confluent_with')}")

# ---------------------------------------------------------------- Part 3
print("PART 3 — CMF(20) daily (explicit per-bar sums)")


def hand_cmf(df, n=20):
    sub = df.tail(n)
    tot_mfv = 0.0
    tot_vol = 0.0
    for _, bar in sub.iterrows():
        h, l, c, v = (float(bar["High"]), float(bar["Low"]),
                      float(bar["Close"]), float(bar["Volume"]))
        mfm = 0.0 if h == l else ((c - l) - (h - c)) / (h - l)
        tot_mfv += mfm * v
        tot_vol += v
    return tot_mfv / tot_vol, tot_mfv, tot_vol


for tk in ("NVDA", "SHOP"):
    rec = LATEST["stocks"][tk]
    row = [r for r in ROWS if r["ticker"] == tk][-1]
    d = fetch(tk, "2y", "1d")
    cmf, mfv_sum, vol_sum = hand_cmf(d)
    ret20 = (float(d["Close"].iloc[-1]) / float(d["Close"].iloc[-21]) - 1) * 100
    acc_hand = bool(cmf > 0 and ret20 <= 0)
    print(f" {tk}: sum MFV={mfv_sum:,.0f} sum Vol={vol_sum:,.0f} "
          f"CMF={cmf:.4f} (record {rec['cmf_daily']:.4f}, "
          f"ledger {row['cmf_daily']})")
    print(f"   20d return={ret20:+.2f}% -> accumulating hand={acc_hand} "
          f"(record {rec['cmf_accumulating']}, ledger {row['cmf_accumulating']})")
    ok &= check(abs(rec["cmf_daily"] - cmf) < 0.0005,
                f"{tk}: record CMF == hand CMF")
    ok &= check(abs(row["cmf_daily"] - cmf) < 0.0005,
                f"{tk}: ledger CMF == hand CMF")
    ok &= check(rec["cmf_accumulating"] == acc_hand,
                f"{tk}: record accumulating == hand")
    ok &= check(row["cmf_accumulating"] == acc_hand,
                f"{tk}: ledger accumulating == hand")

print("ALL CHECKS PASSED" if ok else "SOME CHECKS FAILED")
sys.exit(0 if ok else 1)
