#!/usr/bin/env python3
"""Build the CSI 300 universe file (cn_universe.json) for the China monitor.

Source: the official constituent file published by China Securities Index
Co. (csindex.com.cn) — 000300closeweight.xls, the CSI 300 close-weight
file, which lists every constituent's code, Chinese + English name and
exchange. Yahoo tickers are derived from the exchange column (Shanghai
Stock Exchange -> .SS, Shenzhen Stock Exchange -> .SZ); the sector is
Yahoo's own taxonomy, fetched from yfinance info in one threaded pass
(the same source the US pipeline's fetch_fundamentals uses for `sector`).

Writes cn_universe.json in the shape of universe.json ({as_of, source,
count, tickers}) plus a "constituents" list with code / ticker / name /
exchange / sector per stock.

Usage:
  build_cn_universe.py [--file PATH]   (default: download the xls fresh)
"""
import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import pandas as pd
import requests
import yfinance as yf

HERE = Path(__file__).resolve().parent
OUT = HERE / "cn_universe.json"
XLS_URL = ("https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/"
           "file/autofile/closeweight/000300closeweight.xls")
UA_HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                            "AppleWebKit/537.36 Chrome/120 Safari/537.36"}

CODE_COL = "成份券代码Constituent Code"
NAME_CN_COL = "成份券名称Constituent Name"
NAME_COL = "成份券英文名称Constituent Name(Eng)"
EXCH_COL = "交易所英文名称Exchange(Eng)"
DATE_COL = "日期Date"


def yahoo_ticker(code, exchange_eng):
    code = str(code).strip().zfill(6)
    if "Shanghai" in str(exchange_eng):
        suffix, exch = ".SS", "SSE"
    elif "Shenzhen" in str(exchange_eng):
        suffix, exch = ".SZ", "SZSE"
    else:
        raise ValueError(f"unknown exchange {exchange_eng!r} for code {code}")
    # Sanity: Shanghai codes start with 6, Shenzhen with 0/2/3.
    if suffix == ".SS" and not code.startswith("6"):
        raise ValueError(f"Shanghai code {code} does not start with 6")
    if suffix == ".SZ" and code[0] not in "023":
        raise ValueError(f"Shenzhen code {code} has unexpected first digit")
    return code, code + suffix, exch


def fetch_sector(ticker):
    for attempt in range(2):
        try:
            info = yf.Ticker(ticker).info
            return ticker, info.get("sector")
        except Exception:
            time.sleep(1)
    return ticker, None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", help="use a local copy of the csindex xls")
    args = ap.parse_args()
    if args.file:
        raw = Path(args.file).read_bytes()
    else:
        r = requests.get(XLS_URL, headers=UA_HEADERS, timeout=60)
        r.raise_for_status()
        raw = r.content
    import io
    df = pd.read_excel(io.BytesIO(raw), engine="calamine")
    if len(df) < 250:
        print(f"constituent file has only {len(df)} rows — refusing", file=sys.stderr)
        return 1
    file_date = str(df[DATE_COL].iloc[0])  # e.g. 20261030
    as_of = f"{file_date[:4]}-{file_date[4:6]}-{file_date[6:8]}"
    constituents = []
    for _, row in df.iterrows():
        code, ticker, exch = yahoo_ticker(row[CODE_COL], row[EXCH_COL])
        constituents.append({
            "code": code,
            "ticker": ticker,
            "name": str(row[NAME_COL]).strip(),
            "name_cn": str(row[NAME_CN_COL]).strip(),
            "exchange": exch,
            "sector": None,
        })
    print(f"{len(constituents)} constituents from csindex file dated {as_of}; "
          f"fetching Yahoo sectors...", flush=True)
    done = 0
    with ThreadPoolExecutor(max_workers=16) as pool:
        futures = {pool.submit(fetch_sector, c["ticker"]): c for c in constituents}
        for fut in as_completed(futures):
            ticker, sector = fut.result()
            futures[fut]["sector"] = sector
            done += 1
            if done % 100 == 0:
                print(f"  {done}/{len(constituents)}", flush=True)
    constituents.sort(key=lambda c: c["ticker"])
    out = {
        "as_of": as_of,
        "source": "csindex.com.cn official CSI 300 constituent file "
                  "(000300closeweight.xls)",
        "index": "CSI 300",
        "count": len(constituents),
        "tickers": [c["ticker"] for c in constituents],
        "constituents": constituents,
    }
    OUT.write_text(json.dumps(out, indent=1, ensure_ascii=False))
    no_sector = [c["ticker"] for c in constituents if not c["sector"]]
    print(f"wrote {OUT} — {len(constituents)} tickers, "
          f"{len(no_sector)} without a Yahoo sector"
          + (f": {', '.join(no_sector)}" if no_sector else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
