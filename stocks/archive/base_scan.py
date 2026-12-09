#!/usr/bin/env python3
"""PROTOTYPE (2026-12-04): the 'professional' scanner, built
from the criteria laid out in chat after the ignition scan
was scrapped. It looks for READINESS, not just a trigger:

  Regime header: SPY / QQQ vs their 50d and 200d averages.
  Base quality (all measured BEFORE today's bar):
    * Contraction progression: the high-low range of three
      consecutive 15-trading-day blocks must tighten —
      last block is the smallest and <= 70% of the first.
    * Volume dry-up: mean volume of the last 10 sessions
      <= 85% of the prior 40 sessions' mean.
    * Relative strength: the stock/SPY ratio at (within 3%
      of) its 65-day high yesterday — RS leading while price
      is still in the base.
  Pivot & trigger:
    * Pivot = highest high of the 45 sessions before today.
    * BREAKING OUT: today's close >= pivot on volume
      >= 1.4x the dry-up (10d) mean.
    * READY: close within 3% under the pivot, base criteria
      met, no trigger yet.
  Liquidity: 50d mean dollar volume >= $30M.
"""
import sys
from pathlib import Path

import pandas as pd
import yfinance as yf

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
import bollinger_scan as bs  # noqa: E402


def block_range(df, lo, hi):
    seg = df.iloc[lo:hi]
    if len(seg) < 10:
        return None
    return (float(seg["High"].max()) - float(seg["Low"].min())) \
        / float(seg["Close"].mean()) * 100


def analyse(tk, df, spy_close):
    if df is None or df.empty:
        return None
    df = df.dropna(subset=["Close"])
    if len(df) < 160:
        return None
    closes = df["Close"].astype(float)
    vols = df["Volume"].astype(float)
    price = float(closes.iloc[-1])
    day_chg = (price / float(closes.iloc[-2]) - 1) * 100
    dollar_vol = float((closes * vols).iloc[-50:].mean())
    if dollar_vol < 30e6:
        return None
    r1 = block_range(df, -46, -31)
    r2 = block_range(df, -31, -16)
    r3 = block_range(df, -16, -1)
    if None in (r1, r2, r3):
        return None
    contraction = bool(r3 < r2 and r3 <= 0.70 * r1)
    vol10 = float(vols.iloc[-11:-1].mean())
    vol40 = float(vols.iloc[-51:-11].mean())
    dry_ratio = vol10 / vol40 if vol40 else 9.9
    dry = bool(dry_ratio <= 0.85)
    rs = (closes / spy_close.reindex(closes.index).ffill()).dropna()
    if len(rs) < 70:
        return None
    rs_gap = (float(rs.iloc[-2]) / float(rs.iloc[-67:-1].max()) - 1) * 100
    rs_strong = bool(rs_gap >= -3.0)
    pivot = float(df["High"].iloc[-46:-1].max())
    dist = (price / pivot - 1) * 100
    trig_vol = float(vols.iloc[-1]) / vol10 if vol10 else 0.0
    base_ok = contraction and dry and rs_strong
    breakout = bool(base_ok and price >= pivot and trig_vol >= 1.4)
    ready = bool(base_ok and -3.0 <= dist < 0)
    return {"ticker": tk, "price": round(price, 2),
            "day_chg": round(day_chg, 1), "pivot": round(pivot, 2),
            "dist": round(dist, 1), "r1": round(r1, 1),
            "r2": round(r2, 1), "r3": round(r3, 1),
            "dry_ratio": round(dry_ratio, 2),
            "rs_gap": round(rs_gap, 1),
            "trig_vol": round(trig_vol, 2),
            "contraction": contraction, "dry": dry,
            "rs_strong": rs_strong, "base_ok": base_ok,
            "breakout": breakout, "ready": ready}


def main():
    tickers = [t for t in bs.build_universe()
               if t not in bs.EXCLUDE_BROKEN_HISTORY]
    spy = yf.download(["SPY"], period="2y", interval="1d",
                      auto_adjust=False, progress=False, threads=False)
    spy_df = spy.xs("SPY", axis=1, level=1) if hasattr(
        spy.columns, "levels") else spy
    spy_close = spy_df["Close"].astype(float)
    for sym in ("SPY", "QQQ"):
        d = yf.download([sym], period="2y", interval="1d",
                        auto_adjust=False, progress=False, threads=False)
        dd = d.xs(sym, axis=1, level=1) if hasattr(d.columns, "levels") else d
        c = dd["Close"].astype(float)
        p = float(c.iloc[-1])
        print(f"REGIME {sym}: ${p:.2f} | vs 50d "
              f"{(p / float(c.rolling(50).mean().iloc[-1]) - 1) * 100:+.1f}% "
              f"| vs 200d "
              f"{(p / float(c.rolling(200).mean().iloc[-1]) - 1) * 100:+.1f}%")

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

    def n(pred):
        return sum(1 for r in res.values() if pred(r))

    print("FUNNEL", {
        "universe": len(tickers), "liquid": len(res),
        "contraction": n(lambda r: r["contraction"]),
        "plus_dryup": n(lambda r: r["contraction"] and r["dry"]),
        "plus_rs": n(lambda r: r["base_ok"]),
        "near_pivot(<=5%)": n(lambda r: r["base_ok"]
                              and r["dist"] >= -5.0),
    })

    def fmt(r):
        return (f"{r['ticker']}: ${r['price']} ({r['day_chg']:+}%) | "
                f"pivot ${r['pivot']} ({r['dist']:+}%) | ranges "
                f"{r['r1']}% -> {r['r2']}% -> {r['r3']}% | dry-up "
                f"{r['dry_ratio']}x | RS gap {r['rs_gap']}% | "
                f"trigger vol {r['trig_vol']}x")

    bo = sorted([r for r in res.values() if r["breakout"]],
                key=lambda r: -r["trig_vol"])
    print(f"\nBREAKING OUT ({len(bo)}):")
    for r in bo:
        info = ""
        try:
            t = yf.Ticker(r["ticker"]).info
            info = f" | {t.get('shortName')} | {t.get('sector')}"
        except Exception:
            pass
        print("  " + fmt(r) + info)
    rd = sorted([r for r in res.values() if r["ready"]],
                key=lambda r: -r["dist"])
    print(f"\nREADY — base set, within 3% of pivot ({len(rd)}):")
    for r in rd:
        print("  " + fmt(r))
    near = sorted([r for r in res.values()
                   if r["base_ok"] and -5.0 <= r["dist"] < -3.0],
                  key=lambda r: -r["dist"])
    print(f"\nBASE SET, 3-5% from pivot ({len(near)}):")
    for r in near:
        print("  " + fmt(r))


if __name__ == "__main__":
    main()
