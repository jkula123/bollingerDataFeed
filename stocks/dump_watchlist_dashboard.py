#!/usr/bin/env python3
"""Regenerate the Watchlist tab's dashboard data file.

The Watchlist tab (added 2026-11-26 at John's request) is a SEPARATE list
from the 12-name scan watchlist in watchlist.json: display only — it does
not feed the Bollinger scans or alerts, and the scans never write to it.
Tickers live in watchlist_tab.json ({"tickers": [...]}); John adds and
removes by asking in chat.

Each ticker gets a full dashboard row via lookup_ticker's pipeline
(build_base_row + enrich_row — the same enrichment the dumps run),
written to dashboard_data_watchlist.json in the same shape as
dashboard_data.json (rows under "stocks", status "watch"). News is
carried forward from the previous file; refresh_news.py judges fresh
candidates for these tickers on its Sun/Wed/Fri run, which is also when
this dump runs (3x a week, synced with the news refresh).

Reuse rule (John, 2026-11-26): when a weekly tab (Bottoms first, then
Tops) already holds a row for the ticker AND that file's as_of is the
latest close, copy the row instead of pulling the ticker again — on a
Sunday run this skips every overlap with Saturday's dumps. A stale
weekly row is never reused, so Wed/Fri runs still pull fresh prices.

Usage:
  dump_watchlist_dashboard.py
"""
import copy
import json
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import bollinger_scan as bs
from state_io import save_json_atomic
import errcount
import lookup_ticker
import news
import score_list
import signal_scorecard
from dump_weekly_dashboard import SHANGHAI, latest_close_date

LIST_FILE = HERE / "watchlist_tab.json"
OUT = HERE / "dashboard_data_watchlist.json"


def load_tickers():
    if not LIST_FILE.exists():
        return []
    data = json.loads(LIST_FILE.read_text())
    return [str(t).strip().upper() for t in data.get("tickers", [])
            if str(t).strip()]


def load_reuse_map(as_of_date):
    """Weekly-tab rows reusable for this run: ticker -> (row, f13_quarter).

    A file contributes only when its as_of close date IS the latest
    close; Bottoms weekly is applied last so it wins over Tops weekly.
    """
    out = {}
    for fname in ("dashboard_data_tops.json", "dashboard_data.json"):
        p = HERE / fname
        if not p.exists():
            continue
        try:
            d = json.loads(p.read_text())
        except Exception:
            continue
        if str(d.get("as_of", ""))[:10] != as_of_date.isoformat():
            continue
        for r in d.get("stocks", []):
            out[r["ticker"]] = (r, d.get("f13_quarter"))
    return out


def main():
    today = datetime.now(SHANGHAI).date()
    read_type = "intra-week" if today.weekday() < 5 else "confirmed"
    as_of_date = latest_close_date()
    tickers = load_tickers()
    # News comes from carry_forward below (judged picks written by
    # refresh_news.py); don't let enrich_row spend time fetching
    # candidates nobody reads here.
    news.fetch_candidates = lambda *a, **k: []
    reuse = load_reuse_map(as_of_date)
    results = []
    failures = []
    pending = []
    source_news = {}
    f13_quarter = None
    for sym in tickers:
        if sym in reuse:
            src, q = reuse[sym]
            row = copy.deepcopy(src)
            row["status"] = "watch"
            row.pop("is_new", None)
            row.pop("months_touching", None)
            if q:
                f13_quarter = q
            source_news[sym] = src.get("news") or []
            results.append(row)
            print(f"  {sym}: reused weekly row (latest close)")
            continue
        try:
            row = lookup_ticker.build_base_row(sym)
            row, q = lookup_ticker.enrich_row(row)
        except lookup_ticker.LookupError as e:
            # Unknown to Yahoo or too new to have the history/profile a
            # row needs (e.g. ANT, kept on the list at John's request
            # 2026-11-26). Not a failure: the ticker stays on the list
            # and joins the tab automatically once Yahoo has data.
            pending.append(sym)
            print(f"  {sym}: pending — no Yahoo data yet ({e})")
            continue
        except Exception as e:
            failures.append((sym, str(e)))
            print(f"  {sym}: FAILED — {e}")
            continue
        row["status"] = "watch"
        row.pop("news_candidates", None)
        if q:
            f13_quarter = q
        results.append(row)
        print(f"  {sym}: ok")
    results = bs.sort_by_pe(results)
    # Capitulation pill: inherited from the Capitulation section's
    # 3-week retention (the flag itself is print-week-only).
    results = score_list.stamp_capitulation_from_section(results)
    signal_scorecard.capture_rows(results, "us", as_of_date.isoformat(), "us_watchlist")
    # Keep the judged news refresh_news.py wrote (new tickers get []).
    news.carry_forward(results, OUT)
    # A reused row whose ticker is new to this file keeps the weekly
    # tab's judged news instead of an empty list.
    for r in results:
        if not r.get("news") and source_news.get(r["ticker"]):
            r["news"] = source_news[r["ticker"]]
    indices, indices_date = bs.fetch_indices()
    regime = bs.fetch_regime()
    margin_debt = bs.fetch_margin_debt()
    out = {
        "read_type": read_type,
        "check_date": today.isoformat(),
        "as_of": (as_of_date.isoformat() + " close ("
                  + as_of_date.strftime("%a") + ")"),
        "intraweek": read_type == "intra-week",
        "note": ("Watchlist — separate display-only list; updated "
                 "Sun/Wed/Fri with the news refresh."),
        "stocks": results,
        "f13_quarter": f13_quarter,
        "indices": indices,
        "regime": regime,
        "margin_debt": margin_debt,
        "indices_date": indices_date,
        "screaming_buys": [r["ticker"] for r in results
                           if r.get("undervalued") and r.get("oversold")],
        "undervalued": [r["ticker"] for r in results if r.get("undervalued")],
        "oversold": [(r["ticker"], r.get("rsi")) for r in results
                     if r.get("oversold")],
    }
    save_json_atomic(OUT, out, indent=1, default=str)
    print(f"wrote {len(results)} watchlist stocks (as of {out['as_of']}) "
          f"to {OUT}")
    if pending:
        print(f"PENDING ({len(pending)}, no Yahoo data yet): "
              + ", ".join(pending))
    if failures:
        print(f"FAILURES ({len(failures)}): "
              + ", ".join(t for t, _ in failures))
        if not results:
            return 1
    return 0


if __name__ == "__main__":
    _rc = main()
    print(errcount.summary_line(), file=sys.stderr)
    sys.exit(_rc)
