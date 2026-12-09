#!/usr/bin/env python3
"""Patch the dashboard JSONs with sentiment data (analyst ratings + put/call).

Analyst fields come from Yahoo's info (recommendationKey/Mean, analyst
count, mean target). Put/call comes from bollinger_scan.fetch_putcall
(options volume, 25-60 day expiries). Merges into both dashboard JSONs
in place and prints coverage stats. The dump scripts pick analyst fields
up automatically via fetch_fundamentals; fetch_putcall is wired into them
separately.
"""
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import yfinance as yf
import bollinger_scan as bs

FILES = ["/home/hatch/workspace/stocks/dashboard_data.json",
         "/home/hatch/workspace/stocks/dashboard_data_monthly.json"]


def fetch_analyst(sym):
    try:
        info = yf.Ticker(sym).info
    except Exception:
        return sym, {}
    out = {}
    rec = info.get("recommendationKey")
    mean = info.get("recommendationMean")
    cnt = info.get("numberOfAnalystOpinions")
    tgt = info.get("targetMeanPrice")
    if isinstance(rec, str) and rec:
        out["analyst_rec"] = rec
    if isinstance(mean, (int, float)):
        out["analyst_mean"] = round(mean, 2)
    if isinstance(cnt, (int, float)):
        out["analyst_count"] = int(cnt)
    if isinstance(tgt, (int, float)):
        out["analyst_target"] = round(tgt, 2)
    return sym, out


def main():
    tickers = set()
    docs = []
    for f in FILES:
        d = json.load(open(f))
        docs.append((f, d))
        tickers.update(r["ticker"] for r in d["stocks"])
    tickers = sorted(tickers)
    print(f"{len(tickers)} unique tickers")

    with ThreadPoolExecutor(max_workers=10) as ex:
        analyst = dict(ex.map(fetch_analyst, tickers))
    pc = bs.fetch_putcall(tickers)
    print(f"analyst data: {sum(1 for v in analyst.values() if v)} / {len(tickers)}")
    print(f"put/call data: {len(pc)} / {len(tickers)}")

    n_rec = n_pc = 0
    thin = []
    for f, d in docs:
        for r in d["stocks"]:
            t = r["ticker"]
            a = analyst.get(t, {})
            r.update(a)
            if a.get("analyst_mean") is not None:
                n_rec += 1
                if (a.get("analyst_count") or 0) < 5:
                    thin.append(t)
            p = pc.get(t)
            if p:
                r.update(p)
                n_pc += 1
        json.dump(d, open(f, "w"), indent=1)
        print(f"wrote {f}")
    print(f"rows with analyst mean: {n_rec}, with put/call: {n_pc}")
    print(f"thin analyst coverage (<5 analysts): {sorted(set(thin)) or 'none'}")
    ratios = sorted(v["put_call"] for v in pc.values())
    if ratios:
        print(f"put/call range: {ratios[0]} - {ratios[-1]}, median: {ratios[len(ratios)//2]}")
        print(f"bullish (<1.0): {sum(1 for x in ratios if x < 1.0)}, bearish (>=1.0): {sum(1 for x in ratios if x >= 1.0)}")


if __name__ == "__main__":
    main()
