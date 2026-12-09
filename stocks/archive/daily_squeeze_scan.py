#!/usr/bin/env python3
"""PROTOTYPE (2026-12-04): daily squeeze FIND scan — the
criteria laid out in chat. Finds the STATE (for a watch list),
not the release.

State (all three):
  1. Daily bandwidth (20d, 2sd) at/below its 25th percentile
     of the trailing 252 trading days.
  2. Tendency: bandwidth in its lowest quartile on >= 6 of
     the last 20 sessions; OR current percentile <= 10
     (deep squeeze exception).
  3. Contained: no close outside the bands in the last 10
     sessions.
Quality (all three for a full find):
  4. Volume dry-up: last 10 sessions' mean volume <= 0.85x
     the prior 40 sessions'.
  5. RS: stock/SPY ratio within 3% of its 65-day high.
  6. Weekly context: price above the weekly middle band
     (last completed week), OR weekly RSI washed <= 35
     within the last 13 weeks.
"""
import sys
from pathlib import Path

import pandas as pd
import yfinance as yf

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
import bollinger_scan as bs  # noqa: E402
from squeeze_scan import rsi_series  # noqa: E402


def weekly_frame(daily):
    agg = {"Close": "last", "High": "max", "Low": "min",
           "Volume": "sum"}
    w = daily.resample("W-FRI").agg(agg).dropna(subset=["Close"])
    last_daily = daily.index[-1]
    w = w[w.index <= last_daily + pd.Timedelta(days=1)]
    if len(w) and w.index[-1] > last_daily:
        w = w.iloc[:-1]
    return w


def analyse(tk, df, spy_close):
    if df is None or df.empty:
        return None
    df = df.dropna(subset=["Close"])
    if len(df) < 300:
        return None
    closes = df["Close"].astype(float)
    highs = df["High"].astype(float)
    vols = df["Volume"].astype(float)
    mid = closes.rolling(20).mean()
    sd = closes.rolling(20).std()
    upper, lower = mid + 2 * sd, mid - 2 * sd
    bw = (4 * sd / mid) * 100
    if pd.isna(bw.iloc[-1]):
        return None
    win = bw.iloc[-253:-1].dropna()
    if len(win) < 200:
        return None
    bw_now = float(bw.iloc[-1])
    pct = float((win < bw_now).mean()) * 100
    q1 = float(win.quantile(0.25))
    visits = int((bw.iloc[-20:] <= q1).sum())
    deep = pct <= 10.0
    state_bw = pct <= 25.0
    state_dur = visits >= 6 or deep
    outside = bool(((closes.iloc[-10:] > upper.iloc[-10:])
                     | (closes.iloc[-10:] < lower.iloc[-10:])).any())
    state = state_bw and state_dur and not outside
    if not state:
        return {"ticker": tk, "state": False}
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
    pct_b = (price - float(lower.iloc[-1])) / (4 * float(sd.iloc[-1]))
    dist_band = (float(upper.iloc[-1]) / price - 1) * 100
    return {"ticker": tk, "state": True, "price": round(price, 2),
            "bw": round(bw_now, 1), "pct": round(pct, 0),
            "visits": visits, "deep": deep,
            "dry_ratio": round(dry_ratio, 2), "dry": dry,
            "rs_gap": round(rs_gap, 1), "rs_ok": rs_ok,
            "ctx": ctx, "ctx_ok": ctx_ok,
            "pct_b": round(pct_b, 2), "dist_band": round(dist_band, 1),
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
    in_state = [r for r in res.values() if r["state"]]
    full = [r for r in in_state if r["full"]]
    partial = [r for r in in_state if not r["full"]]
    print(f"FUNNEL universe {len(tickers)} | analysed {len(res)} | "
          f"in squeeze state {len(in_state)} | full quality "
          f"{len(full)}")

    def fmt(r):
        return (f"{r['ticker']}: ${r['price']} | BW {r['bw']}% "
                f"(pct {r['pct']:.0f}, visits {r['visits']}/20"
                f"{', DEEP' if r['deep'] else ''}) | dry-up "
                f"{r['dry_ratio']}x | RS gap {r['rs_gap']}% | "
                f"{r['ctx']} | %B {r['pct_b']} | upper band "
                f"{r['dist_band']:+}% away")

    full.sort(key=lambda r: r["pct"])
    print(f"\nFULL FINDS ({len(full)}):")
    for r in full:
        info = ""
        try:
            t = yf.Ticker(r["ticker"]).info
            info = f" | {t.get('shortName')} | {t.get('sector')}"
        except Exception:
            pass
        print("  " + fmt(r) + info)
    partial.sort(key=lambda r: r["pct"])
    print(f"\nIN SQUEEZE, QUALITY INCOMPLETE ({len(partial)}):")
    for r in partial:
        miss = [m for m, ok in (("dry-up", r["dry"]),
                                 ("RS", r["rs_ok"]),
                                 ("weekly ctx", r["ctx_ok"])) if not ok]
        print("  " + fmt(r) + f" | missing: {', '.join(miss)}")


if __name__ == "__main__":
    main()
