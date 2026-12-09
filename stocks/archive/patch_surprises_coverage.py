#!/usr/bin/env python3
"""Patch the current dashboard JSONs with earnings surprises and interest
coverage, without regenerating anything else (preserves is_new flags,
check_date and all existing fields). The dump scripts fetch these fields
natively from now on; this is a one-off backfill for the live snapshot."""
import json
import os
import sys

sys.path.insert(0, os.path.expanduser("~/workspace/stocks"))
import bollinger_scan as bs

FILES = ["~/workspace/stocks/dashboard_data.json",
         "~/workspace/stocks/dashboard_data_monthly.json"]

tickers = set()
data = {}
for path in FILES:
    p = os.path.expanduser(path)
    with open(p) as f:
        d = json.load(f)
    data[p] = d
    for s in d["stocks"]:
        tickers.add(s["ticker"])
tickers = sorted(tickers)
print(f"{len(tickers)} unique tickers")

es = bs.fetch_earnings_surprises(tickers)
ic = bs.fetch_interest_coverage(tickers)
print(f"earnings surprises: {len(es)}; interest coverage: {len(ic)}")

for p, d in data.items():
    n_es = n_ic = 0
    for r in d["stocks"]:
        t = r["ticker"]
        if t in es:
            r.update(es[t])
            n_es += 1
        if t in ic:
            r.update(ic[t])
            n_ic += 1
    with open(p, "w") as f:
        json.dump(d, f)
    print(f"{os.path.basename(p)}: {len(d['stocks'])} rows, "
          f"{n_es} with surprises, {n_ic} with coverage")

# Spot checks against the probed values.
by_ticker = {}
for d in data.values():
    for r in d["stocks"]:
        by_ticker.setdefault(r["ticker"], r)
for t in ["NVDA", "MU", "BA", "FIS", "ALNY", "LITE", "COIN", "INTC"]:
    r = by_ticker.get(t, {})
    print(f"  {t}: surprise={r.get('earn_surprise')} coverage={r.get('int_coverage')}")
print("  GLD/ICOP surprise:", by_ticker.get("GLD", {}).get("earn_surprise"),
      by_ticker.get("ICOP", {}).get("earn_surprise"))
print("  banks coverage (expect None):",
      {t: by_ticker.get(t, {}).get("int_coverage") for t in ["C", "JPM", "WFC"]})
print("  NEW flags preserved:",
      sum(1 for d in data.values() for r in d["stocks"] if r.get("is_new")))
