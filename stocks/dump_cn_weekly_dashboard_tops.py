#!/usr/bin/env python3
"""Regenerate the CN weekly Bollinger Tops dashboard data file.

Mirror of dump_weekly_dashboard_tops.py for the CSI 300 (China tier):
merges the confirmed weekly tops scan (closed weeks) with the intra-week
tops read (current partial week), latest price wins; enriched with the
CN pipeline and sorted by P/E descending (most stretched first). The
overvalued flag is the CN variant (trailing P/E above its CN sector
median + forward P/E > 20; see cn_scan.add_overvalued_cn). Writes
~/workspace/stocks/dashboard_data_cn_tops.json. Read-only with respect
to alert state (never touches cn_*_state.json).

Usage:
  dump_cn_weekly_dashboard_tops.py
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

OUT = Path(__file__).resolve().parent / "dashboard_data_cn_tops.json"


def main():
    today = datetime.now(SHANGHAI).date()
    if today.weekday() < 5:  # Mon-Fri: the week is still in progress
        read_type = "intra-week"
    else:  # Sat/Sun: the week is closed
        read_type = "confirmed"
    as_of_date = cn_scan.latest_cn_close_date()
    tickers = cn_scan.load_cn_universe()
    closed = cn_scan.scan_tickers_tops_cn(tickers)
    intra = cn_scan.scan_intraweek_tops_cn(tickers)
    merged = {r["ticker"]: r for r in closed}
    for r in intra:
        merged[r["ticker"]] = r
    results = cn_scan.enrich_fundamentals_cn(bs.sort_by_pe_desc(list(merged.values())))
    results = cn_scan.enrich_cn_rows(results, monthly=False, tops=True, signal_date=as_of_date.isoformat(), source="cn_tops")
    bs.mark_new(results, OUT)
    indices, indices_date = cn_scan.fetch_indices_cn()
    regime = cn_scan.fetch_regime_cn()
    out = {
        "read_type": read_type,
        "check_date": today.isoformat(),
        "as_of": as_of_date.isoformat() + " close (" + as_of_date.strftime("%a") + ")",
        "intraweek": read_type == "intra-week",
        "note": ("Intra-week snapshot: upper-band touches are unconfirmed until Friday's close."
                 if read_type == "intra-week" else
                 "Confirmed weekly scan (closed weeks only)."),
        "stocks": results,
        "indices": indices,
        "regime": regime,
        "indices_date": indices_date,
        "screaming_sells": [r["ticker"] for r in results if r.get("overvalued") and r.get("overbought")],
        "overvalued": [r["ticker"] for r in results if r.get("overvalued")],
        "overbought": [(r["ticker"], r.get("rsi")) for r in results if r.get("overbought")],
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
