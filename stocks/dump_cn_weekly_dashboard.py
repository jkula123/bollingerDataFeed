#!/usr/bin/env python3
"""Regenerate the CN weekly Bottoms dashboard data file.

Mirror of dump_weekly_dashboard.py for the CSI 300 (China tier): merges
the confirmed weekly scan (closed weeks) with the intra-week read
(current partial week), latest price wins; enriched with the CN pipeline
(cn_scan.enrich_cn_rows — the CN subset of the US pipeline; the
US-only 13F/put-call/news steps have Eastmoney or no equivalents) and sorted by P/E. Writes
~/workspace/stocks/dashboard_data_cn.json. Read-only with respect to
alert state (never touches cn_*_state.json).

Usage:
  dump_cn_weekly_dashboard.py
"""
import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

SHANGHAI = ZoneInfo("Asia/Shanghai")

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bollinger_scan as bs
from state_io import save_json_atomic
import errcount
import cn_scan

OUT = Path(__file__).resolve().parent / "dashboard_data_cn.json"


def main():
    today = datetime.now(SHANGHAI).date()
    if today.weekday() < 5:  # Mon-Fri: the week is still in progress
        read_type = "intra-week"
    else:  # Sat/Sun: the week is closed
        read_type = "confirmed"
    as_of_date = cn_scan.latest_cn_close_date()
    tickers = cn_scan.load_cn_universe()
    closed = cn_scan.scan_tickers_cn(tickers)
    intra = cn_scan.scan_intraweek_cn(tickers)
    merged = {r["ticker"]: r for r in closed}
    for r in intra:
        merged[r["ticker"]] = r
    results = cn_scan.enrich_fundamentals_cn(bs.sort_by_pe(list(merged.values())))
    results = cn_scan.enrich_cn_rows(results, monthly=False, tops=False, signal_date=as_of_date.isoformat(), source="cn_weekly")
    bs.mark_new(results, OUT)
    indices, indices_date = cn_scan.fetch_indices_cn()
    regime = cn_scan.fetch_regime_cn()
    out = {
        "read_type": read_type,
        "check_date": today.isoformat(),
        "as_of": as_of_date.isoformat() + " close (" + as_of_date.strftime("%a") + ")",
        "intraweek": read_type == "intra-week",
        "note": ("Intra-week snapshot: touches are unconfirmed until Friday's close."
                 if read_type == "intra-week" else
                 "Confirmed weekly scan (closed weeks only)."),
        "stocks": results,
        "indices": indices,
        "regime": regime,
        "indices_date": indices_date,
        "screaming_buys": [r["ticker"] for r in results if r.get("undervalued") and r.get("oversold")],
        "undervalued": [r["ticker"] for r in results if r.get("undervalued")],
        "oversold": [(r["ticker"], r.get("rsi")) for r in results if r.get("oversold")],
    }
    save_json_atomic(OUT, out, indent=1, default=str)
    print(f"wrote {len(results)} CN stocks ({read_type}, as of {out['as_of']}) to {OUT}")
    print("touching:", sum(1 for r in results if r["status"] == "touch"),
          "near:", sum(1 for r in results if r["status"] == "near"))
    return 0


if __name__ == "__main__":
    _rc = main()
    print(errcount.summary_line(), file=sys.stderr)
    sys.exit(_rc)
