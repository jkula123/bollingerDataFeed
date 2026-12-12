#!/usr/bin/env python3
"""Regenerate the weekly Bollinger Tops dashboard data file.

Mirror of dump_weekly_dashboard.py for the UPPER band: merges the
confirmed weekly tops scan (closed weeks) with the intra-week tops read
(current partial week), latest price wins; enriched and sorted by P/E
(descending — most stretched first). Writes
~/workspace/stocks/dashboard_data_tops.json. Read-only with respect
to alert state (never touches *_state.json).

Usage:
  dump_weekly_dashboard_tops.py
"""
import json
import sys
from datetime import date, datetime, timedelta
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
import earnings_validate
import news

OUT = Path(__file__).resolve().parent / "dashboard_data_tops.json"


def latest_close_date():
    """Latest US trading close, from SPY daily bars (accurate across weekends/holidays)."""
    try:
        data = bs.yf.download("SPY", period="5d", interval="1d",
                              auto_adjust=False, progress=False, threads=False)
        if not data.empty:
            return data.index[-1].date()
    except Exception:
        pass
    return date.today() - timedelta(days=1)


def main():
    today = datetime.now(SHANGHAI).date()
    if today.weekday() < 5:  # Mon-Fri: the week is still in progress
        read_type = "intra-week"
    else:  # Sat/Sun: the week is closed
        read_type = "confirmed"
    as_of_date = latest_close_date()
    tickers = bs.build_universe()
    closed = bs.scan_tickers_tops(tickers)
    intra = bs.scan_intraweek_tops(tickers)
    merged = {r["ticker"]: r for r in closed}
    for r in intra:
        merged[r["ticker"]] = r
    results = bs.enrich_fundamentals(bs.sort_by_pe_desc(list(merged.values())))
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
    dc = bs.fetch_day_change([r["ticker"] for r in results])
    for r in results:
        if r["ticker"] in dc:
            r["day_change_pct"] = dc[r["ticker"]]
    score_list.add_trap_opportunity(results)
    score_list.add_burning_cash(results)
    score_list.add_share_flags(results)
    score_list.add_overvalued(results)
    score_list.add_pe_highlight(results)
    score_list.add_scores(results)
    signal_scorecard.capture_rows(results, "us", as_of_date.isoformat(), "us_tops")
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
        "as_of": as_of_date.isoformat() + " close (" + as_of_date.strftime("%a") + ")",
        "intraweek": read_type == "intra-week",
        "note": ("Intra-week snapshot: upper-band touches are unconfirmed until Friday's close."
                 if read_type == "intra-week" else
                 "Confirmed weekly scan (closed weeks only)."),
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
    print(f"wrote {len(results)} stocks ({read_type}, as of {out['as_of']}) to {OUT}")
    print("touching:", sum(1 for r in results if r["status"] == "touch"),
          "near:", sum(1 for r in results if r["status"] == "near"))
    return 0


if __name__ == "__main__":
    _rc = main()
    print(errcount.summary_line(), file=sys.stderr)
    sys.exit(_rc)
