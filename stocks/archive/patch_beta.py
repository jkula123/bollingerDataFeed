#!/usr/bin/env python3
"""Backfill `beta` into the four dashboard JSONs + lookup_data.json.

One-off patch (same pattern as patch_pe_highlight.py): fetch Yahoo's beta
for every ticker currently in the files and add the field in place, so the
dashboard can show beta immediately instead of waiting for the next dump.
Going forward, fetch_fundamentals() in bollinger_scan.py supplies `beta`
natively on every dump and lookup. Rows whose ticker has no Yahoo beta
(ETFs such as GLD/ICOP) simply stay without the field; the dashboard
renders those as "—".
"""
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yfinance as yf

BASE = Path("/home/hatch/workspace/stocks")
FILES = [
    BASE / "dashboard_data.json",
    BASE / "dashboard_data_tops.json",
    BASE / "dashboard_data_monthly.json",
    BASE / "dashboard_data_monthly_tops.json",
    BASE / "lookup_data.json",
]


def rows_of(data):
    if isinstance(data, dict):
        return data.get("stocks") or data.get("rows") or []
    return []


def fetch_beta(sym):
    try:
        b = yf.Ticker(sym).info.get("beta")
    except Exception:
        return sym, None
    return sym, round(b, 2) if isinstance(b, (int, float)) else None


def main():
    datas = {}
    tickers = set()
    for path in FILES:
        if not path.exists():
            continue
        data = json.loads(path.read_text())
        datas[path] = data
        for row in rows_of(data):
            if row.get("ticker"):
                tickers.add(row["ticker"])
    print(f"{len(tickers)} unique tickers")
    betas = {}
    with ThreadPoolExecutor(max_workers=10) as ex:
        for sym, beta in ex.map(fetch_beta, sorted(tickers)):
            if beta is not None:
                betas[sym] = beta
    print(f"beta found for {len(betas)} tickers")
    for path, data in datas.items():
        n = 0
        for row in rows_of(data):
            b = betas.get(row.get("ticker"))
            if b is not None:
                row["beta"] = b
                n += 1
        path.write_text(json.dumps(data, indent=1, default=str))
        print(f"{path.name}: beta set on {n} rows")


if __name__ == "__main__":
    main()
