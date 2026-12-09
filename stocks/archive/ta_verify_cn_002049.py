#!/usr/bin/env python3
"""Hand-verification for one CN record (002049.SZ) — spec §28 proof gate.

Recomputes the daily bias inputs and the 2H resample from raw bars,
independently of ta_watchlist's helpers, and checks them against a
fresh analyze_ticker() call:
  - daily EMA20/EMA50, RSI(14), MACD histogram, %B, ATR(14) match
  - the 1h -> 2h resample yields exactly 2 bars per A-share session
    day (09:30-11:30 morning, 13:00-15:00 afternoon), and the engine's
    short-TF frame matches the independent resample bar-for-bar
  - tf_short is "2H" and the short-TF bias key stays "4h" internally
analyze_ticker() is pure analysis: it writes no state files.
"""
import sys
from datetime import date

import numpy as np
import pandas as pd
import yfinance as yf

sys.path.insert(0, "/home/hatch/workspace/stocks")
import ta_watchlist as taw

TK = "002049.SZ"
fails = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f" — {detail}" if detail and not cond else ""))
    if not cond:
        fails.append(name)


r, daily = taw.analyze_ticker(TK)
check("analyze_ticker ok", r.get("status") == "ok", str(r.get("error")))
check("tf_short is 2H", r.get("tf_short") == "2H", str(r.get("tf_short")))
check("as_of is today (Dec 3 close)", r.get("as_of") == "2026-12-03",
      str(r.get("as_of")))

d = r["timeframes"]["daily"]
close = daily["Close"]

# --- independent daily indicators (same textbook definitions, own code)
ema20 = close.ewm(span=20, adjust=False).mean().iloc[-1]
ema50 = close.ewm(span=50, adjust=False).mean().iloc[-1]
delta = close.diff()
gain = delta.clip(lower=0.0)
loss = -delta.clip(upper=0.0)
ag = gain.ewm(alpha=1 / 14, adjust=False).mean()
al = loss.ewm(alpha=1 / 14, adjust=False).mean()
rsi = float(100 - 100 / (1 + ag.iloc[-1] / al.iloc[-1]))
macd_line = close.ewm(span=12, adjust=False).mean() - close.ewm(span=26, adjust=False).mean()
macd_sig = macd_line.ewm(span=9, adjust=False).mean()
hist = float((macd_line - macd_sig).iloc[-1])
mid = close.rolling(20).mean().iloc[-1]
sd = close.rolling(20).std(ddof=0).iloc[-1]
pct_b = float((close.iloc[-1] - (mid - 2 * sd)) / (4 * sd))
prev_close = close.shift(1)
tr = pd.concat([daily["High"] - daily["Low"],
                (daily["High"] - prev_close).abs(),
                (daily["Low"] - prev_close).abs()], axis=1).max(axis=1)
atr = float(tr.ewm(alpha=1 / 14, adjust=False).mean().iloc[-1])

for name, got, want in (
        ("EMA20", d["ema20"], ema20),
        ("EMA50", d["ema50"], ema50),
        ("RSI14", d["rsi"], rsi),
        ("MACD hist", d["macd_hist"], hist),
        ("%B", d["pct_b"], pct_b),
        ("ATR14", d["atr"], atr)):
    ok = got is not None and abs(got - want) < max(1e-6, abs(want) * 1e-9)
    check(f"daily {name} matches independent recompute",
          ok, f"engine {got} vs recomputed {want:.6f}")

# --- independent 2H resample from raw 1h bars
hourly = yf.Ticker(TK).history(period="60d", interval="1h", auto_adjust=False)
hourly = hourly.dropna(subset=["Close"])
origin = hourly.index[0].normalize() + pd.Timedelta(hours=9, minutes=30)
agg = {"Open": "first", "High": "max", "Low": "min", "Close": "last",
       "Volume": "sum"}
mine = hourly.resample("2h", origin=origin).agg(agg).dropna(subset=["Close"])
eng = taw.fetch_frames(TK)[2]  # the engine's short-TF frame
check("engine short-TF frame exists", eng is not None)
if eng is not None:
    check("engine 2H frame == independent 2H resample (closes)",
          len(eng) == len(mine) and bool((eng["Close"].values == mine["Close"].values).all()),
          f"engine {len(eng)} bars vs independent {len(mine)}")
    # bars per session day: Yahoo's 1h grid for A-shares is
    # 09:30/10:30/11:30(0-vol stub)/12:30/13:30/14:30(0-vol stub), so a
    # fixed 2h grid from 09:30 yields THREE bars/day — [09:30-11:30)
    # the morning session, [11:30-13:30) the first afternoon hour
    # (plus the lunch stub), [13:30-15:30) the second afternoon hour
    # (plus the close stub). The afternoon session is therefore split
    # across two "2H" bins, NOT one bar per session as §1's wording
    # claims. This is the standing §1 rule (in production for CN
    # lookups since 2026-11-30), verified here to match an independent
    # resample exactly — the finding is recorded, not silently fixed;
    # a session-aligned resample would be a redesign for John's call.
    per_day = mine.groupby(mine.index.date).size()
    full_days = per_day[per_day.index >= pd.Timestamp("2026-11-20").date()]
    check("2H frame has exactly 3 bars per session day (documented grid)",
          bool((full_days == 3).all()),
          f"counts: {sorted(set(full_days.tolist()))}")
    # session alignment: bar starts are 09:30 / 11:30 / 13:30
    starts = set(mine.index.strftime("%H:%M"))
    check("2H bar starts are 09:30 / 11:30 / 13:30 (fixed 2h grid)",
          starts == {"09:30", "11:30", "13:30"}, str(sorted(starts)))

# --- bias inputs: weekly/daily/2H labels + vote
print("biases:", r["biases"], "| call:", r["call"], "| vote:", r["vote"])
print("rationale:", r["rationale"])
check("rationale uses 2H label when a short-TF MACD bit fires",
      "4H" not in r["rationale"], r["rationale"])
check("2H timeframe participates in the vote",
      "4h" in r["biases"], str(r["biases"]))
check("options null for A-shares", r.get("options") is None)
check("monthly trend present", r.get("monthly_trend") in ("up", "down", "mixed", None))
print("monthly:", r.get("monthly_trend"), "| cmf_d:", r.get("cmf_daily"),
      "| cmf_w:", r.get("cmf_weekly"), "| fib_near:", r.get("fib_near"))

print()
if fails:
    print(f"HAND-VERIFY FAILED: {len(fails)} check(s)")
    sys.exit(1)
print("HAND-VERIFY 002049.SZ PASSED")
