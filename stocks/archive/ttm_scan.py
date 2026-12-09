#!/usr/bin/env python3
"""PROTOTYPE (2026-12-04): John's variant — the squeeze
criterion is Bollinger and Keltner channels 'very tight
together' instead of a bandwidth percentile.

  BB width  = 4 x stdev20          (SMA20 +/- 2sd)
  KC width  = 3 x ATR20            (EMA20 +/- 1.5 ATR)
  ratio     = BB width / KC width
  TTM on    = ratio < 1.0 (BB narrower than KC)
  'Very tight together' = ratio <= 1.10
Quality layer unchanged from daily_squeeze_scan: dry-up
<= 0.85x, RS within 3% of its 65-day high, weekly context
(above weekly mid or washed weekly base).
"""
import sys
from pathlib import Path

import pandas as pd
import yfinance as yf

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
import bollinger_scan as bs  # noqa: E402
from squeeze_scan import rsi_series  # noqa: E402
from daily_squeeze_scan import weekly_frame  # noqa: E402


def analyse(tk, df, spy_close):
    if df is None or df.empty:
        return None
    df = df.dropna(subset=["Close"])
    if len(df) < 300:
        return None
    closes = df["Close"].astype(float)
    highs = df["High"].astype(float)
    lows = df["Low"].astype(float)
    vols = df["Volume"].astype(float)
    sd = closes.rolling(20).std()
    tr = pd.concat([highs - lows, (highs - closes.shift()).abs(),
                    (lows - closes.shift()).abs()], axis=1).max(axis=1)
    atr = tr.rolling(20).mean()
    ratio = (4 * sd) / (3 * atr)
    if pd.isna(ratio.iloc[-1]):
        return None
    r_now = float(ratio.iloc[-1])
    win = ratio.iloc[-253:-1].dropna()
    pct = float((win < r_now).mean()) * 100 if len(win) >= 200 else None
    price = float(closes.iloc[-1])
    vol10 = float(vols.iloc[-10:].mean())
    vol40 = float(vols.iloc[-50:-10].mean())
    dry_ratio = vol10 / vol40 if vol40 else 9.9
    dry = dry_ratio <= 0.85
    rs = (closes / spy_close.reindex(closes.index).ffill()).dropna()
    rs_gap = (float(rs.iloc[-1]) / float(rs.iloc[-65:].max()) - 1) * 100
    rs_ok = rs_gap >= -3.0
    w = weekly_frame(df)
    ctx, ctx_ok = "against", False
    if len(w) >= 30:
        wc = w["Close"].astype(float)
        mid_w = wc.rolling(20).mean()
        if not pd.isna(mid_w.iloc[-1]):
            rsi_min13 = float(rsi_series(wc).iloc[-13:].min())
            if price > float(mid_w.iloc[-1]):
                ctx, ctx_ok = "above weekly mid", True
            elif rsi_min13 <= 35.0:
                ctx, ctx_ok = "washed weekly base", True
    mid = closes.rolling(20).mean()
    pct_b = (price - (float(mid.iloc[-1]) - 2 * float(sd.iloc[-1]))) \
        / (4 * float(sd.iloc[-1]))
    return {"ticker": tk, "price": round(price, 2),
            "ratio": round(r_now, 2), "pct": (round(pct, 0)
                                              if pct is not None else None),
            "ttm": bool(r_now < 1.0), "tight": bool(r_now <= 1.10),
            "dry_ratio": round(dry_ratio, 2), "dry": dry,
            "rs_gap": round(rs_gap, 1), "rs_ok": rs_ok,
            "ctx": ctx, "ctx_ok": ctx_ok,
            "pct_b": round(pct_b, 2),
            "full": bool(dry and rs_ok and ctx_ok)}


def main():
    tickers = [t for t in bs.build_universe()
               if t not in bs.EXCLUDE_BROKEN_HISTORY]
    spy = yf.download(["SPY"], period="2y", interval="1d",
                      auto_adjust=False, progress=False, threads=False)
    spy_df = spy.xs("SPY", axis=1, level=1) if hasattr(
        spy.columns, "levels") else spy
    spy_close = spy_df["Close"].astype(float)
    res = {}
    for i in range(0, len(tickers), 100):
        chunk = tickers[i:i + 100]
        print(f"Downloading {i + 1}-{i + len(chunk)}...",
              file=sys.stderr)
        try:
            data = yf.download(chunk, period="2y", interval="1d",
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
            r = analyse(tk, df, spy_close)
            if r:
                res[tk] = r

    def fmt(r):
        return (f"{r['ticker']}: ${r['price']} | BB/KC ratio "
                f"{r['ratio']} (own pct {r['pct']}) | dry-up "
                f"{r['dry_ratio']}x | RS gap {r['rs_gap']}% | "
                f"{r['ctx']} | %B {r['pct_b']}")

    ttm = [r for r in res.values() if r["ttm"]]
    tight = [r for r in res.values() if r["tight"]]
    print(f"FUNNEL analysed {len(res)} | TTM on (ratio<1) "
          f"{len(ttm)} | very tight (<=1.10) {len(tight)} | "
          f"very tight + full quality "
          f"{sum(1 for r in tight if r['full'])}")
    full = sorted([r for r in tight if r["full"]],
                  key=lambda r: r["ratio"])
    print(f"\nVERY TIGHT + FULL QUALITY ({len(full)}):")
    for r in full:
        print("  " + fmt(r))
    print("\nTHE SIX BANDWIDTH FINDS under this lens:")
    for tk in ("LUV", "MAS", "ALLE", "RVTY", "FDX", "RCL", "CNP",
               "PTC"):
        r = res.get(tk)
        if r:
            print(f"  {tk}: ratio {r['ratio']} "
                  f"({'TTM ON' if r['ttm'] else 'not nested'})")
    near = sorted([r for r in tight if not r["full"]],
                  key=lambda r: r["ratio"])[:12]
    print(f"\nVERY TIGHT, QUALITY INCOMPLETE (first 12 of "
          f"{len(tight) - len(full)}):")
    for r in near:
        miss = [m for m, ok in (("dry-up", r["dry"]),
                                 ("RS", r["rs_ok"]),
                                 ("weekly ctx", r["ctx_ok"])) if not ok]
        print("  " + fmt(r) + f" | missing: {', '.join(miss)}")


if __name__ == "__main__":
    main()
