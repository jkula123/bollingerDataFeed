#!/usr/bin/env python3
"""Regenerate the monthly Bollinger Tops dashboard data file.

Modes:
  intramonth (default): current intra-month read — scan_intramonth_tops
    results (developing touches + near vs the 20-month UPPER band from
    closed months),
    enriched and sorted by trailing P/E. The confirmed list from the last
    closed month is included for reference.
  confirmed: the confirmed monthly list from scan_monthly_tops (closed
    months only), as used by the 1st-of-month check.

Writes ~/workspace/stocks/dashboard_data_monthly_tops.json. Read-only with
respect to alert state (never touches *_state.json).

Usage:
  dump_monthly_dashboard_tops.py [--mode intramonth|confirmed]
"""
import argparse
import json
import sys
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

# John's calendar (Asia/Shanghai): the 07:52 runs land at 23:52 UTC the day
# before, so a naive date.today() would stamp the previous day on the banner.
SHANGHAI = ZoneInfo("Asia/Shanghai")

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bollinger_scan as bs
from state_io import save_json_atomic
import errcount
import thirteenf
import pe_history
import sankey
import score_list
import signal_scorecard
from dump_weekly_dashboard import latest_close_date
import earnings_validate
import news

OUT = Path(__file__).resolve().parent / "dashboard_data_monthly_tops.json"
INTRAMONTH_DAYS = (10, 20, 28)


def next_intramonth_day(today):
    """Next intra-month check date (10th/20th/28th), or the 1st of next month."""
    for d in INTRAMONTH_DAYS:
        if today.day < d:
            return date(today.year, today.month, d)
    if today.month == 12:
        return date(today.year + 1, 1, 1)
    return date(today.year, today.month + 1, 1)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--mode", choices=["intramonth", "confirmed"], default="intramonth")
    args = p.parse_args()
    today = datetime.now(SHANGHAI).date()
    tickers = bs.build_universe()

    confirmed = bs.scan_monthly_tops(tickers)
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
        rows = bs.scan_intramonth_tops(tickers)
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

    results = bs.enrich_fundamentals(bs.sort_by_pe_desc(rows))
    results = bs.add_insider_dollars(results)
    results = bs.add_fcf_growth(results)
    f13_quarter = thirteenf.merge_moves(results)
    results = pe_history.add_pe_history(results)
    results = pe_history.add_fair_value(results)
    results = sankey.add_sankey(results)
    trends = bs.sma4h_trend([r["ticker"] for r in results])
    for r in results:
        if r["ticker"] in trends:
            r["sma4h"] = trends[r["ticker"]]
    ttm = bs.fetch_ttm_high([r["ticker"] for r in results])
    for r in results:
        a = ttm.get(r["ticker"])
        px = r.get("latest") or r.get("close")
        if a and px:
            r["ttm_high"] = a["ttm_high"]
            r["ttm_high_date"] = a["ttm_high_date"]
            r["vs_ttm_high"] = round((px - a["ttm_high"]) / a["ttm_high"] * 100)
            # P/E at the TTM high price, at current trailing earnings:
            # ttm_high / (price / trailing P/E). Blank for loss-makers.
            pe = r.get("pe")
            if isinstance(pe, (int, float)) and pe > 0:
                r["pe_ttm_high"] = round(a["ttm_high"] * pe / px, 1)
    pc = bs.fetch_putcall([r["ticker"] for r in results])
    for r in results:
        if r["ticker"] in pc:
            r.update(pc[r["ticker"]])
    sp = bs.fetch_sparkline([r["ticker"] for r in results])
    for r in results:
        if r["ticker"] in sp:
            r["spark"] = sp[r["ticker"]]
    es = bs.fetch_earnings_surprises([r["ticker"] for r in results])
    for r in results:
        if r["ticker"] in es:
            r.update(es[r["ticker"]])
    er = bs.fetch_estimate_revisions([r["ticker"] for r in results])
    for r in results:
        if r["ticker"] in er:
            r.update(er[r["ticker"]])
    # Validate Yahoo's reported EPS against EDGAR (observational only:
    # flags dual-class disagreements and gap anomalies for review,
    # never changes any row data).
    _ev = earnings_validate.validate_earnings(results)
    print("earnings validation:", _ev["summary"])
    ic = bs.fetch_interest_coverage([r["ticker"] for r in results])
    for r in results:
        if r["ticker"] in ic:
            r.update(ic[r["ticker"]])
    sc = bs.fetch_share_change([r["ticker"] for r in results])
    for r in results:
        if r["ticker"] in sc:
            r.update(sc[r["ticker"]])
    results = bs.add_margin_trend(results)
    mc = bs.fetch_month_change([r["ticker"] for r in results])
    for r in results:
        if r["ticker"] in mc:
            r["month_change_pct"] = mc[r["ticker"]]
    score_list.add_trap_opportunity(results)
    score_list.add_burning_cash(results)
    score_list.add_share_flags(results)
    score_list.add_overvalued(results)
    score_list.add_pe_highlight(results)
    score_list.add_scores(results)
    signal_scorecard.capture_rows(results, "us", latest_close_date().isoformat(), "us_monthly_tops")
    bs.mark_new(results, OUT)
    # Keep the card-back news refresh_news.py wrote: dumps never fetch news,
    # they only carry the previous run's lists forward (new tickers get []).
    news.carry_forward(results, OUT)
    indices, indices_date = bs.fetch_indices()
    regime = bs.fetch_regime()
    margin_debt = bs.fetch_margin_debt()
    out = {
        "read_type": read_type,
        "check_date": today.isoformat(),
        "as_of": as_of,
        "confirmed_as_of": closed_label,
        "confirmed_touching": confirmed_touching,
        "confirmed_near": confirmed_near,
        "next_update": next_update,
        "stocks": results,
        "f13_quarter": f13_quarter,
        "indices": indices,
        "regime": regime,
        "margin_debt": margin_debt,
        "indices_date": indices_date,
        "screaming_sells": [r["ticker"] for r in results if r.get("overvalued") and r.get("overbought")],
        "overvalued": [r["ticker"] for r in results if r.get("overvalued")],
        "overbought": [(r["ticker"], r.get("rsi")) for r in results if r.get("overbought")],
    }
    save_json_atomic(OUT, out, indent=1, default=str)
    print(f"wrote {len(results)} stocks ({read_type}, as of {as_of}) to {OUT}")
    print("touching:", [r["ticker"] for r in results if r["status"] == "touch"])
    print("near:", [r["ticker"] for r in results if r["status"] == "near"])
    return 0


if __name__ == "__main__":
    _rc = main()
    print(errcount.summary_line(), file=sys.stderr)
    sys.exit(_rc)
