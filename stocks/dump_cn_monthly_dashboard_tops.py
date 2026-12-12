#!/usr/bin/env python3
"""Regenerate the CN monthly Bollinger Tops dashboard data file.

Mirror of dump_monthly_dashboard_tops.py for the CSI 300 (China tier).

Modes:
  intramonth (default): current intra-month read — scan_intramonth_tops
    results (developing touches + near vs the 20-month UPPER band from
    closed months), enriched and sorted by trailing P/E descending. The
    confirmed list from the last closed month is included for reference.
  confirmed: the confirmed monthly list from scan_monthly_tops (closed
    months only), as used by the 1st-of-month check.

Writes ~/workspace/stocks/dashboard_data_cn_monthly_tops.json. Read-only
with respect to alert state (never touches cn_*_state.json).

Usage:
  dump_cn_monthly_dashboard_tops.py [--mode intramonth|confirmed]
"""
import argparse
import json
import sys
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

SHANGHAI = ZoneInfo("Asia/Shanghai")

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bollinger_scan as bs
from state_io import save_json_atomic
import errcount
import cn_scan
from dump_monthly_dashboard import next_intramonth_day

OUT = Path(__file__).resolve().parent / "dashboard_data_cn_monthly_tops.json"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--mode", choices=["intramonth", "confirmed"], default="intramonth")
    args = p.parse_args()
    today = datetime.now(SHANGHAI).date()
    tickers = cn_scan.load_cn_universe()

    confirmed = cn_scan.scan_monthly_tops_cn(tickers)
    confirmed_touching = sorted(r["ticker"] for r in confirmed if r["status"] == "touch")
    confirmed_near = sorted(r["ticker"] for r in confirmed if r["status"] == "near")
    last_closed = confirmed[0]["month_of"] if confirmed else None
    # month_of is the last closed month's bar date (e.g. 2026-10-01)
    if last_closed:
        y, m, _ = (int(x) for x in last_closed.split("-"))
        closed_label = date(y, m, 1).strftime("%b %Y") + " close"
    else:
        closed_label = "last closed month"

    if args.mode == "intramonth":
        rows = cn_scan.scan_intramonth_tops_cn(tickers)
        read_type = "intra-month"
        as_of = today.strftime("%b %Y") + " (in progress)"
        nxt = next_intramonth_day(today)
        next_update = "Next check: " + nxt.strftime("%d %b %Y")
        if nxt.day == 1:
            next_update += " (confirmed check, November close)"
        else:
            next_update += " (intra-month); confirmed check 1 " + (
                date(today.year, today.month + 1, 1).strftime("%b %Y")
                if today.month < 12 else date(today.year + 1, 1, 1).strftime("%b %Y")
            )
    else:
        rows = confirmed
        read_type = "confirmed"
        as_of = closed_label + " (last closed month)"
        nxt = next_intramonth_day(today)
        next_update = "Next intra-month check: " + nxt.strftime("%d %b %Y")

    results = cn_scan.enrich_fundamentals_cn(bs.sort_by_pe_desc(rows))
    results = cn_scan.enrich_cn_rows(results, monthly=True, tops=True, signal_date=cn_scan.latest_cn_close_date().isoformat(), source="cn_monthly_tops")
    bs.mark_new(results, OUT)
    indices, indices_date = cn_scan.fetch_indices_cn()
    regime = cn_scan.fetch_regime_cn()
    out = {
        "read_type": read_type,
        "check_date": today.isoformat(),
        "as_of": as_of,
        "confirmed_as_of": closed_label,
        "confirmed_touching": confirmed_touching,
        "confirmed_near": confirmed_near,
        "next_update": next_update,
        "stocks": results,
        "indices": indices,
        "regime": regime,
        "indices_date": indices_date,
        "screaming_sells": [r["ticker"] for r in results if r.get("overvalued") and r.get("overbought")],
        "overvalued": [r["ticker"] for r in results if r.get("overvalued")],
        "overbought": [(r["ticker"], r.get("rsi")) for r in results if r.get("overbought")],
    }
    save_json_atomic(OUT, out, indent=1, default=str)
    print(f"wrote {len(results)} CN stocks ({read_type}, as of {as_of}) to {OUT}")
    print("touching:", [r["ticker"] for r in results if r["status"] == "touch"])
    print("near:", [r["ticker"] for r in results if r["status"] == "near"])
    return 0


if __name__ == "__main__":
    _rc = main()
    print(errcount.summary_line(), file=sys.stderr)
    sys.exit(_rc)
