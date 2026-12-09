#!/usr/bin/env python3
"""Fetch trailing P/E + sector for the CSI 300 universe and compute CN
sector median P/Es (positive P/E only). Mirror of sector_pe_fetch.py for
the China monitor: the CN P/E highlight and the CN Tops overvalued flag
use the sector leg only (own-history medians need EDGAR, which does not
cover A-shares).

Writes:
  cn_sector_pe_raw.json      ticker -> {pe, sector}
  cn_sector_pe_medians.json  sector -> {median_pe, n}
"""
import json
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import yfinance as yf

BASE = "/home/hatch/workspace/stocks"


def fetch_one(ticker):
    for attempt in range(2):
        try:
            info = yf.Ticker(ticker).info
            pe = info.get("trailingPE")
            ps = info.get("priceToSalesTrailing12Months")
            sector = info.get("sector")
            return ticker, {
                "pe": round(pe, 2) if isinstance(pe, (int, float)) and pe > 0 else None,
                "ps": round(ps, 3) if isinstance(ps, (int, float)) and ps > 0 else None,
                "sector": sector,
            }
        except Exception:
            time.sleep(1)
    return ticker, {"pe": None, "sector": None}


def main():
    universe = json.load(open(f"{BASE}/cn_universe.json"))
    tickers = universe["tickers"]
    print(f"{len(tickers)} tickers", flush=True)

    raw = {}
    done = 0
    with ThreadPoolExecutor(max_workers=16) as pool:
        futures = {pool.submit(fetch_one, t): t for t in tickers}
        for fut in as_completed(futures):
            ticker, row = fut.result()
            raw[ticker] = row
            done += 1
            if done % 100 == 0:
                print(f"{done}/{len(tickers)}", flush=True)

    json.dump(raw, open(f"{BASE}/cn_sector_pe_raw.json", "w"), indent=1)

    by_sector = {}
    for t, row in raw.items():
        if row["pe"] is not None and row["sector"]:
            by_sector.setdefault(row["sector"], []).append(row["pe"])

    medians = {}
    for sector, pes in sorted(by_sector.items()):
        medians[sector] = {
            "median_pe": round(statistics.median(pes), 1),
            "n": len(pes),
        }
    json.dump(medians, open(f"{BASE}/cn_sector_pe_medians.json", "w"), indent=1)

    # Sector median P/S (Value-pill fallback read, 2026-12-08).
    by_sector_ps = {}
    for t, row in raw.items():
        if row.get("ps") is not None and row["sector"]:
            by_sector_ps.setdefault(row["sector"], []).append(row["ps"])
    ps_medians = {}
    for sector, pss in sorted(by_sector_ps.items()):
        ps_medians[sector] = {
            "median_ps": round(statistics.median(pss), 2),
            "n": len(pss),
        }
    json.dump(ps_medians, open(f"{BASE}/cn_sector_ps_medians.json", "w"), indent=1)

    have_pe = sum(1 for r in raw.values() if r["pe"] is not None)
    print(f"tickers with positive P/E: {have_pe}/{len(tickers)}", flush=True)
    for sector, m in medians.items():
        print(f"  {sector}: median {m['median_pe']} (n={m['n']})", flush=True)


if __name__ == "__main__":
    main()
